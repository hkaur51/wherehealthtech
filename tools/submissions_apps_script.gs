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
    try { welcome_(email, clip(d.city, 60)); } catch (err) { console.log("welcome failed: " + err); }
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
  if (e && e.parameter && e.parameter.kind === "unsub") return unsubscribe_(e.parameter.e, e.parameter.t);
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

/* ---------------- Monday email ----------------
 * sendWeekly() runs every Monday at 7 AM New York time (set up once with setupWeekly()).
 * It reads https://wherehealthtech.com/week.json (built with the site) and emails each
 * active subscriber the coming week's events for their city, plus a few online ones.
 * Free Gmail can send about 100 emails a day; the script stops before the limit and
 * picks up the rest the next time it runs.
 */
const SITE = "https://wherehealthtech.com";
const WEBAPP = "https://script.google.com/macros/s/AKfycbwarHjNtadNxANObG_Y_w9PDyVXDawCJGyaM8jb-SZ0DDdbHKOfgGil50z-yDdQPJpfgg/exec";
const CITY_NAMES = { "San Francisco Bay Area": "the SF Bay Area", "New York City": "New York", "Virtual": "online" };
const cityName_ = c => CITY_NAMES[c] || c;
const citySlug_ = c => String(c).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
const h_ = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function secret_() {
  const p = PropertiesService.getScriptProperties();
  let s = p.getProperty("UNSUB_SECRET");
  if (!s) { s = Utilities.getUuid() + Utilities.getUuid(); p.setProperty("UNSUB_SECRET", s); }
  return s;
}
function token_(email) {
  return Utilities.base64EncodeWebSafe(Utilities.computeHmacSha256Signature(String(email).toLowerCase(), secret_())).slice(0, 22);
}
function unsubUrl_(email) { return WEBAPP + "?kind=unsub&e=" + encodeURIComponent(email) + "&t=" + token_(email); }

function unsubscribe_(email, t) {
  email = String(email || "").trim().toLowerCase();
  let msg = "That link didn't work. Reply to any of our emails and we'll take you off the list.";
  if (email && t === token_(email)) {
    const sub = SpreadsheetApp.getActiveSpreadsheet().getSheetByName("Subscribers");
    if (sub && sub.getLastRow() > 1) {
      const vals = sub.getRange(2, 2, sub.getLastRow() - 1, 4).getValues();
      vals.forEach((r, i) => { if (String(r[0]).toLowerCase() === email && !r[3]) sub.getRange(i + 2, 5).setValue(new Date()); });
    }
    msg = "You're unsubscribed. You won't get any more Monday emails from wherehealthtech.";
  }
  return HtmlService.createHtmlOutput('<div style="font:17px/1.5 -apple-system,Segoe UI,Helvetica,Arial,sans-serif;max-width:480px;margin:80px auto;padding:0 20px;color:#131517">' +
    h_(msg) + '<p><a href="' + SITE + '" style="color:#163eff">Go to wherehealthtech.com</a></p></div>').setTitle("wherehealthtech");
}

function shell_(inner, email) {
  return '<div style="background:#fbf9f3;padding:24px 0"><div style="max-width:560px;margin:0 auto;padding:0 20px;font:16px/1.5 -apple-system,Segoe UI,Calibri,Helvetica,Arial,sans-serif;color:#131517">' +
    '<p style="margin:0 0 24px;font-weight:600;letter-spacing:.02em">wherehealthtech</p>' + inner +
    '<p style="margin:36px 0 0;padding-top:16px;border-top:1px solid #e6e3da;font-size:13px;color:#8b8d90">You signed up for this on wherehealthtech.com. ' +
    '<a href="' + unsubUrl_(email) + '" style="color:#8b8d90">Unsubscribe</a></p></div></div>';
}

function welcome_(email, city) {
  if (MailApp.getRemainingDailyQuota() < 5) return;
  const link = SITE + "/?s=email#" + citySlug_(city);
  const inner = '<h1 style="font-size:24px;line-height:1.25;margin:0 0 12px">You\'re on the list.</h1>' +
    '<p style="margin:0 0 16px">Every Monday morning you\'ll get the health tech events happening in ' + h_(cityName_(city)) +
    ' that week, picked for clinicians, builders, operators and investors.</p>' +
    '<p style="margin:0"><a href="' + link + '" style="color:#163eff;font-weight:600">See what\'s on now</a></p>';
  MailApp.sendEmail({ to: email, subject: "You're on the list for " + cityName_(city) + " health tech events", htmlBody: shell_(inner, email), name: "wherehealthtech" });
}

function eventHtml_(e) {
  const link = SITE + "/?s=email#e/" + encodeURIComponent(e.id);
  return '<div style="padding:16px 0;border-bottom:1px solid #e6e3da">' +
    '<div style="font-size:13px;color:#737577">' + h_(e.day) + (e.w ? " · " + h_(e.w) : "") + (e.pick ? ' · <span style="color:#c2410c;font-weight:600">Simrat\'s pick</span>' : "") + '</div>' +
    '<a href="' + link + '" style="display:block;margin:3px 0 4px;font-size:17px;font-weight:600;color:#131517;text-decoration:none">' + h_(e.t) + '</a>' +
    (e.v ? '<div style="font-size:14px;color:#737577">' + h_(e.v) + '</div>' : "") +
    (e.y ? '<div style="font-size:15px;margin-top:6px;color:#33363a">' + h_(e.y) + '</div>' : "") + '</div>';
}

function sendWeekly() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sub = ss.getSheetByName("Subscribers");
  if (!sub || sub.getLastRow() < 2) return;
  if (sub.getLastColumn() < 6) sub.getRange(1, 6).setValue("Last sent");
  const res = UrlFetchApp.fetch(SITE + "/week.json?t=" + Date.now(), { muteHttpExceptions: true });
  if (res.getResponseCode() !== 200) throw new Error("week.json: HTTP " + res.getResponseCode());
  const cities = (JSON.parse(res.getContentText()).cities) || {};
  const today = Utilities.formatDate(new Date(), "America/New_York", "yyyy-MM-dd");
  const rows = sub.getRange(2, 1, sub.getLastRow() - 1, 6).getValues();
  let sent = 0;
  for (let i = 0; i < rows.length; i++) {
    const [, email, city, , unsub, last] = rows[i];
    if (!email || unsub) continue;
    if (last && Utilities.formatDate(new Date(last), "America/New_York", "yyyy-MM-dd") === today) continue;   // already sent today
    if (MailApp.getRemainingDailyQuota() < 2) break;                                                          // pick up the rest next run
    const here = cities[city] || [];
    const online = city === "Virtual" ? [] : (cities["Virtual"] || []).slice(0, 3);
    if (!here.length && !online.length) continue;                                                             // quiet week: send nothing
    const name = cityName_(city);
    let inner = '<h1 style="font-size:24px;line-height:1.25;margin:0 0 4px">' + (here.length ? here.length + " health tech event" + (here.length > 1 ? "s" : "") + " in " + h_(name) + " this week" : "A quiet week in " + h_(name)) + '</h1>' +
      '<p style="margin:0 0 8px;color:#737577">Tap any event for the full note on why it\'s worth going.</p>' + here.map(eventHtml_).join("");
    if (online.length) inner += '<h2 style="font-size:15px;font-weight:600;color:#737577;margin:28px 0 0">Also online</h2>' + online.map(eventHtml_).join("");
    inner += '<p style="margin:24px 0 0"><a href="' + SITE + '/?s=email#' + citySlug_(city) + '" style="color:#163eff;font-weight:600">See every ' + h_(name) + ' event</a></p>';
    const subject = here.length ? here.length + " health tech event" + (here.length > 1 ? "s" : "") + " in " + name + " this week" : "Online health tech events this week";
    MailApp.sendEmail({ to: email, subject: subject, htmlBody: shell_(inner, email), name: "wherehealthtech" });
    sub.getRange(i + 2, 6).setValue(new Date());
    sent++;
  }
  console.log("sent " + sent);
}

/** Run once from the editor: schedules sendWeekly for Mondays at 7 AM New York time. */
function setupWeekly() {
  ScriptApp.getProjectTriggers().filter(t => t.getHandlerFunction() === "sendWeekly").forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger("sendWeekly").timeBased().onWeekDay(ScriptApp.WeekDay.MONDAY).atHour(7).inTimezone("America/New_York").create();
  secret_();
}

/** Run from the editor to email yourself a preview of one city's Monday email. */
function previewWeekly() {
  const me = "simratkaur2020@gmail.com";   // preview goes only to the site owner
  const res = UrlFetchApp.fetch(SITE + "/week.json?t=" + Date.now(), { muteHttpExceptions: true });
  const cities = (JSON.parse(res.getContentText()).cities) || {};
  const city = cities["New York City"] ? "New York City" : Object.keys(cities)[0];
  const here = cities[city] || [], online = (cities["Virtual"] || []).slice(0, 3);
  let inner = '<h1 style="font-size:24px;line-height:1.25;margin:0 0 4px">PREVIEW: ' + here.length + ' health tech events in ' + h_(cityName_(city)) + ' this week</h1>' + here.map(eventHtml_).join("") +
    (online.length ? '<h2 style="font-size:15px;font-weight:600;color:#737577;margin:28px 0 0">Also online</h2>' + online.map(eventHtml_).join("") : "");
  MailApp.sendEmail({ to: me, subject: "PREVIEW: Monday email for " + cityName_(city), htmlBody: shell_(inner, me), name: "wherehealthtech" });
}
