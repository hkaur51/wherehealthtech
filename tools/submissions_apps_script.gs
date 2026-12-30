/** @OnlyCurrentDoc */
/**
 * wherehealthtech.com: saves event submissions and "I'm going" RSVPs into this Google Sheet.
 * Tab 1 = event submissions. Tab "Going" = RSVPs (LinkedIn + role). Only counts and roles are public (doGet).
 * Review: set a submission's Status to "Approved" and the site picks it up within the hour
 * (doGet?kind=approved returns approved events only, never the submitter's email).
 */
const STATUSES = ["To review", "Approved", "Rejected"];
const HEADERS = ["Received", "Event name", "Link", "Format", "Date", "Start time", "City", "Why it's healthtech", "Submitter email", "Status"];
const GOING_HEADERS = ["Received", "Event id", "Event name", "Role", "LinkedIn"];
const ROLES = ["Clinician", "Founder", "Investor", "Engineer", "Public health", "Operator", "Researcher", "Student", "Patient advocate", "Other"];

function doPost(e) {
  let d = {};
  try { d = JSON.parse(e.postData.contents); } catch (err) { return out({ ok: false }); }
  const clip = (s, n) => String(s || "").slice(0, n);
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  if (d.kind === "visit") {                               // visit counter: no names, no IP
    const VH = ["When", "Page", "City or event", "Came from", "Phone", "Visitor (anonymous)", "Returning", "Source tag", "Time zone"];
    let v = ss.getSheetByName("Visits");
    if (!v) { v = ss.insertSheet("Visits"); v.appendRow(VH); }
    else if (v.getLastColumn() < VH.length) v.getRange(1, 1, 1, VH.length).setValues([VH]);
    if (["home", "city", "event", "picks", "news", "jpm", "out", "link", "search"].indexOf(d.view) < 0) return out({ ok: false });
    v.appendRow([new Date(), d.view, clip(d.what, 120), clip(d.ref, 80), d.phone ? "yes" : "no",
      clip(d.vid, 12), d.ret ? "yes" : "no", clip(d.src, 20), clip(d.tz, 40)]);
    return out({ ok: true });
  }
  if (d.kind === "subscribe") {                           // weekly email list: email + city only
    const email = clip(d.email, 120).trim().toLowerCase();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) return out({ ok: false });
    let sub = ss.getSheetByName("Subscribers");
    if (!sub) { sub = ss.insertSheet("Subscribers"); sub.appendRow(["Signed up", "Email", "City", "Source tag", "Unsubscribed"]); }
    if (sub.getLastRow() > 1) {
      const rows = sub.getRange(2, 2, sub.getLastRow() - 1, 2).getValues();
      if (rows.some(r => String(r[0]).toLowerCase() === email && r[1] === clip(d.city, 60))) return out({ ok: true, duplicate: true });
    }
    sub.appendRow([new Date(), email, clip(d.city, 60), clip(d.src, 20), ""]);
    return out({ ok: true });
  }
  if (d.kind === "feedback") {                            // "What's missing?" box
    const text = clip(d.text, 300).trim();
    if (!text) return out({ ok: false });
    let fb = ss.getSheetByName("Feedback");
    if (!fb) { fb = ss.insertSheet("Feedback"); fb.appendRow(["Received", "City", "What's missing"]); }
    fb.appendRow([new Date(), clip(d.city, 60), text]);
    return out({ ok: true });
  }
  if (d.kind === "going") {
    if (!d.id || ROLES.indexOf(d.role) < 0) return out({ ok: false });
    const li = clip(d.linkedin, 300);
    if (li && !/^https:\/\/([a-z]+\.)?linkedin\.com\//i.test(li)) return out({ ok: false });
    let g = ss.getSheetByName("Going");
    if (!g) { g = ss.insertSheet("Going"); g.appendRow(GOING_HEADERS); }
    if (li && g.getLastRow() > 1) {                       // same person, same event: count once
      const seen = g.getRange(2, 2, g.getLastRow() - 1, 4).getValues()
        .some(r => r[0] === clip(d.id, 120) && String(r[3]).toLowerCase() === li.toLowerCase());
      if (seen) return out({ ok: true, duplicate: true });
    }
    g.appendRow([new Date(), clip(d.id, 120), clip(d.title, 200), d.role, li]);
    CacheService.getScriptCache().remove("going");
    return out({ ok: true });
  }
  const sheet = ss.getSheets()[0];
  if (sheet.getLastRow() === 0) sheet.appendRow(HEADERS);
  if (!/^https:\/\//.test(d.u || "")) return out({ ok: false });
  sheet.appendRow([
    new Date(), clip(d.t, 200), clip(d.u, 500), d.fmt === "in" ? "In person" : "Online",
    clip(d.date, 20), clip(d.time, 20), clip(d.city, 80), clip(d.why, 1000), clip(d.email, 200), "To review"
  ]);
  statusDropdown_(sheet.getRange(sheet.getLastRow(), 10));
  return out({ ok: true });
}

/** Public: how many people are going to each event, by role. No names or LinkedIn links. */
function doGet(e) {
  if (e && e.parameter && e.parameter.kind === "approved") return approved_();
  const cache = CacheService.getScriptCache();
  const hit = cache.get("going");
  if (hit) return ContentService.createTextOutput(hit).setMimeType(ContentService.MimeType.JSON);
  const g = SpreadsheetApp.getActiveSpreadsheet().getSheetByName("Going");
  const res = {};
  if (g && g.getLastRow() > 1) {
    g.getRange(2, 1, g.getLastRow() - 1, 4).getValues().forEach(r => {
      const id = r[1], role = r[3];
      if (!id) return;
      res[id] = res[id] || { n: 0, roles: {} };
      res[id].n++; res[id].roles[role] = (res[id].roles[role] || 0) + 1;
    });
  }
  const txt = JSON.stringify(res);
  cache.put("going", txt, 300);
  return ContentService.createTextOutput(txt).setMimeType(ContentService.MimeType.JSON);
}

/** Public: approved submissions only (what goes on the site). */
function approved_() {
  const sheet = SpreadsheetApp.getActiveSpreadsheet().getSheets()[0];
  const list = [];
  if (sheet.getLastRow() > 1) {
    sheet.getRange(2, 1, sheet.getLastRow() - 1, 10).getValues().forEach(r => {
      if (String(r[9]).trim().toLowerCase() !== "approved") return;
      const day = r[4] instanceof Date ? Utilities.formatDate(r[4], "America/New_York", "yyyy-MM-dd") : String(r[4]);
      const time = r[5] instanceof Date ? Utilities.formatDate(r[5], "America/New_York", "HH:mm") : String(r[5]);
      list.push({ t: r[1], u: r[2], fmt: r[3], date: day, time: time, city: r[6], why: r[7] });
    });
  }
  return out({ approved: list });
}

/** Run once from the editor: adds the To review / Approved / Rejected dropdown to the Status column. */
function setupStatusDropdown() {
  const sheet = SpreadsheetApp.getActiveSpreadsheet().getSheets()[0];
  if (sheet.getLastRow() < 1) sheet.appendRow(HEADERS);
  sheet.getRange(1, 10).setValue("Status");
  statusDropdown_(sheet.getRange(2, 10, Math.max(sheet.getMaxRows() - 1, 1), 1));
}

function statusDropdown_(range) {
  range.setDataValidation(SpreadsheetApp.newDataValidation().requireValueInList(STATUSES, true).build());
}

function out(o) {
  return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
}
