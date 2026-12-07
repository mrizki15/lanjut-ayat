#!/usr/bin/env python3
"""M1 Step 0 — 1-day go/no-go spike. Read-only, writes nothing but stdout.

Answers the five questions the brief asks before the pipeline is trusted:
hash of the bytes used, token count, 20 candidate split points, the basmalah
detector on 9 / 95 / 97 / 2, the normalisation form observed; then the CC0
list's entry count and shape, and five absolute ayah numbers resolved to
surah:ayah against the text.

    python3 pipeline/spike_step0.py
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sambung as S


def main():
    pins = S.load_pins()
    paths = S.ensure_vendor(pins)
    verses, notices = S.load_verses(paths["text"])
    abs_join = S.build_abs_join(verses)
    juz_of = S.build_juz_of(abs_join)
    cfg = S.GATE_CONFIG

    print("=== 1. bytes and hash ===")
    print(f"file            {os.path.basename(paths['text'])}  {os.path.getsize(paths['text'])} bytes")
    print(f"sha256 (used)   {S.sha256_file(paths['text'])}")
    print(f"sha256 (pinned) {pins['text']['sha256']}  match={S.sha256_file(paths['text']) == pins['text']['sha256']}")
    print(f"upstream txt-2  {pins['text']['upstream_sha256']}  (declared by the mirror, not fetched)")
    print(f"tanzil.net      unreachable from this host on 2026-12-07 (TCP timeout); bytes came from the mirror")
    print(f"chapters        {len({v['surah'] for v in verses})}, verses {len(verses)}")
    print(f"copyright       {len(notices)} distinct notice(s) in the file, verbatim")
    print(f"distractor file {os.path.basename(paths['distractors'])}  {os.path.getsize(paths['distractors'])} bytes")
    print(f"  sha256        {S.sha256_file(paths['distractors'])}")

    print("\n=== 2. tokens ===")
    toks = [S.tokenize(v["text"]) for v in verses]
    total = sum(len(t) for t in toks)
    print(f"space-split tokens, all verses  {total}")
    print(f"round-trip ' '.join(tokens) == source text for every verse: "
          f"{all(S.detokenize(t) == v['text'] for t, v in zip(toks, verses))}")
    print(f"verses with 1 token {sum(1 for t in toks if len(t) == 1)}, "
          f"2 {sum(1 for t in toks if len(t) == 2)}, "
          f"<4 {sum(1 for t in toks if len(t) < 4)}")

    print("\n=== 3. twenty candidate split points ===")
    print("abs  ayah      n  p  split  fragment -> continuation")
    for j in range(20):
        i = (j * 311 + 3) % len(verses)
        v, t = verses[i], toks[i]
        p = S.basmalah_prefix(v["surah"], v["ayah"], t, S.basmalah_skel(verses))
        sp = S.choose_split(len(t), p, cfg)
        if sp is None:
            print(f"{i+1:5} {v['surah']}:{v['ayah']:<6} {len(t):3} {p:2}  none  (too short to split)")
            continue
        print(f"{i+1:5} {v['surah']}:{v['ayah']:<6} {len(t):3} {p:2}  {sp:5}  "
              f"{S.detokenize(t[:sp])} -> {S.detokenize(t[sp:])}")

    print("\n=== 4. basmalah detector (structural, no literal) ===")
    skel = S.basmalah_skel(verses)
    print(f"anchor from 1:1 base skeleton: {skel}")
    hits = {s: [S.skeleton(x) for x in toks[[i for i, v in enumerate(verses)
                                             if v["surah"] == s and v["ayah"] == 1][0]][:4]] == skel
            for s in range(1, 115)}
    embedded = [s for s, m in hits.items() if m and s != 1]
    print(f"verse 1 starts with the basmalah: {len(embedded)} surahs (expect 112), missing {[s for s in range(2, 115) if not hits[s]]}")
    for s in (1, 2, 9, 95, 97):
        i = [k for k, v in enumerate(verses) if v["surah"] == s and v["ayah"] == 1][0]
        t = toks[i]
        p = S.basmalah_prefix(s, 1, t, skel)
        raw = t[0]
        cps = " ".join(f"U+{ord(c):04X}" for c in raw)
        print(f"  {s}:1  prefix={p}  token0={raw!r}  [{cps}]  skeleton={S.skeleton(raw)!r}")
    print(f"  spelling variants: shadda on token0 of 95/97 only -> "
          f"{len({toks[[k for k, v in enumerate(verses) if v['surah'] == s and v['ayah'] == 1][0]][0] for s in (95, 97)}) == 1} and identical to each other")

    print("\n=== 5. normalisation actually observed ===")
    non_nfc = sum(1 for v in verses if S.unicodedata.normalize("NFC", v["text"]) != v["text"])
    form = "none" if non_nfc == 0 else ("NFC" if non_nfc == len(verses) else "mixed")
    print(f"verses not in NFC          {non_nfc} of {len(verses)} ({100 * non_nfc / len(verses):.1f}%)")
    print(f"recorded form              {form!r}  (a fact about the file, never a step applied)")
    print(f"1:1 raw codepoints         {' '.join('U+%04X' % ord(c) for c in verses[0]['text'][:4])}")
    print(f"1:1 NFC codepoints         {' '.join('U+%04X' % ord(c) for c in S.unicodedata.normalize('NFC', verses[0]['text'])[:4])}")

    print("\n=== 6. distractor source shape ===")
    with open(paths["distractors"], encoding="utf-8") as f:
        raw = json.load(f)
    entries = [e for juz in raw for e in raw[juz]]
    src_kinds = {}
    mut_kinds = {}
    for e in entries:
        src_kinds[type(e["src"]["ayah"]).__name__] = src_kinds.get(type(e["src"]["ayah"]).__name__, 0) + 1
        for m in e["muts"]:
            mut_kinds[type(m["ayah"]).__name__] = mut_kinds.get(type(m["ayah"]).__name__, 0) + 1
    relation, meta = S.load_curated(paths["distractors"])
    nums = set()
    for e in entries:
        for side in [e["src"]["ayah"]] + [m["ayah"] for m in e["muts"]]:
            nums.update(side if isinstance(side, list) else [side])
    print(f"juz keys                   {len(raw)} ({sorted(raw, key=int)[0]}..{sorted(raw, key=int)[-1]})")
    print(f"entries                    {len(entries)}  (documented 1,348)")
    print(f"entry keys                 {sorted({k for e in entries for k in e})}")
    print(f"src.ayah types             {src_kinds}")
    print(f"muts[].ayah types          {mut_kinds}   <-- documented as int only; 52 are [N,M] ranges")
    print(f"muts per entry             {min(len(e['muts']) for e in entries)}..{max(len(e['muts']) for e in entries)}")
    print(f"absolute ayah range        {min(nums)}..{max(nums)}  distinct {len(nums)}")
    print(f"outside 1..6236            {[n for n in sorted(nums) if not 1 <= n <= 6236]}")
    print(f"resolved pairs (symmetric) {meta['pairs']}, ayat with at least one relative {len(relation)}")

    print("\n=== 7. five absolute ayah numbers resolved against the text ===")
    for n in (9, 1162, 3161, 3472, 6236):
        s, a = abs_join[n - 1]
        print(f"  abs {n:5} -> {s}:{a}  {S.detokenize(S.tokenize(verses[n - 1]['text'])[:8])}")

    print("\n=== verdict ===")
    checks = [
        ("hash reproduces the M0-3 record", S.sha256_file(paths["text"]) == pins["text"]["sha256"]),
        ("114 / 6,236", len({v["surah"] for v in verses}) == 114 and len(verses) == 6236),
        ("token concatenation reproduces every verse", all(S.detokenize(t) == v["text"] for t, v in zip(toks, verses))),
        ("basmalah detected in 112 surahs", len(embedded) == 112),
        ("basmalah missing only where it should be (9)", [s for s in range(2, 115) if not hits[s]] == [9]),
        ("distractor list has 1,348 entries", len(entries) == 1348),
        ("absolute numbers inside 1..6,236", all(1 <= n <= 6236 for n in nums)),
        ("every absolute number resolves to a surah:ayah", len(abs_join) == 6236),
    ]
    for label, ok in checks:
        print(f"  [{'GO ' if ok else 'NO '}] {label}")
    print(f"\n30 juz partition covers {len(juz_of)} verses; juz30 = "
          f"{sum(1 for j in juz_of if j == 30)} verses across surahs 78-114")
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
