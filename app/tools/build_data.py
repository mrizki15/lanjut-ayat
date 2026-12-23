#!/usr/bin/env python3
"""Stage the M1 dataset for the app, and derive the one thing the frozen item
shape does not carry: the fragment shown before the answer.

`dataset-contract.md` §2 stores `split_index` and `correct_continuation` but not
words [0, split_index). Those words exist only in the pinned source text, so the
app cannot show a fragment without them. This script derives a per-scope
`id -> fragment` map at deploy time from `pipeline/vendor/quran-uthmani.json`,
leaving `items/` byte-identical and `dataset_version` untouched.

Gap to raise at the next contract revision: add `fragment` to §2 so the shard
carries it and this step disappears.

Usage: python3 app/tools/build_data.py     exit 0 = staged and verified.
"""
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ITEMS = os.path.join(ROOT, "items")
SRC = os.path.join(ROOT, "pipeline/vendor/quran-uthmani.json")
OUT = os.path.join(ROOT, "app/data")


def main() -> int:
    index = json.load(open(os.path.join(ITEMS, "index.json"), encoding="utf-8"))
    verses = {
        (s["id"], v["id"]): v["text"]
        for s in json.load(open(SRC, encoding="utf-8"))
        for v in s["verses"]
    }

    os.makedirs(os.path.join(OUT, "frag"), exist_ok=True)
    shutil.copyfile(os.path.join(ITEMS, "index.json"), os.path.join(OUT, "index.json"))

    failures = []
    total = 0
    for n, meta in enumerate(index["juz"], start=1):
        scope = f"juz{n:02d}"
        shutil.copyfile(os.path.join(ROOT, meta["file"]), os.path.join(OUT, f"{scope}.json"))
        shard = json.load(open(os.path.join(OUT, f"{scope}.json"), encoding="utf-8"))
        frags = {}
        for it in shard["items"]:
            if not it["enabled"]:
                continue
            source = verses[(it["surah"], it["ayah"])]
            words = source.split(" ")
            fragment = " ".join(words[: it["split_index"]])
            # The only transformation the text allows is this split; prove it.
            # Equality also proves the fragment ends on a word boundary: it can
            # only hold if a space sits exactly where the fragment stops.
            if fragment + " " + it["correct_continuation"] != source:
                failures.append(f"{scope} {it['surah']}:{it['ayah']}:{it['split_index']}")
            # Exactly one right answer, never a duplicate option: the seeded
            # permutation must not be able to hide the correct choice in a tie.
            texts = [it["correct_continuation"]] + [d["text"] for d in it["distractors"]]
            if len(texts) != 4 or len(set(texts)) != 4:
                failures.append(f"{scope} options {it['surah']}:{it['ayah']}:{it['split_index']}")
            frags[f"{it['surah']}:{it['ayah']}:{it['split_index']}"] = fragment
        with open(os.path.join(OUT, "frag", f"{scope}.json"), "w", encoding="utf-8") as fh:
            json.dump(frags, fh, ensure_ascii=False, separators=(",", ":"))
        total += len(frags)
        print(f"{scope:9s} {len(frags):5d} fragments  {os.path.getsize(os.path.join(OUT, 'frag', f'{scope}.json')):7d} bytes")

    # Retired shard files must not survive in the staged tree: the app never
    # asks for them, so a leftover bucket or `all.json` would ship silently and
    # keep the old payload in the upload.
    keep = {"index.json"} | {f"juz{n:02d}.json" for n in range(1, 31)}
    for d in (OUT, os.path.join(OUT, "frag")):
        for name in os.listdir(d):
            if name.endswith(".json") and name not in keep:
                os.remove(os.path.join(d, name))

    if failures:
        print("SPLIT VERIFICATION FAILED")
        for f in failures[:20]:
            print("  -", f)
        return 1
    print(f"split verified for {total} enabled items; fragment + ' ' + continuation == source bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
