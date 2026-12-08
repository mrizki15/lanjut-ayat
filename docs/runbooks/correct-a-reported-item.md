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

and this body:

```
Item: {surah}:{ayah}:{split_index}
Jawaban saya: <the option they picked, or "(belum dijawab)">
                                     ← blank line
Masalah: <their words>
```

So **the id is `{surah}:{ayah}:{split_index}`** — for example `2:196:36`. That string is
the item's key everywhere: in the dataset, in the share card, in the audit. It is
derived, never stored, so it cannot drift.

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
iid = "2:196:36"          # the id from the report
shard = json.load(open("items/juz30.json"))   # scope from the id's juz, or grep all
for it in shard["items"]:
    if f"{it['surah']}:{it['ayah']}:{it['split_index']}" == iid:
        print(json.dumps(it, ensure_ascii=False, indent=2))
PY
```

Not sure which scope? `grep -l '"surah": 2,' items/*.json`, or read
`items/index.json` → `shards` for the scope table. `juz30` is the launch scope and the
only one reachable from the UI today; the other shards are identical in shape.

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
reason: it is published in `index.json` as the audit trail, so write it for a stranger.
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
python3 -m unittest discover -s pipeline      # 43 tests, no network
node app/tools/test_core.js                    # selection, streak, Hari N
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

It must print the version the build printed. Then confirm the item is gone from the
served shard:

```sh
curl -s https://lanjutayat.my.id/data/juz30.json | grep -c '"2:196:36"'   # expect 0
```

## 6. What the reader sees

- **A device that has not opened the app since the deploy:** on its next online load the
  browser revalidates `sw.js` (`Cache-Control: no-cache`), the updated worker installs,
  fetches `data/index.json` and the shards into a cache named `sambung-<new version>`,
  and the old cache is deleted when it activates. Answer: the retired question no longer
  appears.
- **A device with today's question already pinned to the retired item:** the pin no longer
  resolves, so the app drops the pin, says **"Soal hari ini diperbarui. Data soal berubah,
  jadi kamu dapat soal baru."** and serves a different question for that date
  (`app/app.js`, the pin branch). This is the designed path; nothing to do by hand.
- **A device that already answered today:** the answer stays recorded for today. It is
  not re-asked, and the score already shown is not retracted. The item is simply absent
  from tomorrow.
- **An open tab:** nothing changes until reload. `data/` is cache-first inside a version;
  a version change is visible on the next load, not in a live tab.

## 7. Reply, then record

Reply to the report mail the same day: what was wrong, that the question is retired, and
the date. The `corrections` entry is the record — do not delete it later to "clean up";
it is why `index.json` can answer "why is this item missing" months from now.

Rollback, if the retirement was itself a mistake: remove the entry, rebuild, redeploy.
The version changes back to a new value again (never the old one — the reason string is
part of the hash), so devices pick the restored item up by the same route.

**Never:** hand-edit `items/*.json` and deploy; delete a gate rule to make an item pass;
retire an item without a reason string.
