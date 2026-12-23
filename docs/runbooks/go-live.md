# Go live (M7 launch gate)

Two things live here: the one line only Rizki may set, and the honest record of what the
counter can and cannot answer. §3 is the launch-morning check list.

## 1. Open a juz — the one line, and its proof

`OPEN_JUZ` in `pipeline/sambung.py` is the list of juz the build offers. It is `[30]`
today: Juz 30 is the launch scope, and the other 29 are listed and locked in the picker
until Rizki has read their audit sample (PRD D9, the M4 gate).

Opening another juz is Rizki's call. The whole change is the constant:

```sh
cd ~/Projects/sambung-ayat
# pipeline/sambung.py → OPEN_JUZ = [30, 29]   (add the juz whose sample is read and whose fit is swept)
python3 pipeline/sambung.py
python3 -m unittest discover -s pipeline
```

Two conditions decide `open` in `index.json`, both in the build: the juz is in `OPEN_JUZ`,
and it has at least `min_items_to_offer` (10) enabled items. The build prints `open` or
`locked` per juz, and `NOT OFFERED (<10)` for a juz below the floor — below the floor it
stays locked whatever the list says.

A third condition is not in the build at all: the 360×536 fit sweep (RAID R35). Opening
any juz beyond 30 needs that sweep re-measured for that juz, and it cannot be produced —
the per-item fit exclusions cannot be produced from the pipeline today, and per juz they
were never recorded. Today's 360×536 verdict on Juz 30 rests on a 30-question sample of
its 249 enabled items. The full sweep needs browser automation, which is unapproved
(R35's blocker row), so **no juz beyond 30 opens today**, whatever `OPEN_JUZ` says.

The served index is the only place the gate has to be right: the picker reads `open`
from `/data/index.json`, renders a locked juz disabled with `belum dibuka`, and `/juz/<n>`
for a locked juz lands on the picker with a notice. Check it from outside:

```sh
curl -s https://lanjutayat.my.id/data/index.json | python3 -c '
import json, sys
idx = json.load(sys.stdin)
print(idx["dataset_version"], [i + 1 for i, j in enumerate(idx["juz"]) if j["open"]])'
# expect: <dataset_version> [30]   (and the juz you just opened, if any)
```

Opening a juz changes `dataset_version`, which changes the service worker's cache name,
so every device picks the shard up on its next online load.

## 2. What the counter reports, and what it cannot

Shipped: Cloudflare Web Analytics, the free cookie-free beacon, as a `<script>` in
`app/index.html` with the site token. It sets no cookie and writes no storage, so there
is no consent step and no banner (PRD §7).

Verified on the live origin, not assumed:

- `document.cookie` on `https://lanjutayat.my.id/` is the empty string;
- the Network panel shows `beacon.min.js` and a `POST /cdn-cgi/rum` (the proxied-site
  endpoint), and no other third-party request;
- the page has no consent UI — there is nothing in the markup to show one.

**What it produces.** Its documented metrics are *Visits*, *Page views*, *Page load
time* and *Core Web Vitals*; its dimensions are *Host, Path, Referer (host), Country,
Device type, Browser, OS, Site, Navigation type, Exclude bots*
(<https://developers.cloudflare.com/web-analytics/data-metrics/high-level-metrics/>,
<https://developers.cloudflare.com/web-analytics/data-metrics/dimensions/>). A *visit*
is a page view whose referer host does not match the site — one visit may contain
several page views.

**What it cannot produce.** It has no custom events and no UTM support, and it does not
log query strings (<https://developers.cloudflare.com/web-analytics/faq/>). Read against
PRD v0.8 §6, whose measured metrics are **Practice visits per day** (primary) and
**Scope page views**, **Referrer hosts**, **Reports per 1,000 practice visits** and
**Infaq taps and dismissals** (secondary):

| PRD v0.8 §6 | Produced? | Why |
|---|---|---|
| **Practice visits per day** (primary) | **Partly — page views on the practice paths** | The practice surface is path-based by requirement: `/juz/<n>` and `/surah/<n>` are their own paths (`app/_redirects`), so a visit that opened the drill shows up as page views on them. Read it as usage, not as unique learners: there is no visitor identifier, so one person twice and two people once are the same number. |
| **Scope page views** | **Yes — page views by *Path*** | *Path* is a documented dimension and each scope is its own path, so the per-juz and per-surah read is direct. This decides where the next audit read goes. |
| **Referrer hosts** | **Yes — the *Referer (host)* dimension** | Documented, so the channel list (search, direct and teacher links) is readable as it stands. |
| **Reports per 1,000 practice visits** | **Half — the numerator is the report mail, not the beacon** | A report is an e-mail to the queue (see `correct-a-reported-item.md`); the beacon sees no in-product action. The number is countable by hand: count the report mails, divide by the practice visits the beacon does give. |
| **Infaq taps and dismissals** | **No** | No custom events, so a tap or a dismissal is invisible unless the QRIS surface makes it a path change — and the QRIS surface is not shipped. Read manually and say so. |

PRD v0.8 §6's six **unmeasured** metrics stay unmeasured here and are not to be
estimated: **D7 return**, **questions answered**, **answer accuracy**, **per-user
practice adoption**, **share → visitor**, and **which set a shared link carried**. An
arrival on `/set` is a countable page view; the seed and the scope inside its query
string are not — the beacon logs no query strings.

Three consequences, stated rather than worked around:

1. The beacon answers **"did anyone come, from where, which scope did they open, and how
   fast did it load"**. It answers nothing about what a visitor did once a question was
   on screen: no option tapped, no answer given, no return counted.
2. Of PRD v0.8 §6's decision rules, **Too easy or too hard** cannot be read from this
   instrument at all — the rule itself sends you to the audit sample and the reports —
   and **Cadence** only works if the QRIS surface makes taps countable, otherwise it is
   a manual read. **No audience**, **One scope dominates** and **Weak items** read off
   practice visits, scope page views and reports per 1,000 practice visits; **No
   launch-date rescue** needs no metric. A rule that does need an event path needs a
   first-party one — a Pages Function writing to KV/D1, or Zaraz with a custom event —
   which is new work and a product decision, not a configuration change.
3. No number here is a proxy for a §6 number. Visit counts are visit counts.

The readout page that would display any of this is deliberately out of M7 (it is
recallable, and with no traffic it has nothing to show). The beacon's data is retained by
Cloudflare in the dashboard, so the page reads history when it is built.

## 3. Launch-morning checks

The Pages routing answers `200 text/html` for a *missing* path when a catch-all rule is
present (RAID R19), so a status code alone proves nothing about a static file. Assert
`content-type` and the body — Pages omits `content-length` on the compressed HTML.

```sh
# www answers and redirects in one hop, path and query preserved
curl -sI https://www.lanjutayat.my.id/        # expect 301 + location: https://lanjutayat.my.id/
curl -sI 'https://www.lanjutayat.my.id/x?y=1' # expect 301 + location: https://lanjutayat.my.id/x?y=1

# www is on the certificate (a 301 the browser refuses to read is still dead)
echo | openssl s_client -connect www.lanjutayat.my.id:443 -servername www.lanjutayat.my.id 2>/dev/null \
  | openssl x509 -noout -text | grep -A1 'Subject Alternative Name'

# robots.txt and sitemap.xml are their own content types, not the HTML fallback
curl -sI https://lanjutayat.my.id/robots.txt   # expect text/plain
curl -sI https://lanjutayat.my.id/sitemap.xml  # expect application/xml, not text/html
curl -s  https://lanjutayat.my.id/sitemap.xml  # one <url>, the apex only

# the deep links are real routes: 200 + text/html + the app's own markup
for p in /juz/29 /surah/67 '/set?s=k7q2&scope=juz30&n=10&v=x'; do
  curl -sI "https://lanjutayat.my.id$p" | grep -iE '^(HTTP|content-type)'   # 200 + text/html
  curl -s  "https://lanjutayat.my.id$p" | grep -c 'id="juz-grid"'           # 1
done
# the rewrites are narrow in the repo, not on the wire: the live origin answers
# 200 text/html for an unlisted path too — there is no 404.html in app/, so Pages
# falls back to the app (verified 2026-12-23), and an unlisted-path status proves
# nothing either way. The narrowing is visible only here:
grep -vE '^\s*(#|$)' app/_redirects
# expect exactly three rules: /juz/*, /surah/*, /set → /index.html 200

# the pre-rename project is not the product any more
curl -sI https://sambung-ayat-9m3.pages.dev/   # expect 301 + location: https://lanjutayat.my.id/

# the origin still serves the app and the gate is what the build printed
curl -s https://lanjutayat.my.id/data/index.json | python3 -c '
import json, sys
idx = json.load(sys.stdin)
print(idx["dataset_version"], [i + 1 for i, j in enumerate(idx["juz"]) if j["open"]])'
node app/tools/test_core.js
```

Keep the `sambung-ayat` Pages project itself: its redirect costs nothing and deleting it
is Rizki's call. The project stays in the dashboard with its old deployments in history.
