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
# pipeline/sambung.py → OPEN_JUZ = [30, 29]   (add the juz whose sample is read)
python3 pipeline/sambung.py
python3 -m unittest discover -s pipeline
```

Two conditions decide `open` in `index.json`, both in the build: the juz is in `OPEN_JUZ`,
and it has at least `min_items_to_offer` (10) enabled items. The build prints `open` or
`locked` per juz, and `NOT OFFERED (<10)` for a juz below the floor — below the floor it
stays locked whatever the list says.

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
PRD §6:

| PRD §6 | Produced? | Why |
|---|---|---|
| **Share → new visitor** (primary) | **No, not as a join** | A share tap is an in-product action and the beacon takes no events. A WhatsApp or Telegram tap usually arrives with no referer at all, so it is indistinguishable from a typed visit and lands in *direct*. You can see visit volume and referer hosts; you cannot say which visit came from a set link, nor count the links. |
| **D2 return** | **No** | No cohort or returning-visitor metric, and no identifier to join one day's visit to another's. |
| **7-day return** | **No** | Nothing is kept across sessions except the picker selection, and it is never sent anywhere. |
| **Practice sessions per returning user per week** | **No** | Same as D2; practice is the whole product now, and a session is an in-product action the beacon cannot see. |
| **Scope adoption** | **No** | Choosing a scope is an in-product action; no event path exists. |
| **Infaq tap rate, by rung** | **No** | No custom events; infaq is deferred anyway (PRD v0.3). |
| **Dismissals per user** | **No** | Same reason. |
| **Answer accuracy** | **No** | Same reason. |

Two consequences, stated rather than worked around:

1. The beacon answers **"did anyone come, from where, and how fast did it load"**. It
   answers nothing about what a visitor did once the page loaded.
2. PRD §6's primary metric and two of its decision rules (the 20-card kill rule; the
   cadence rule) need a number this instrument cannot produce. Only a first-party event
   path can — a Pages Function writing to KV/D1, or Zaraz with a custom event — which is
   new work and a product decision, not a configuration change.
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
# and the rewrites are narrow: an unlisted path is a 404, not the app
curl -sI https://lanjutayat.my.id/nope | head -1     # expect 404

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
