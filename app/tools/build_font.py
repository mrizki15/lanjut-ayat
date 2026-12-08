#!/usr/bin/env python3
"""Step 0 font gate: subset Amiri Quran for the Qur'an text, then prove the
subset shapes exactly like the upstream face.

Licence gate first — Amiri Quran 1.003, SIL Open Font License 1.1, upstream
`aliftype/amiri` release 1.003 (2025-06-13). The licence text ships in
`app/fonts/OFL.txt`; the upstream bytes are kept in `app/fonts/upstream/` so the
subset is reproducible and auditable.

Why a subset is not a formality: HarfBuzz normalises before it shapes, so
U+0627 U+0653 becomes U+0622 at shape time even though the source bytes never
spell U+0622. A subset built from the raw codepoints alone loses that glyph and
emits a bare maddah — silently wrong Uthmani. The closure below adds every NFC
composition target the corpus can produce.

Verification is an equivalence proof, not a heuristic: all 6,236 verses are
shaped with the upstream face and the subset, and both runs must agree
glyph-for-glyph on cluster, advance and x/y offset.

Usage: python3 app/tools/build_font.py    exit 0 = gate passed.
"""
import json
import os
import subprocess
import sys
import unicodedata

import uharfbuzz as hb

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UPSTREAM = os.path.join(ROOT, "app/fonts/upstream/AmiriQuran.ttf")
SUBSET_TTF = os.path.join(ROOT, "app/fonts/amiri-quran-subset.ttf")   # verification only
WOFF2 = os.path.join(ROOT, "app/fonts/amiri-quran-subset.woff2")       # shipped
SRC = os.path.join(ROOT, "pipeline/vendor/quran-uthmani.json")


def codepoints(text):
    """Every codepoint the shaper can see: the raw bytes plus their NFC forms."""
    cps = {ord(c) for c in text}
    i, n = 0, len(text)
    while i < n:
        j = i + 1
        while j < n and unicodedata.combining(text[j]):
            j += 1
        cps |= {ord(c) for c in unicodedata.normalize("NFC", text[i:j])}
        i = j
    return sorted(cps)


def subset(unicodes, out):
    cmd = [sys.executable, "-m", "fontTools.subset", UPSTREAM, f"--unicodes={unicodes}",
           "--layout-features=*", "--name-IDs=*", "--notdef-outline", "--output-file=" + out]
    if out.endswith(".woff2"):
        cmd.insert(-1, "--flavor=woff2")
    subprocess.run(cmd, check=True, capture_output=True)


def shape(path, text):
    font = hb.Font(hb.Face(hb.Blob.from_file_path(path)))
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf)
    return buf


def main() -> int:
    verses = [v["text"] for s in json.load(open(SRC, encoding="utf-8")) for v in s["verses"]]
    cps = codepoints("".join(verses))
    uni = ",".join(f"U+{c:04X}" for c in cps)

    subset(uni, SUBSET_TTF)
    subset(uni, WOFF2)

    fails, tofu, positioned = [], 0, 0
    for text in verses:
        a, b = shape(UPSTREAM, text), shape(SUBSET_TTF, text)
        if len(a.glyph_infos) != len(b.glyph_infos):
            fails.append(f"glyph count {len(a.glyph_infos)} vs {len(b.glyph_infos)}: {text[:40]}")
            continue
        for ia, ib, pa, pb in zip(a.glyph_infos, b.glyph_infos, a.glyph_positions, b.glyph_positions):
            tofu += ib.codepoint == 0
            if (ia.cluster, pa.x_advance, pa.y_advance, pa.x_offset, pa.y_offset) != (
                ib.cluster, pb.x_advance, pb.y_advance, pb.x_offset, pb.y_offset):
                fails.append(f"shape differs at cluster {ia.cluster}: {text[:40]}")
                break
        positioned += sum(1 for p in b.glyph_positions if p.x_offset or p.y_offset)

    print(f"upstream      Amiri Quran 1.003, OFL 1.1, {os.path.getsize(UPSTREAM)} bytes ttf")
    print(f"subset woff2  {os.path.getsize(WOFF2)} bytes, {len(cps)} codepoints ({len(cps) - len({ord(c) for c in ''.join(verses)})} from NFC closure)")
    print(f"verses shaped {len(verses)}")
    print(f"tofu glyphs   {tofu}")
    print(f"GPOS-positioned glyphs across corpus {positioned}")

    if tofu:
        fails.append(f"{tofu} .notdef glyphs")
    if positioned == 0:
        fails.append("no GPOS mark positioning at all")
    if fails:
        print("GATE FAILED")
        for f in fails[:20]:
            print("  -", f)
        return 1
    print("GATE PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
