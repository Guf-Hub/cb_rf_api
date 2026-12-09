/**
 * Курсы ЦБ в Google Таблицу через cb_rf_api.
 * Расширения → Apps Script → вставить этот код.
 * Настройки проекта → Свойства скрипта: CB_RF_API_URL и CB_RF_API_KEY.
 */

function cbRfGet_(path, params) {
  const props = PropertiesService.getScriptProperties();
  const base = props.getProperty('CB_RF_API_URL');
  const query = Object.keys(params || {})
    .flatMap((name) => [].concat(params[name]).map((v) => name + '=' + encodeURIComponent(v)))
    .join('&');
  const response = UrlFetchApp.fetch(base + path + '?' + query, {
    headers: { 'X-API-Key': props.getProperty('CB_RF_API_KEY') || '' },
    muteHttpExceptions: true,
  });
  if (response.getResponseCode() !== 200) {
    throw new Error(response.getResponseCode() + ': ' + response.getContentText());
  }
  return JSON.parse(response.getContentText());
}

/** Формула в ячейке: =CBR_RATE("USD") или =CBR_RATE("EUR"; "2026-12-01") */
function CBR_RATE(code, date) {
  const params = date ? { code: code, date: date } : { code: code };
  return cbRfGet_('/currency/rates/daily', params).items[0].unit_rate;
}

/** Записывает динамику USD и EUR за 30 дней на лист «Курсы». */
function writeDynamics() {
  const items = cbRfGet_('/currency/rates/dynamics', { codes: ['USD', 'EUR'] }).items;
  const sheet = SpreadsheetApp.getActive().getSheetByName('Курсы')
    || SpreadsheetApp.getActive().insertSheet('Курсы');
  const rows = items.map((r) => [r.date, r.iso_code, r.unit_rate]);
  sheet.clearContents();
  sheet.getRange(1, 1, 1, 3).setValues([['Дата', 'Валюта', 'Курс, ₽']]);
  if (rows.length) sheet.getRange(2, 1, rows.length, 3).setValues(rows);
}
