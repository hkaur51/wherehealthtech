/**
 * wherehealthtech: Simrat's picks from her own Google Calendar (runs in simratkaur2020, read-only, free).
 * Only events that carry an event-page link (Luma, Eventbrite, Partiful, Meetup) leave the calendar:
 * those are RSVP invites. Personal meetings, calls and Gmail-made events have no such link and are
 * never returned. The site then keeps only the health tech ones.
 * Deploy: Web app, execute as Me, access Anyone. Its URL lives in the private GitHub secret CALENDAR_URLS.
 */
var LINK = /https:\/\/(?:lu\.ma|luma\.com|(?:www\.)?eventbrite\.[a-z.]+\/e|partiful\.com\/e|(?:www\.)?meetup\.com\/[^\/\s"]+\/events)\/[^\s"'<>)]+/i;

var KEY = "(set in the live script only, never in this repo)";   // the private secret ends with ?k=KEY

function doGet(e) {
  if (!e || !e.parameter || e.parameter.k !== KEY) return ContentService.createTextOutput("{}").setMimeType(ContentService.MimeType.JSON);
  var now = new Date();
  var from = new Date(now.getFullYear(), now.getMonth() - 1, 1);           // calendar page shows last month too
  var to = new Date(now.getTime() + 90 * 864e5);
  var tz = "America/New_York", fmt = "yyyy-MM-dd'T'HH:mmXXX", seen = {}, out = [];
  CalendarApp.getAllOwnedCalendars().forEach(function (cal) {
    cal.getEvents(from, to).forEach(function (ev) {
      var text = (ev.getDescription() || "") + " " + (ev.getLocation() || "");
      var m = text.match(LINK);
      if (!m) return;
      var url = m[0].replace(/&amp;/g, "&").replace(/[?&]pk=[^&\s]*/, "").replace(/[.,;]+$/, "");
      if (seen[url]) return;
      seen[url] = 1;
      out.push({
        url: url, title: ev.getTitle(),
        start: Utilities.formatDate(ev.getStartTime(), tz, fmt),
        end: Utilities.formatDate(ev.getEndTime(), tz, fmt),
        location: (ev.getLocation() || "").slice(0, 200),
        about: (ev.getDescription() || "").replace(/https?:\/\/\S+/g, "").slice(0, 1500)
      });
    });
  });
  return ContentService.createTextOutput(JSON.stringify({ events: out })).setMimeType(ContentService.MimeType.JSON);
}
