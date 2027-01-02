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
  if (e && e.parameter && e.parameter.kind === "unsub") { unsubscribe_(e.parameter.e, e.parameter.t); return out({ ok: true }); }   // one-click unsubscribe from the inbox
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

const OWNER = "simratkaur2020@gmail.com";
const SKY = "#3a0d0a", PAPER = "#fdf8ef", INK = "#3a0d0a", MUTED = "#6b5a55";
const NOTE = ["#dbe6f2", "#f3e6d4"];                 // dusty blue and cream notes, like the envelope and card
const SERIF = "Georgia,'Times New Roman',serif", SANS = "-apple-system,Segoe UI,Calibri,Helvetica,Arial,sans-serif";

/** Email frame: sky background, collage picture on top, cream paper underneath. hero = "week" or "welcome". */
function shell_(inner, email, hero) {
  return '<div style="background:' + SKY + ';padding:24px 0;margin:0">' +
    '<div style="max-width:560px;margin:0 auto;font:16px/1.5 ' + SANS + ';color:' + INK + '">' +
    '<a href="' + SITE + '/?s=email"><img src="' + SITE + '/email/mail-' + (hero || "week") + '.jpg" width="560" alt="wherehealthtech" style="display:block;width:100%;height:auto;border:0;border-radius:10px 10px 0 0"></a>' +
    '<div style="background:' + PAPER + ';padding:28px 24px 24px;border-radius:0 0 10px 10px">' + inner + '</div>' +
    '<p style="margin:18px 24px 0;font-size:12px;color:#d8c2b3;text-align:center">You signed up for this on wherehealthtech.com. ' +
    '<a href="' + unsubUrl_(email) + '" style="color:#d8c2b3">Unsubscribe</a></p></div></div>';
}

function h1_(text) {
  return '<h1 style="font:400 28px/1.1 ' + SERIF + ';letter-spacing:-.3px;text-transform:uppercase;margin:0 0 6px;color:' + INK + '">' + text + '</h1>';
}

function button_(href, label) {
  return '<p style="margin:24px 0 0;text-align:center"><a href="' + href + '" style="display:inline-block;background:' + INK + ';color:#fdf8ef;text-decoration:none;font-weight:600;font-size:15px;padding:12px 22px;border-radius:999px">' + label + '</a></p>';
}

/* ---------- Sending: Brevo from simrat@wherehealthtech.com when set up, Gmail otherwise ---------- */
const FROM_EMAIL = "simrat@wherehealthtech.com", FROM_NAME = "Simrat at wherehealthtech";
// The Brevo key lives only in Project Settings > Script Properties as BREVO_KEY (never in this file or the repo).
function brevoKey_() { return PropertiesService.getScriptProperties().getProperty("BREVO_KEY") || ""; }

/** Sends one email. Through Brevo if BREVO_KEY is set (falls back to Gmail if Brevo refuses), else through Gmail. */
function send_(to, subject, html, unsub) {
  const key = brevoKey_();
  if (key) {
    const body = { sender: { name: FROM_NAME, email: FROM_EMAIL }, to: [{ email: to }], replyTo: { email: FROM_EMAIL, name: "Simrat" },
      subject: subject, htmlContent: html };
    if (unsub) body.headers = { "List-Unsubscribe": "<" + unsub + ">", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click" };
    const r = UrlFetchApp.fetch("https://api.brevo.com/v3/smtp/email", { method: "post", contentType: "application/json",
      headers: { "api-key": key, accept: "application/json" }, payload: JSON.stringify(body), muteHttpExceptions: true });
    if (r.getResponseCode() < 300) return "brevo";
    console.warn("Brevo refused (" + r.getResponseCode() + "): " + r.getContentText().slice(0, 300) + " — sending through Gmail instead");
  }
  MailApp.sendEmail({ to: to, subject: subject, htmlBody: html, name: "wherehealthtech" });
  return "gmail";
}

/** How many more emails we can send today: Brevo's free plan allows 300 a day, Gmail about 100. */
function roomToday_() {
  if (!brevoKey_()) return MailApp.getRemainingDailyQuota();
  const p = PropertiesService.getScriptProperties(), day = Utilities.formatDate(new Date(), "UTC", "yyyy-MM-dd");
  const used = p.getProperty("BREVO_DAY") === day ? +p.getProperty("BREVO_USED") || 0 : 0;
  return 290 - used;
}
function countSend_() {
  if (!brevoKey_()) return;
  const p = PropertiesService.getScriptProperties(), day = Utilities.formatDate(new Date(), "UTC", "yyyy-MM-dd");
  const used = p.getProperty("BREVO_DAY") === day ? +p.getProperty("BREVO_USED") || 0 : 0;
  p.setProperties({ BREVO_DAY: day, BREVO_USED: String(used + 1) });
}

function welcome_(email, city) {
  if (roomToday_() < 5) return;
  const link = SITE + "/?s=email#" + citySlug_(city);
  const inner = h1_("You\'re on the list") +
    '<p style="margin:12px 0 0">Every Monday at 7 AM you\'ll get the health tech events happening in ' + h_(cityName_(city)) +
    ' that week, picked for clinicians, builders, operators and investors, plus the week in health tech news and one newsletter worth reading.</p>' + button_(link, "See what\'s on now");
  send_(email, "You're on the list for " + cityName_(city) + " health tech events", shell_(inner, email, "welcome"), unsubUrl_(email)); countSend_();
}

function eventHtml_(e, i) {
  const link = SITE + "/?s=email#e/" + encodeURIComponent(e.id);
  return '<div style="background:' + NOTE[(i || 0) % 2] + ';padding:16px 18px;margin:12px 0 0;border-radius:4px">' +
    '<div style="font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:' + MUTED + '">' + h_(e.day) + (e.w ? " · " + h_(e.w) : "") + '</div>' +
    (e.pick ? '<div style="display:inline-block;margin-top:6px;font-size:12px;font-weight:600;background:#fff;padding:2px 8px;border-radius:999px">Simrat\'s pick</div>' : "") +
    '<a href="' + link + '" style="display:block;margin:6px 0 4px;font:700 19px/1.25 ' + SERIF + ';color:' + INK + ';text-decoration:none">' + h_(e.t) + '</a>' +
    (e.v ? '<div style="font-size:14px;color:' + MUTED + '">' + h_(e.v) + '</div>' : "") +
    (e.y ? '<div style="font-size:15px;margin-top:8px;color:#2f3136">' + h_(e.y) + '</div>' : "") + '</div>';
}

function online_(list) {
  return list.length ? '<h2 style="font:400 20px/1.2 ' + SERIF + ';text-transform:uppercase;margin:32px 0 0;color:' + INK + '">Also online</h2>' + list.map(eventHtml_).join("") : "";
}

const LETTER_HEAD = ["Week of (the Monday)", "Subject line (optional)", "Your note", "Events", "News", "Newsletter pick"];

/** The "Monday note" tab: one row per week, written by Simrat. Creates the tab the first time. */
function letterTab_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let t = ss.getSheetByName("Monday note");
  if (!t) {
    t = ss.insertSheet("Monday note");
    t.appendRow(LETTER_HEAD); t.setFrozenRows(1);
    t.setColumnWidth(1, 150); t.setColumnWidth(2, 260); t.setColumnWidth(3, 620);
    t.getRange("C:C").setWrap(true); t.getRange("A:A").setNumberFormat("ddd, mmm d");
  }
  return t;
}

function nextMonday_(from) {
  const d = new Date(from || new Date()); d.setHours(12, 0, 0, 0);
  d.setDate(d.getDate() + ((8 - d.getDay()) % 7 || 7));
  return d;
}

/** This week's letter: the newest row dated within the last 6 days or the next 3. */
function letter_() {
  const t = letterTab_(), out = { subject: "", text: "", events: true, news: true, read: true };
  if (t.getLastRow() < 2) return out;
  const rows = t.getRange(2, 1, t.getLastRow() - 1, 6).getValues();
  const now = Date.now(); let best = null;
  rows.forEach(r => { const dt = new Date(r[0]).getTime(); if (dt && dt >= now - 6 * 864e5 && dt <= now + 3 * 864e5 && (!best || dt > best.dt)) best = { dt, r }; });
  if (!best) return out;
  const [, subj, text, ev, nw, rd] = best.r;
  return { subject: String(subj || "").trim(), text: String(text || "").trim(), events: ev !== false, news: nw !== false, read: rd !== false };
}

/** Her letter as email HTML: blank lines make paragraphs, "## " starts a heading, links become clickable. */
function letterHtml_(text) {
  if (!text) return "";
  const link = s => s.replace(/(https?:\/\/[^\s<]+[^\s<.,;:!?)\]'"])/g, '<a href="$1" style="color:' + INK + '">$1</a>');
  return '<div style="margin:16px 0 8px;font:17px/1.6 ' + SERIF + ';color:' + INK + '">' +
    text.split(/\n\s*\n/).map(p => p.trim()).filter(Boolean).map(p => /^##\s+/.test(p)
      ? '<h2 style="font:400 20px/1.2 ' + SERIF + ';text-transform:uppercase;margin:26px 0 8px">' + h_(p.replace(/^##\s+/, "")) + '</h2>'
      : '<p style="margin:0 0 14px">' + link(h_(p)).replace(/\n/g, "<br>") + '</p>').join("") +
    '<p style="margin:0;font-size:16px;color:' + MUTED + '">Simrat</p></div>';
}

function newsHtml_(news) {
  if (!news || !news.length) return "";
  return '<h2 style="font:400 20px/1.2 ' + SERIF + ';text-transform:uppercase;margin:32px 0 4px;color:' + INK + '">The week in health tech</h2>' +
    news.map(n => '<div style="padding:12px 0;border-bottom:1px solid #eadfcd">' +
      '<a href="' + h_(n.u) + '" style="font:700 16px/1.35 ' + SERIF + ';color:' + INK + ';text-decoration:none">' + h_(n.t) + '</a>' +
      (n.src ? '<div style="font-size:13px;color:' + MUTED + ';margin-top:2px">' + h_(n.src) + '</div>' : "") + '</div>').join("");
}

function readHtml_(r) {
  if (!r) return "";
  return '<h2 style="font:400 20px/1.2 ' + SERIF + ';text-transform:uppercase;margin:32px 0 0;color:' + INK + '">One newsletter worth reading</h2>' +
    '<div style="background:' + NOTE[1] + ';padding:16px 18px;margin:12px 0 0;border-radius:4px">' +
    '<a href="' + h_(r.u) + '" style="display:block;font:700 19px/1.25 ' + SERIF + ';color:' + INK + ';text-decoration:none">' + h_(r.t) + '</a>' +
    (r.by ? '<div style="font-size:14px;color:' + MUTED + '">by ' + h_(r.by) + '</div>' : "") +
    '<div style="font-size:15px;margin-top:8px;color:#2f3136">' + h_(r.why) + '</div></div>';
}

/** extra = { note, news, read } — the parts every city gets. */
function weekInner_(city, here, online, preview, extra) {
  const name = cityName_(city);
  extra = extra || {};
  const L = extra.letter || { events: true, news: true, read: true };
  const count = here.length ? here.length + " event" + (here.length > 1 ? "s" : "") + " in " + h_(name) : "A quiet week in " + h_(name);
  let html = "";
  if (L.text) {
    html += h1_((preview ? "Preview: " : "") + h_(L.subject || "This week in health tech")) + letterHtml_(L.text);
    if (L.events) html += '<h2 style="font:400 20px/1.2 ' + SERIF + ';text-transform:uppercase;margin:32px 0 0;color:' + INK + '">' + count + ' this week</h2>';
  } else {
    html += h1_((preview ? "Preview: " : "") + count) + '<p style="margin:0 0 6px;color:' + MUTED + '">Tap any event for the full note on why it\'s worth going.</p>';
  }
  if (L.events) html += here.map(eventHtml_).join("") + online_(online) + button_(SITE + "/?s=email#" + citySlug_(city), "See every " + h_(name) + " event");
  if (L.news) html += newsHtml_(extra.news);
  if (L.read) html += readHtml_(extra.read);
  return html + '<p style="margin:28px 0 0;font-size:14px;color:' + MUTED + '">Know someone who\'d like this? Send them <a href="' + SITE + '/newsletter/?s=fwd" style="color:' + INK + '">wherehealthtech.com/newsletter</a>.</p>';
}

function subject_(L, here, name) {
  if (L.text && L.subject) return L.subject;
  return here.length ? here.length + " health tech event" + (here.length > 1 ? "s" : "") + " in " + name + " this week" : "This week in health tech";
}

/** Saturday 10 AM: adds next Monday's row to the letter tab and emails Simrat the week's material to write from. */
function weekendDraft() {
  const t = letterTab_(), mon = nextMonday_();
  const have = t.getLastRow() > 1 && t.getRange(2, 1, t.getLastRow() - 1, 1).getValues().some(([d]) => d && Math.abs(new Date(d) - mon) < 864e5);
  if (!have) {
    t.appendRow([mon, "", "", true, true, true]);
    t.getRange(t.getLastRow(), 4, 1, 3).insertCheckboxes().check();
  }
  const res = UrlFetchApp.fetch(SITE + "/week.json?t=" + Date.now(), { muteHttpExceptions: true });
  const wk = res.getResponseCode() === 200 ? JSON.parse(res.getContentText()) : { cities: {} };
  const nyc = (wk.cities || {})["New York City"] || [];
  const link = SpreadsheetApp.getActiveSpreadsheet().getUrl() + "#gid=" + t.getSheetId();
  const inner = h1_("Your Monday note") +
    '<p style="margin:0 0 14px">Write it in the <b>Monday note</b> tab, in the row for ' + Utilities.formatDate(mon, "America/New_York", "EEE, MMM d") +
    '. A blank line starts a new paragraph, and a line starting with ## becomes a heading. Untick Events, News or Newsletter pick to leave that part out this week.</p>' +
    button_(link, "Open the Monday note tab") +
    '<p style="margin:22px 0 0;color:' + MUTED + '">If you leave the note empty, Monday\'s email goes out with just the events, news and pick. You\'ll get a preview on Sunday evening.</p>' +
    (nyc.length ? '<h2 style="font:400 20px/1.2 ' + SERIF + ';text-transform:uppercase;margin:32px 0 0;color:' + INK + '">New York this week</h2>' + nyc.map(eventHtml_).join("") : "") +
    newsHtml_(wk.news) + readHtml_(wk.read);
  send_(OWNER, "Write this week's Monday note", shell_(inner, OWNER, "week")); countSend_();
}

function sendWeekly() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sub = ss.getSheetByName("Subscribers");
  if (!sub || sub.getLastRow() < 2) return;
  if (sub.getLastColumn() < 6) sub.getRange(1, 6).setValue("Last sent");
  const res = UrlFetchApp.fetch(SITE + "/week.json?t=" + Date.now(), { muteHttpExceptions: true });
  if (res.getResponseCode() !== 200) throw new Error("week.json: HTTP " + res.getResponseCode());
  const wk = JSON.parse(res.getContentText()), cities = wk.cities || {};
  const extra = { letter: letter_(), news: wk.news || [], read: wk.read || null };
  const today = Utilities.formatDate(new Date(), "America/New_York", "yyyy-MM-dd");
  const rows = sub.getRange(2, 1, sub.getLastRow() - 1, 6).getValues();
  let sent = 0;
  for (let i = 0; i < rows.length; i++) {
    const [, email, city, , unsub, last] = rows[i];
    if (!email || unsub) continue;
    if (last && Utilities.formatDate(new Date(last), "America/New_York", "yyyy-MM-dd") === today) continue;   // already sent today
    if (roomToday_() < 2) break;                                                          // pick up the rest next run
    const here = cities[city] || [];
    const online = city === "Virtual" ? [] : (cities["Virtual"] || []).slice(0, 3);
    if (!here.length && !online.length && !extra.letter.text) continue;                                       // quiet week, no letter: send nothing
    const name = cityName_(city);
    const inner = weekInner_(city, here, online, false, extra);
    const subject = subject_(extra.letter, here, name);
    send_(email, subject, shell_(inner, email, "week"), unsubUrl_(email)); countSend_();
    sub.getRange(i + 2, 6).setValue(new Date());
    sent++;
  }
  console.log("sent " + sent);
}

/** Run once from the editor: schedules sendWeekly for Mondays at 7 AM New York time. */
function setupWeekly() {
  const jobs = ["sendWeekly", "weekendDraft", "previewWeekly"];
  ScriptApp.getProjectTriggers().filter(t => jobs.indexOf(t.getHandlerFunction()) >= 0).forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger("sendWeekly").timeBased().onWeekDay(ScriptApp.WeekDay.MONDAY).atHour(7).inTimezone("America/New_York").create();
  ScriptApp.newTrigger("weekendDraft").timeBased().onWeekDay(ScriptApp.WeekDay.SATURDAY).atHour(10).inTimezone("America/New_York").create();
  ScriptApp.newTrigger("previewWeekly").timeBased().onWeekDay(ScriptApp.WeekDay.SUNDAY).atHour(19).inTimezone("America/New_York").create();
  letterTab_();
  secret_();
}

/** Run from the editor to email yourself a preview of one city's Monday email. */
function previewWeekly() {
  const me = OWNER;   // preview goes only to the site owner
  const res = UrlFetchApp.fetch(SITE + "/week.json?t=" + Date.now(), { muteHttpExceptions: true });
  const wk = JSON.parse(res.getContentText()), cities = wk.cities || {};
  const extra = { letter: letter_(), news: wk.news || [], read: wk.read || null };
  const city = cities["New York City"] ? "New York City" : Object.keys(cities)[0];
  const here = cities[city] || [], online = (cities["Virtual"] || []).slice(0, 3);
  send_(me, "PREVIEW: " + subject_(extra.letter, here, cityName_(city)), shell_(weekInner_(city, here, online, true, extra), me, "week")); countSend_();
}
