# Correct a reported item, same day (SA-19)

A reader has e-mailed a report about one question. This page is the whole procedure:
read it top to bottom and you need no other context — no knowledge of the pipeline,
the app or the service worker.

**Owner and promise:** the queue is `mochamadrizki2000@gmail.com` (M0-4, closed
2026-12-08). The promise is same-day correction (PRD §7 content requirements, Q12).
Reply to the reporter the same day even when the answer is "no change needed".

---

## 0. What arrives, and what it tells you

The report link in the footer builds a mail with this subject:

```
Laporan soal Lanjut Ayat {surah}:{ayah}:{split_index}
```

and this body (`reportHref`, `app/app.js` ~line 55):

```
Item: {surah}:{ayah}:{split_index}
Juz: {juz}
Jawaban saya: <the option they picked, or "(belum dijawab)">
                                     ← blank line
Masalah: <their words>
```

The footer link reads **`Laporkan soal {surah}:{ayah}:{split_index}`** (`setReport`,
`app/app.js` ~line 80).

So **the id is `{surah}:{ayah}:{split_index}`** — for example `2:196:36`. It is derived
by `Core.idOf` (`app/core.js:7`) and stored nowhere: a shard item carries `surah`,
`ayah` and `split_index`, and no id string appears in any shard. The derived id is the
key in `gate_config.corrections` (published in `index.json`), in the report mail, and
in the audit sample table (`~/product/sambung-ayat/tools/audit_sample.py`, whose ids
read `78:6:2`).

A **suggestion** mail has the subject `Saran Lanjut Ayat <version>` and carries the app
version and the scope. That is not a report; it is product input, and it does not use
this page.

## 1. Decide whether the item is actually wrong

A reported item has one of exactly three outcomes. Say which one in your reply.

| Report says | Verdict | Action |
|---|---|---|
| The Arabic text is wrong / a word is missing | **Cannot be true** | The build compares `fragment + " " + continuation` against the Tanzil source bytes for every enabled item and fails if one differs (`app/tools/build_data.py`). Nothing ships unverified. Check the source anyway (step 2) if the reporter is specific, then reply with the source text at that ayah. |
| The question is weak or unfair — the split gives the answer away, the options are guessable, the distractor reads as plausible when it is not | **Retire the item** | Step 3. |
| The reporter misread a correct question | **No change** | Reply with the reason. No code, no deploy. |

Retiring is the only same-day repair, and it is deliberate: the text cannot be wrong,
so the fix is to stop offering the question, not to rewrite scripture.

## 2. Find the item

```sh
cd ~/Projects/sambung-ayat
python3 - <<'PY'
import json
iid = "2:196:36"                              # the id from the report
surah = int(iid.split(":")[0])
idx = json.load(open("items/index.json"))
for juz in idx["surah_juz"][str(surah)]:      # "2" → [1, 2, 3]: one surah spans juz
    path = idx["juz"][juz - 1]["file"]        # "items/juz01.json" …
    for it in json.load(open(path))["items"]:
        if f"{it['surah']}:{it['ayah']}:{it['split_index']}" == iid:
            print(path)
            print(json.dumps(it, ensure_ascii=False, indent=2))
PY
```

An id carries no juz — `2:196:36` is surah 2, which spans juz 1–3. `items/index.json`
has no `shards` key: it has `juz[]` (30 entries: `file`, `open`, `enabled`,
`excluded_by_fit`, `bytes`, `gzip_bytes`) and `surah_juz` (114 surahs → their juz
list, e.g. `"2": [1, 2, 3]`), which is what the script reads to pick the shard. A grep
is only a hint — `grep -l '"surah":2,' items/juz*.json` also matches a juz that merely
borrows that surah as a distractor source. All 30 shards are emitted; only `juz30` is
`open`, so it is the only scope the UI reaches, and the other 29 are the same shape.

A disabled item (`"enabled": false`) was never offered and cannot have been reported —
if that is what you find, check the id in the report against the mail once more.

## 3. Retire it

One entry in the corrections map in `pipeline/sambung.py` — inside `GATE_CONFIG`,
under `corrections`:

```python
    "corrections": {
        "2:196:36": "2026-12-12 report: the split sits inside a clause and reads as a false start",
    },
```

The key must be **exactly** the id the report printed. The value is the date and the
reason: it is published in `index.json` under `gate_config.corrections` as the audit
trail, so write it for a stranger.
The build fails if a key names no shipped item, so a typo cannot quietly retire
nothing.

Why a retirement and not an edit: an edit to `items/*.json` is build output — gitignored,
overwritten by the next build, and invisible to a device that already cached the shard.
The map is inside `dataset_version`'s hash, so a retirement changes the version, which
changes the service worker's cache name, which is what makes the fix reach a device that
has already been here.

## 4. Rebuild and prove it

```sh
python3 pipeline/sambung.py
```

Expect, in the output:

- `corrections 1 item(s) retired by report`
- a `dataset …` line whose value **differs from the published one** — that difference is
  the cache-busting, not a side effect;
- `items … enabled` one lower than before;
- no `VERIFICATION FAILED`, exit code 0. The build re-reads its own output and checks
  every gate, the id order, the byte sizes and the correction keys before it returns.

Then the two suites:

```sh
python3 -m unittest discover -s pipeline      # 45 tests, no network
node app/tools/test_core.js                    # derived ids, seededOrder, seededSet
```

If either fails, stop and fix — the deploy ships whatever is on disk. Note the order: the
pipeline **writes `items/` and only then verifies**, so a `VERIFICATION FAILED` run has
already replaced `items/`, and `deploy.sh` does not re-run the pipeline — it only
re-stages `app/data/` from whatever `items/` holds. After a failed verification, fix the
map and rebuild until the build itself prints `verified`, before deploying anything.

## 5. Republish

```sh
sh app/tools/deploy.sh
```

That regenerates `app/data/` from `items/`, stages a clean `dist/`, and uploads it to
the `lanjutayat` Pages project. No `sw.js` change and no app-code change is needed:
the cache name follows the version.

Confirm from outside the machine:

```sh
curl -s https://lanjutayat.my.id/data/index.json | python3 -c 'import json,sys; print(json.load(sys.stdin)["dataset_version"])'
```

It must print the version the build printed. The shard never stores an id string, so
grepping it for the id proves nothing — it prints 0 for a live shipped item too. Confirm
the retirement where it is actually recorded instead: the id and its reason sit in
`gate_config.corrections` in the served `index.json`, and the item reads `"enabled":
false` in the served shard, with that shard's enabled count one lower than before.

```sh
curl -s https://lanjutayat.my.id/data/index.json | python3 -c '
import json, sys
print(json.dumps(json.load(sys.stdin)["gate_config"]["corrections"], indent=2, ensure_ascii=False))'
# expect the id and the reason string you wrote

# the item's shard is juz30.json in this example, so the id is a juz30 id
curl -s https://lanjutayat.my.id/data/juz30.json | python3 -c '
import json, sys
s = json.load(sys.stdin)
hit = [it for it in s["items"] if (it["surah"], it["ayah"], it["split_index"]) == (78, 6, 2)]
print(hit[0]["enabled"], sum(it["enabled"] for it in s["items"]))'
# expect: False <juz30's enabled count, one lower than the served count before the deploy>
```

## 6. What the reader sees

- **A device that has not opened the app since the deploy:** on its next online load the
  worker fetches `data/index.json` from the network (the one data file that is
  network-first), sees a `dataset_version` its cache is not named for, adopts a new
  `sambung-<version>` cache, seeds the shell and the precached scope into it, and
  deletes every other `sambung-*` cache (`app/sw.js`, `adopt` and `activate`). The
  retired item then reads `"enabled": false` in the shard it was served from, and the
  app only offers enabled items (`app/app.js` ~384). Answer: the retired question is no
  longer offered.
- **In-app the change arrives as an offer, not a forced reload:** a running tab compares
  the served `dataset_version` against the one it booted on and shows **`Data terbaru
  tersedia — Muat ulang`** (`offerIfPending`, `app/app.js` ~588), with `Versi data
  <old> → <new>` in the footer. The offer waits until the answer is in
  (`updateAllowed`, ~586), so a learner mid-question is not interrupted. Tapping `Muat
  ulang` reloads and runs the new data.
- **Only the scope is stored.** Nothing about an answer survives a visit: `sambung.scope`
  — the picker selection — is the only key written (`KEY`, `app/app.js` ~8). The three
  retired keys (`sambung.pin`, `sambung.answer`, `sambung.streak`) are deleted at boot
  (`LEGACY`, ~11, removed ~633). There is no per-day state to reconcile; the next
  question simply comes from the new data.
- **A `/set` link made before the publish:** the link carries `v=<the version it was
  made from>`, so opening it after a publish shows **"Set ini dibuat dari data yang
  berbeda, jadi nomor soalnya bisa bergeser."** (`app/app.js` ~541) instead of quietly
  substituting items. A link made after the publish carries the new `v` and says
  nothing.
- **An open tab:** nothing changes until it reloads. `data/` is cache-first inside a
  version; the new version is visible on the next load, not in a live tab.

## 7. Reply, then record

Reply to the report mail the same day: what was wrong, that the question is retired, and
the date. The `corrections` entry is the record — do not delete it later to "clean up";
it is why `index.json` can answer "why is this item missing" months from now.

Rollback, if the retirement was itself a mistake: remove the entry, rebuild, redeploy.
The version changes back to a new value again (never the old one — the reason string is
part of the hash), so devices pick the restored item up by the same route.

**Never:** hand-edit `items/*.json` and deploy; delete a gate rule to make an item pass;
retire an item without a reason string.
