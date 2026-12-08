# Lanjut Ayat

A daily Qur'an verse-continuation quiz (*sambung ayat*) for Indonesian memorisers.
One question a day: a fragment of an ayah, four candidate continuations, the answer
revealed with its surah and ayah number. Free, no account, installable, works offline.

**Live:** <https://lanjutayat.my.id>

## What it is

- **One question per day**, drawn deterministically from a versioned dataset by date,
  so every device sees the same question and nobody can re-roll it.
- **A streak that means something** — it survives a missed day only as a recorded
  break, and it lives in `localStorage`, not on a server.
- **Distractors that are real ayah tails** from the same scope with the same word
  count, so the question cannot be answered on shape alone.
- **No backend.** Static files on Cloudflare Pages; no database, no login. The one
  third-party script is Cloudflare's cookie-free analytics beacon — no cookies, no
  consent banner, nothing in `localStorage`, `sessionStorage` or the cookie jar after
  a load. `docs/runbooks/go-live.md` §2 states what it does and does not count.

## Repository layout

| Path | What |
|---|---|
| `app/` | The shipped site: `index.html`, `app.js`, `core.js`, `sw.js`, fonts, icons |
| `app/tools/` | `build_data.py`, `build_font.py`, `deploy.sh`, `test_core.js` — tooling, never uploaded |
| `pipeline/` | The dataset build. Turns the Tanzil text into versioned item shards. See `pipeline/README.md` |
| `pipeline/vendor/` | Vendored source text and distractor source, so the build needs no network |
| `docs/evidence/` | Verification screenshots and rendered artifacts, kept as record |
| `docs/runbooks/` | `go-live.md` — the launch-morning checks and what the counter can and cannot report; `correct-a-reported-item.md` — SA-19, the same-day fix |

`items/`, `audit/` and `dist/` are build output and gitignored: the build is the
artifact, not the bytes.

## Run it locally

No build step for the app itself.

```sh
python3 -m http.server --directory app 8765   # then open http://localhost:8765/
```

Rebuild the dataset (Python 3, stdlib only — nothing to install):

```sh
python3 pipeline/sambung.py
python3 -m unittest discover -s pipeline -v   # pipeline tests, no network
node app/tools/test_core.js                   # streak and selection arithmetic
```

## Deploy

```sh
sh app/tools/deploy.sh
```

Regenerates the dataset, stages a clean `dist/` — excluding tooling, the upstream
font face and the subset TTF used for the shaping proof — and uploads it to the
Cloudflare Pages project `lanjutayat` with `wrangler`. Requires `pnpm` and
Cloudflare credentials.

## Data and attribution

The Qur'an text is **Tanzil Quran Text**, `uthmani` script, 114 surahs / 6,236
verses, used under [CC BY 3.0](https://tanzil.net/docs/tanzil_project). It is
reproduced **byte for byte**: never normalised, re-spaced, trimmed or rewritten.
Splitting an ayah into fragment + continuation is the only transformation, and the
build proves `fragment + " " + continuation` equals the source bytes before
shipping.

The text is **not a mushaf**. It is a quiz dataset with no claim to ritual use;
for recitation, use a printed or properly verified mushaf.

The Arabic face is a subset of **Amiri Quran**, SIL Open Font License 1.1. The
licence text ships with the site at `/fonts/OFL.txt`.

## Licence

© 2026 Mochamad Rizki. **All rights reserved.** The code is not open source.
The Qur'an text and the font remain under their own licences, described above.
