/**
 * wherehealthtech — newsletter event links (runs inside harsimrat5151@gmail.com, free).
 * Reads event newsletters from the last 21 days and returns the event links they contain
 * as JSON. The daily GitHub job calls this web app's URL (config.json "newsletter_url").
 * Only links are shared, never email text. Deploy: Web app, execute as Me, access Anyone.
 */
var QUERY = 'newer_than:21d (label:event-newsletters OR from:nycb2b@mail.beehiiv.com ' +
            'OR from:outofpocket.health OR from:docjobs.com OR from:lu.ma OR from:luma-mail.com ' +
            'OR from:eventbrite.com OR from:meetup.com OR from:substack.com OR from:beehiiv.com) ' +
            '(event OR events OR meetup OR rsvp OR register)';
var LINK = /https:\/\/(?:lu\.ma|luma\.com|(?:www\.)?eventbrite\.com\/e|(?:www\.)?meetup\.com\/[^\/\s"]+\/events|partiful\.com\/e|[a-z0-9.-]+\/(?:events?|e)\/)[^\s"'<>)]+/gi;

function doGet() {
  var cache = CacheService.getScriptCache(), hit = cache.get('links');
  if (hit) return out(hit);
  var seen = {}, links = [];
  GmailApp.search(QUERY, 0, 60).forEach(function (t) {
    t.getMessages().slice(-1).forEach(function (m) {
      var from = (m.getFrom().match(/@([^>]+)/) || [, ''])[1];
      (m.getBody().match(LINK) || []).forEach(function (u) {
        u = u.replace(/&amp;/g, '&').replace(/[?&]utm_[^&]*/g, '').replace(/[.,;]+$/, '');
        if (!seen[u] && !/unsubscribe|preferences|manage/i.test(u)) { seen[u] = 1; links.push({ url: u, from: from }); }
      });
    });
  });
  var json = JSON.stringify({ links: links.slice(0, 250) });
  cache.put('links', json, 3600);
  return out(json);
}
function out(s) { return ContentService.createTextOutput(s).setMimeType(ContentService.MimeType.JSON); }
