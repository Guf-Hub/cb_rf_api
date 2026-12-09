import httpx
import pytest
from fastapi.testclient import TestClient

from app import cbr
from app.config import Settings
from app.main import API_PREFIX, create_app

# Ответы ЦБ в их настоящем виде: windows-1251, запятая в числах, пробелы в ParentCode.
CODES_XML = """<?xml version="1.0" encoding="windows-1251"?>
<Valuta name="Foreign Currency Market Lib">
<Item ID="R01235"><Name>Доллар США</Name><EngName>US Dollar</EngName><Nominal>1</Nominal>
<ParentCode>R01235    </ParentCode><ISO_Num_Code>840</ISO_Num_Code><ISO_Char_Code>USD</ISO_Char_Code></Item>
<Item ID="R01239"><Name>Евро</Name><EngName>Euro</EngName><Nominal>1</Nominal>
<ParentCode>R01239    </ParentCode><ISO_Num_Code>978</ISO_Num_Code><ISO_Char_Code>EUR</ISO_Char_Code></Item>
<Item ID="R01580"><Name>Саудовский риял</Name><EngName>Saudi Riyal</EngName><Nominal>1</Nominal>
<ParentCode>R01580    </ParentCode><ISO_Num_Code>682</ISO_Num_Code><ISO_Char_Code>SAR</ISO_Char_Code></Item>
<Item ID="R01580C"><Name>Саудовский риял</Name><EngName>Saudi Riyal</EngName><Nominal>1</Nominal>
<ParentCode>R01580    </ParentCode><ISO_Num_Code>682</ISO_Num_Code><ISO_Char_Code>SAR</ISO_Char_Code></Item>
<Item ID="R01436"><Name>Литовский талон</Name><EngName>Lithuanian talon</EngName><Nominal>1</Nominal>
<ParentCode>R01435    </ParentCode><ISO_Num_Code></ISO_Num_Code><ISO_Char_Code></ISO_Char_Code></Item>
</Valuta>""".encode("cp1251")

DAILY_XML = """<?xml version="1.0" encoding="windows-1251"?>
<ValCurs Date="01.12.2026" name="Foreign Currency Market">
<Valute ID="R01235"><NumCode>840</NumCode><CharCode>USD</CharCode><Nominal>1</Nominal>
<Name>Доллар США</Name><Value>80,9734</Value><VunitRate>80,9734</VunitRate></Valute>
<Valute ID="R01375"><NumCode>156</NumCode><CharCode>CNY</CharCode><Nominal>10</Nominal>
<Name>Китайских юаней</Name><Value>112,5000</Value><VunitRate>11,25</VunitRate></Valute>
</ValCurs>""".encode("cp1251")


def dynamic_xml(cb_code: str) -> bytes:
    return f"""<?xml version="1.0" encoding="windows-1251"?>
<ValCurs ID="{cb_code}" DateRange1="01.11.2026" DateRange2="05.11.2026" name="Foreign Currency Market Dynamic">
<Record Date="03.11.2026" Id="{cb_code}"><Nominal>1</Nominal><Value>80,9734</Value><VunitRate>80,9734</VunitRate></Record>
<Record Date="04.11.2026" Id="{cb_code}"><Nominal>1</Nominal><Value>81,6699</Value><VunitRate>81,6699</VunitRate></Record>
</ValCurs>""".encode("cp1251")


METALS_XML = b"""<?xml version="1.0" encoding="windows-1251"?>
<Metall FromDate="20261201" ToDate="20261201" name="Precious metals quotations">
<Record Date="01.12.2026" Code="1"><Buy>9624,99</Buy><Sell>9624,99</Sell></Record>
<Record Date="01.12.2026" Code="2"><Buy>116,63</Buy><Sell>116,63</Sell></Record>
<Record Date="01.12.2026" Code="3"><Buy>3502,81</Buy><Sell>3502,81</Sell></Record>
<Record Date="01.12.2026" Code="4"><Buy>2379,3</Buy><Sell>2379,3</Sell></Record>
</Metall>"""


KEY_RATE_XML = b"""<?xml version="1.0" encoding="utf-8"?><soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body><KeyRateXMLResponse xmlns="http://web.cbr.ru/"><KeyRateXMLResult><KeyRate xmlns=""><KR><DT>2026-12-09T00:00:00+03:00</DT><Rate>14.00</Rate></KR><KR><DT>2026-12-08T00:00:00+03:00</DT><Rate>14.50</Rate></KR></KeyRate></KeyRateXMLResult></KeyRateXMLResponse></soap:Body></soap:Envelope>"""

DEPO_XML = b"""<?xml version="1.0" encoding="windows-1251"?><Deposit FromDate="20261201" ToDate="20261201" name="Deposit rates in the money market"><Record Date="01.12.2026"><Overnight>13</Overnight><Tom-next></Tom-next><Spot-next></Spot-next><P1week>13,5</P1week><Spot-week></Spot-week><P2weeks></P2weeks><Spot-2weeks></Spot-2weeks><P1month></P1month><P3month></P3month></Record></Deposit>"""

OSTAT_XML = b"""<?xml version="1.0" encoding="windows-1251"?><Ostat FromDate="01.12.2026" ToDate="01.12.2026" name="Credit institutions balances"><Record Date="01.12.2026"><InRussia>5962500</InRussia><InMoscow>5742000</InMoscow></Record></Ostat>"""

BIC_XML = """<?xml version="1.0" encoding="windows-1251"?><BicCode name="BIC CODES"><Record ID="1" DU="20.06.1991"><ShortName>ПАО Сбербанк</ShortName><Bic>044525225</Bic><Inn>7707083893</Inn></Record></BicCode>""".encode(
    "cp1251"
)


class FakeCBR:
    """Подменяет www.cbr.ru и запоминает запросы."""

    def __init__(self):
        self.requests: list[httpx.Request] = []
        self.down = False
        self.daily = DAILY_XML

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.down:
            return httpx.Response(503)
        path = request.url.path
        if path.endswith("XML_valFull.asp"):
            return httpx.Response(200, content=CODES_XML)
        if path.endswith("XML_daily.asp"):
            return httpx.Response(200, content=self.daily)
        if path.endswith("XML_dynamic.asp"):
            return httpx.Response(200, content=dynamic_xml(request.url.params["VAL_NM_RQ"]))
        if path.endswith("DailyInfo.asmx"):
            assert request.method == "POST" and b"KeyRateXML" in request.content
            return httpx.Response(200, content=KEY_RATE_XML)
        if path.endswith("xml_depo.asp"):
            return httpx.Response(200, content=DEPO_XML)
        if path.endswith("XML_ostat.asp"):
            return httpx.Response(200, content=OSTAT_XML)
        if path.endswith("XML_bic.asp"):
            return httpx.Response(200, content=BIC_XML)
        if path.endswith("xml_metall.asp"):
            return httpx.Response(200, content=METALS_XML)
        return httpx.Response(404)


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch):
    monkeypatch.setattr(cbr, "RETRY_DELAY", 0)


@pytest.fixture
def fake_cbr() -> FakeCBR:
    return FakeCBR()


@pytest.fixture
def make_client(fake_cbr):
    """Клиент к приложению с поддельным ЦБ; настройки можно переопределить."""

    def make(**overrides) -> TestClient:
        settings = Settings(_env_file=None, **overrides)
        app = create_app(settings, transport=httpx.MockTransport(fake_cbr))
        return TestClient(app, base_url="http://test" + API_PREFIX)

    return make


@pytest.fixture
def client(make_client):
    with make_client() as c:
        yield c
