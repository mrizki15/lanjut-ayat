# Sambung Ayat — dataset pipeline (M1)

Turns the Tanzil `uthmani` Qur'an text into the item dataset `dataset-contract.md`
freezes for the app. Reproducible, deterministic, and blocking-verified: if the
published bytes do not reproduce the source, the build fails instead of shipping.

## One command

```
python3 pipeline/sambung.py
```

Python 3 stdlib only — a clean checkout needs nothing installed. The source files
are vendored under `pipeline/vendor/` (1.7 MB total) and are committed, so the
build needs no network. If a vendor file is missing, the pipeline fetches it once
from the URL pinned in `pins.json` and refuses to run on any hash mismatch.

```
python3 -m unittest discover -s pipeline -v     # 45 tests, no network
python3 pipeline/spike_step0.py                 # M1 Step 0 go/no-go evidence
```

## Outputs

| Path | What | Committed? |
|---|---|---|
| `items/index.json` | `juz` table (30 entries), `surah_juz` map, `precache`, gate config, attribution, `source.sha256` | no |
| `items/juz01..30.json` | one shard per juz, all items (enabled and disabled) | no |
| `audit/audit-100.md` | seeded 100-item human-readable sample | no |

`items/` and `audit/` are build output and gitignored: the build is the artifact,
not the bytes. `dataset_version` is `sha256(source + distractor source + gate
config)`, so any change to any of the three changes every filename the app would
cache.

## Source text

Tanzil Quran Text, `uthmani` script, CC BY 3.0. 114 surahs / 6,236 verses, Hafs
order. Every shard and the index carry the project's copyright notice verbatim,
plus the licence URL.

`tanzil.net` did not answer from this machine (TCP timeout on 2026-12-07), so the
bytes came from the mirror `quran-json.risanb.com`, which is what `m0-licensing.md`
§4 prescribes for exactly this case. Two hashes are recorded:

- `sha256` of the file this pipeline reads: `572be0ab…c9cf610` (1,546,968 bytes),
  matching the M0-3 record;
- the upstream `txt-2` hash the mirror declares for it: `adaebb37…eb4b761`.

The text is never normalised, re-spaced, trimmed or rewritten. Splitting an ayah
into fragment + continuation is the only transformation applied to it, and
verification proves `fragment + " " + continuation` equals the source bytes.
5,782 of 6,236 verses are not in NFC — recorded as a fact about the file in
`index.normalisation`, never applied.

## Contract notes

- An item is exactly `dataset-contract.md` §2: `surah, ayah, split_index, juz,
  correct_continuation, distractors[3]{text,surah,ayah,similarity}, enabled`. No
  extra field, no stored id. `juz` is the item's juz; the distractor bucket
  (`DISTRACTOR_SCOPES`, `distractor_scope(juz)`) is build-internal and never
  published — the retired `scope_tags` field is gone.
- `id = "{surah}:{ayah}:{split_index}"` is derived, never written.
- **Consumers must sort ids as strings, not parse them.** `100:10:2` sorts before
  `99:1:2`. The shards are already in that order; anything that re-sorts must use
  the same comparison or it will disagree with the build.
- One item per eligible ayah. 605 ayat are too short to split and are absent, not
  disabled.
- Shards contain enabled *and* disabled items; `index.juz[n-1].enabled` (0-based,
  index + 1 = juz) is the number the app may offer, and `index.juz[n-1].open` is the
  gate. The app filters on `enabled`.
- The basmalah is detected structurally — the base-letter skeleton of a verse's
  first four tokens compared against 1:1's own first four — never by a literal.
  That is what makes the two spellings (shadda in 95 and 97, none elsewhere) and
  Al-Fatihah's different arrangement fall out correctly instead of needing a list.
- The absolute-ayah → `surah:ayah` join is derived from the source's own verse
  order, never from a table. Every number the CC0 list names is range-checked
  against 1..6,236 and fails the build otherwise.
- Juz boundaries are the one table in the file (`JUZ_STARTS`): the source carries
  no juz mark, so they cannot be derived.

## Gates

Named in `GATE_RULES`, counted in the build output, all thresholds in
`gate_config` inside `index.json` so the app and the pipeline cannot disagree.

| Rule | Meaning |
|---|---|
| `distractor_count` | exactly 3 distractors, 4 options |
| `length_words` | each option within ±2 words of the answer |
| `length_chars` | the answer is never the longest or shortest option by bytes |
| `similarity` | enough options open with a word the source itself puts after the fragment's last word |
| `pause_mark` | no pause mark adjacent to the split; enumerated codepoints, never a pattern |
| `split_position` | ≥2 words before and after the split, basmalah excluded from the fragment |
| `single_answer` | four distinct option texts, provenance tags in the allowed set |

`length_words` never fires by construction: selection slices every option to the
answer's word count (or ±1 when the pool is thin), so a 3-word deviation cannot
reach the gate. It stays as a safety net for a future selection change.

## Distractors

Curated first where the curated pair is usable, otherwise a heuristic fallback:

1. `mutashabih` — a verse the CC0 list (`Waqar144/Quran_Mutashabihat_Data`,
   CC0-1.0) pairs with this one.
2. `fallback` — a verse opening from the corpus.

Either way the text is a verbatim prefix of the named verse, and verification
checks the tag against the list *in both directions*: `mutashabih` must resolve to
a curated pair, `fallback` must not.

Plausibility outranks curation in selection on purpose. A curated mutashabih whose
opening cannot follow this fragment is a visibly wrong option, not a good
distractor — and that is why the curated list contributes a small share of the
slots (see `build-output.txt`): of the 1,555 ayat with a curated relative, only
580 have one whose opening can follow the fragment at any split. The measurement
is reported rather than worked around.

## Determinism

No clock, no randomness, no dict-order dependence, no network on the build path.
A seeded audit sample uses `sha256("<seed>|<id>")` ordering, not `random`. Three
consecutive builds of the same checkout produce byte-identical `items/*.json` and
`audit/audit-100.md`; the build verifies its own output by re-reading the files
from disk.
