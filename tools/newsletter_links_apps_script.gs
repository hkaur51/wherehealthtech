/**
 * wherehealthtech — newsletter event links (runs inside harsimrat5151@gmail.com, free).
 * Reads event newsletters from the last 21 days and returns the event links they contain
 * as JSON. The daily GitHub job calls this web app's URL (kept in the private GitHub secret NEWSLETTER_URL).
 * Only links are shared, never email text. Deploy: Web app, execute as Me, access Anyone.
 */
var QUERY = 'newer_than:21d (label:event-newsletters OR from:nycb2b@mail.beehiiv.com ' +
            'OR from:outofpocket.health OR from:docjobs.com OR from:lu.ma OR from:luma-mail.com ' +
            'OR from:eventbrite.com OR from:meetup.com OR from:substack.com OR from:beehiiv.com) ' +
            '(event OR events OR meetup OR rsvp OR register)';
// Every link in the newsletter (many are click-tracking redirects); the GitHub job follows them
// and keeps only real event pages.
var LINK = /href="(https:\/\/[^"]+)"/gi;

function doGet() {
  var cache = CacheService.getScriptCache(), hit = cache.get('links');
  if (hit) return out(hit);
  var seen = {}, links = [];
  GmailApp.search(QUERY, 0, 60).forEach(function (t) {
    t.getMessages().slice(-1).forEach(function (m) {
      var from = (m.getFrom().match(/@([^>]+)/) || [, ''])[1];
      var body = m.getBody(), mm;
      while ((mm = LINK.exec(body))) {
        var u = mm[1].replace(/&amp;/g, '&').replace(/[?&]utm_[^&]*/g, '').replace(/[.,;]+$/, '');
        if (!seen[u] && !/unsubscribe|preferences|manage/i.test(u)) { seen[u] = 1; links.push({ url: u, from: from }); }
      }
    });
  });
  var json = JSON.stringify({ links: links.slice(0, 600) });
  cache.put('links', json, 3600);
  return out(json);
}
function out(s) { return ContentService.createTextOutput(s).setMimeType(ContentService.MimeType.JSON); }
