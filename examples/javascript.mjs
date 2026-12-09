// Клиент cb_rf_api для Node.js 18+ и браузера (fetch встроен).
//   CB_RF_API_URL=https://api.example.com/cb_rf/api/v1 CB_RF_API_KEY=... node examples/javascript.mjs
// В браузере ключ виден всем, поэтому там обращайтесь к API через свой бэкенд
// или разрешите сайт в CORS_ORIGINS и не задавайте API_KEYS.

const URL_BASE = process.env.CB_RF_API_URL ?? "http://127.0.0.1:8000/cb_rf/api/v1";
const KEY = process.env.CB_RF_API_KEY ?? "";

async function get(path, params = {}) {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(params)) {
    for (const v of [].concat(value)) query.append(name, v);
  }
  const response = await fetch(`${URL_BASE}${path}?${query}`, { headers: { "X-API-Key": KEY } });
  if (!response.ok) throw new Error(`${response.status}: ${await response.text()}`);
  return response.json();
}

export async function rate(code, date) {
  const { items } = await get("/currency/rates/daily", date ? { code, date } : { code });
  return items[0].unit_rate;
}

export async function dynamics(codes, dateFrom, dateTo) {
  const { items } = await get("/currency/rates/dynamics", {
    codes,
    date_from: dateFrom,
    date_to: dateTo,
  });
  return items;
}

console.log("USD сегодня:", await rate("USD"));
for (const item of await dynamics(["USD", "EUR"], "2026-11-01", "2026-11-07")) {
  console.log(item.date, item.iso_code, item.unit_rate);
}
