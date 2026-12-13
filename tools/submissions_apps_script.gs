/** @OnlyCurrentDoc */
/**
 * wherehealthtech.com: save event submissions into this Google Sheet.
 * Setup (once): Extensions > Apps Script, paste this, Save, then
 * Deploy > New deployment > Web app, Execute as: Me, Who has access: Anyone > Deploy.
 * Copy the Web app URL (ends in /exec) and put it in config.json as "submit_url".
 */
const HEADERS = ["Received", "Event name", "Link", "Format", "Date", "Start time", "City", "Why it's healthtech", "Submitter email", "Status"];

function doPost(e) {
  const sheet = SpreadsheetApp.getActiveSpreadsheet().getSheets()[0];
  if (sheet.getLastRow() === 0) sheet.appendRow(HEADERS);
  let d = {};
  try { d = JSON.parse(e.postData.contents); } catch (err) { return out({ ok: false }); }
  const clip = (s, n) => String(s || "").slice(0, n);
  if (!/^https:\/\//.test(d.u || "")) return out({ ok: false });
  sheet.appendRow([
    new Date(), clip(d.t, 200), clip(d.u, 500), d.fmt === "in" ? "In person" : "Online",
    clip(d.date, 20), clip(d.time, 20), clip(d.city, 80), clip(d.why, 1000), clip(d.email, 200), "To review"
  ]);
  return out({ ok: true });
}

function out(o) {
  return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
}
