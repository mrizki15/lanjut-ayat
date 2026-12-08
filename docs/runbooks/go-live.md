# Go live (M7 launch gate)

Two things live here: the one line only Rizki may set, and the honest record of what the
counter can and cannot answer. §3 is the launch-morning check list.

## 1. Set `EPOCH` — the one line, and its proof

`EPOCH` in `app/core.js` is the date **the first question becomes public**. It is not
the build date, and it is not the day the repository was last touched. A card printed on
launch morning must read `Hari 1`; if the constant is left at a build date, the first
stranger reads `Hari 56` and is told the product has two months of history it does not
have (RAID R18).

Rizki names the date. Setting it is the whole change:

```sh
cd ~/Projects/sambung-ayat
# app/core.js → const EPOCH = 'YYYY-MM-DD';   (the launch date)
node app/tools/test_core.js
```

The check is runnable and does not need a browser. `test_core.js` derives every date it
asserts from `Core.EPOCH`, so it stays green when the constant moves and still fails if
the arithmetic is wrong:

- `dayNumber(EPOCH)` is **1** — a launch-day card reads Hari 1;
- `dayNumber(EPOCH + 1)` is 2, `+24` is 25 (across a year boundary), `+365` is 366;
- a clock **before** the epoch clamps to 1 instead of printing Hari 0 or a negative.

It also prints the day the constant produces **today**, which is the number a card would
show right now. Before launch that number is always `Hari 1` — the clamp working, not the
arithmetic — so **a pre-launch read proves nothing about the date**; only launch morning
does:

```
core: all checks passed — EPOCH 2026-12-16, today 2026-12-09 reads Hari 1
```

Then deploy (`sh app/tools/deploy.sh`) and read a card on a phone on launch morning: the
line above the score must say `Hari 1`. Note which surface that is — the counter is **only
on the share card**, never on the page. The page header shows the scope and the streak
(`Runtutan 0`); `Hari N` is drawn by `drawCard()` in `app.js`. So the launch-morning check
is: answer, tap *Bagikan hasil*, and read the card's third line.

Afterwards this fix costs a deploy and renumbers everyone, so it is done once, before the
first real user.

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
| **Share → new visitor** (primary) | **No, not as a join** | A share tap is an in-product action and the beacon takes no events. A WhatsApp or Telegram tap usually arrives with no referer at all, so it is indistinguishable from a typed visit and lands in *direct*. You can see visit volume and referer hosts; you cannot say which card produced a visit, nor count the cards. |
| **D2 return** | **No** | No cohort or returning-visitor metric, and no identifier to join one day's visit to another's. |
| **7-day streak** | **No** | The streak lives in `localStorage` and is never sent anywhere. |
| **Practice sessions per returning user per week** | **No** | Same as D2; and practice mode (M4) is not shipped. |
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

The Pages fallback answers `200 text/html` for a *missing* path (RAID R19), so a status
code proves nothing about a static file. Assert `content-type` and `content-length`.

```sh
# www answers and redirects in one hop, path and query preserved
curl -sI https://www.lanjutayat.my.id/        # expect 301 + location: https://lanjutayat.my.id/
curl -sI 'https://www.lanjutayat.my.id/x?y=1' # expect 301 + location: https://lanjutayat.my.id/x?y=1

# www is on the certificate (a 301 the browser refuses to read is still dead)
echo | openssl s_client -connect www.lanjutayat.my.id:443 -servername www.lanjutayat.my.id 2>/dev/null \
  | openssl x509 -noout -text | grep -A1 'Subject Alternative Name'

# robots.txt and sitemap.xml are their own content types, not the HTML fallback
curl -sI https://lanjutayat.my.id/robots.txt   # expect text/plain, a small content-length, not text/html
curl -sI https://lanjutayat.my.id/sitemap.xml  # expect application/xml, not text/html
curl -s  https://lanjutayat.my.id/sitemap.xml  # one <url>, the apex only

# the pre-rename project is not the product any more
curl -sI https://sambung-ayat-9m3.pages.dev/   # expect 301 + location: https://lanjutayat.my.id/

# the origin still serves the app
curl -s https://lanjutayat.my.id/data/index.json | python3 -c 'import json,sys; print(json.load(sys.stdin)["dataset_version"])'
node app/tools/test_core.js
```

Keep the `sambung-ayat` Pages project itself: its redirect costs nothing and deleting it
is Rizki's call. The project stays in the dashboard with its old deployments in history.
