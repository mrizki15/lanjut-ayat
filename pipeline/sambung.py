#!/usr/bin/env python3
"""Sambung Ayat — dataset pipeline.

One command:  python3 pipeline/sambung.py

Reads the pinned Tanzil `uthmani` text and the CC0 mutashabihat list from
pipeline/vendor/ (fetching them once if absent), then emits, per
dataset-contract.md: items/*.json shards, items/index.json, audit/audit-100.md.

Hard rule this file exists to enforce: the Qur'an text is never normalised,
re-spaced or rewritten anywhere. Splitting an ayah into fragment + continuation
is the only transformation, and verification proves that fragment + " " +
continuation reproduces the source bytes exactly.

Stdlib only, so a clean checkout needs nothing but python3.
"""

import gzip
import hashlib
import json
import os
import shutil
import sys
import unicodedata
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
VENDOR = os.path.join(HERE, "vendor")
ITEMS_DIR = os.path.join(REPO, "items")
AUDIT_DIR = os.path.join(REPO, "audit")

# ---------------------------------------------------------------- contract §1
SCOPE_IDS = ["juz30", "juz01_05", "juz06_15", "juz16_29", "all"]
PRECACHE = ["juz30"]

# Engineering Leader's numbers, contract §3. The index is the app's boot path,
# so it gets a hard ceiling and the build asserts it.
INDEX_MAX_BYTES = 4096

# Juz boundaries. Not derivable from the text (the source carries no juz mark),
# so it is a reference table — unlike the absolute-ayah join, which must be
# derived from verse order and is (see build_abs_join).
JUZ_STARTS = [
    (1, 1), (2, 142), (2, 253), (3, 93), (4, 24), (4, 148), (5, 82), (6, 111),
    (7, 88), (8, 41), (9, 93), (11, 6), (12, 53), (15, 1), (17, 1), (18, 75),
    (21, 1), (23, 1), (25, 21), (27, 56), (29, 46), (33, 31), (36, 28),
    (39, 32), (41, 47), (46, 1), (51, 31), (58, 1), (67, 1), (78, 1),
]

# Enumerated, never pattern-matched. Uthmani carries marks inside U+06D6..U+06ED
# that look like pause marks and are not: U+06E5/06E6 are small waw/yeh, part of
# the rasm and here separate tokens; U+06E9 is the sajdah sign; U+06DF..U+06E8
# are small high marks. A regex over the block would flag all of them.
PAUSE_MARKS = [
    "U+06D6",  # small high ligature sad with lam with alef
    "U+06D7",  # small high ligature qaf with lam with alef
    "U+06D8",  # small high meem initial form
    "U+06D9",  # small high lam with alef
    "U+06DA",  # small high jeem
    "U+06DB",  # small high three dots
    "U+06DC",  # small high seen
    "U+06DE",  # start of rub el hizb
    "U+06EA",  # empty centre low stop
    "U+06EB",  # empty centre high stop
    "U+06EC",  # rounded high stop with filled centre
]

GATE_CONFIG = {
    "length_word_delta_max": 2,
    "length_char_extreme_forbidden": True,
    "similarity": {
        "source_id": "Waqar144/Quran_Mutashabihat_Data",
        "source_license": "CC0-1.0",
        # An option is a plausible continuation when its first word is one the
        # source itself puts after the fragment's last word somewhere. The
        # threshold counts how many of the three options must clear that bar.
        "min_plausible_distractors": 1,
    },
    "pause_marks": PAUSE_MARKS,
    "min_words_before_split": 2,
    "min_words_after_split": 2,
    "required_option_count": 4,
    "required_distractors": 3,
    "min_items_to_offer": 10,
    "audit_sample_size": 100,
    "audit_seed": "sambung-ayat/audit/1",
    "distractor_pool_successor_words": 40,
    "distractor_pool_per_successor": 3,
    "distractor_pool_spread": 40,
}

GATE_RULES = [
    "distractor_count",
    "length_words",
    "length_chars",
    "similarity",
    "pause_mark",
    "split_position",
    "single_answer",
]


# ---------------------------------------------------------------- utilities
def jbytes(obj):
    """Deterministic JSON bytes: fixed key order from the dict, no whitespace."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tokenize(text):
    """The one tokenizer in this pipeline. Words are separated by U+0020."""
    return text.split(" ")


def detokenize(tokens):
    return " ".join(tokens)


def skeleton(token):
    """Base-letter skeleton: combining marks dropped, alef variants unified.

    Used only to detect the basmalah structurally, so the two spellings the
    source uses (shadda present in 95/97, absent elsewhere) compare equal.
    """
    out = []
    for ch in unicodedata.normalize("NFD", token):
        if unicodedata.category(ch) == "Mn":
            continue
        if ch in "\u0622\u0623\u0625\u0671":
            ch = "\u0627"
        out.append(ch)
    return "".join(out)


# ---------------------------------------------------------------- sources
def load_pins():
    with open(os.path.join(HERE, "pins.json"), encoding="utf-8") as f:
        return json.load(f)


def ensure_vendor(pins):
    """Fetch a pinned file once; a hash that changed is a rebuild, not a run."""
    os.makedirs(VENDOR, exist_ok=True)
    for role in ("text", "distractors"):
        pin = pins[role]
        path = os.path.join(VENDOR, pin["path"])
        if not os.path.exists(path):
            print(f"fetch {role}: {pin['url']}", file=sys.stderr)
            req = urllib.request.Request(pin["url"], headers={"User-Agent": "sambung-ayat-pipeline/1"})
            with urllib.request.urlopen(req, timeout=120) as r:
                tmp = path + ".part"
                with open(tmp, "wb") as f:
                    shutil.copyfileobj(r, f)
            os.replace(tmp, path)
        got = sha256_file(path)
        if got != pin["sha256"]:
            raise SystemExit(
                f"pinned {role} file changed: {pin['path']}\n"
                f"  expected sha256 {pin['sha256']}\n  actual   sha256 {got}\n"
                "A new source file is a dataset rebuild, not a routine run — update pins.json deliberately."
            )
        if os.path.getsize(path) != pin["bytes"]:
            raise SystemExit(f"{pin['path']}: byte size {os.path.getsize(path)} != pinned {pin['bytes']}")
    return {
        "text": os.path.join(VENDOR, pins["text"]["path"]),
        "distractors": os.path.join(VENDOR, pins["distractors"]["path"]),
    }


def load_verses(path):
    """Absolute Hafs order: verse n (1-based) is the n-th item of this list."""
    with open(path, encoding="utf-8") as f:
        chapters = json.load(f)
    verses, notices = [], set()
    for ch in chapters:
        notices.add(ch["notice"])
        for v in ch["verses"]:
            verses.append({"surah": ch["id"], "ayah": v["id"], "text": v["text"]})
    return verses, notices


def build_abs_join(verses):
    """absolute 1..6236 -> (surah, ayah), derived from the text's own order.

    Never a hardcoded table: contract §2. Ambiguity or a hole is fatal.
    """
    absmap = [(v["surah"], v["ayah"]) for v in verses]
    if len(set(absmap)) != len(absmap):
        raise SystemExit("source verse keys are not unique — absolute join would be ambiguous")
    if absmap[0] != (1, 1):
        raise SystemExit(f"first verse is {absmap[0]}, expected (1, 1)")
    for i in range(1, len(absmap)):
        ps, pa = absmap[i - 1]
        s, a = absmap[i]
        if s == ps and a != pa + 1:
            raise SystemExit(f"ayah numbering breaks at {ps}:{pa} -> {s}:{a}")
        if s not in (ps, ps + 1):
            raise SystemExit(f"surah order breaks at {ps}:{pa} -> {s}:{a}")
    return absmap


def build_juz_of(abs_join):
    """juz number for each absolute verse, from JUZ_STARTS."""
    if len(JUZ_STARTS) != 30:
        raise SystemExit(f"JUZ_STARTS has {len(JUZ_STARTS)} entries, expected 30")
    where = {sa: i + 1 for i, sa in enumerate(abs_join)}
    missing = [sa for sa in JUZ_STARTS if sa not in where]
    if missing:
        raise SystemExit(f"JUZ_STARTS names verses the text does not have: {missing}")
    starts = [where[sa] for sa in JUZ_STARTS]
    if starts[0] != 1 or starts != sorted(starts):
        raise SystemExit("JUZ_STARTS is not a strictly increasing partition starting at 1:1")
    juz_of = []
    for i in range(1, len(abs_join) + 1):
        j = 0
        while j + 1 < 30 and starts[j + 1] <= i:
            j += 1
        juz_of.append(j + 1)
    return juz_of


def scopes_for(juz):
    tags = []
    if juz == 30:
        tags.append("juz30")
    if 1 <= juz <= 5:
        tags.append("juz01_05")
    if 6 <= juz <= 15:
        tags.append("juz06_15")
    if 16 <= juz <= 29:
        tags.append("juz16_29")
    tags.append("all")
    return tags


# ---------------------------------------------------------------- basmalah
def basmalah_skel(verses):
    """The basmalah's base skeleton, taken from 1:1 — the source's own basmalah.

    No literal is typed anywhere, so the shadda spelling in 95/97 cannot be
    missed: shadda is a combining mark and drops out of the skeleton.
    """
    first = tokenize(verses[0]["text"])
    if len(first) != 4:
        raise SystemExit(f"1:1 has {len(first)} tokens, expected 4 — basmalah detector cannot be anchored")
    return [skeleton(t) for t in first]


def basmalah_prefix(surah, ayah, tokens, skel):
    """Number of leading tokens that are the basmalah: 0 or 4.

    0 in Al-Fatihah, where the basmalah *is* verse 1 and is therefore the verse;
    0 in At-Tawbah, which has none; 4 in the other 112 surahs, whose verse 1
    carries the basmalah as part of the source text.
    """
    if surah == 1:
        return 0
    if len(tokens) >= 4 and [skeleton(t) for t in tokens[:4]] == skel:
        return 4
    return 0


# ---------------------------------------------------------------- distractors
def load_curated(path):
    """CC0 mutashabihat list -> symmetric relation over absolute verse numbers.

    Documented shape is {src:{ayah: N|[N,M]}, muts:[{ayah: N}]}. In the file as
    fetched, 95 values are lists, on both sides, and every one is a consecutive
    run written out in full ([1059,1060,1061], [1835,...,1840]) — so [first,
    last] and the literal list agree. Both forms are expanded the same way.
    `ctx` is a presentation hint and is not used.
    """
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if sorted(data, key=int) != [str(i) for i in range(1, 31)]:
        raise SystemExit(f"mutashabihat list juz keys are not '1'..'30': {sorted(data, key=int)}")

    def expand(v):
        if isinstance(v, list):
            if len(v) < 2 or v != list(range(v[0], v[-1] + 1)):
                raise SystemExit(f"mutashabihat list is not a consecutive [from, ...] range: {v}")
            return list(range(v[0], v[-1] + 1))
        return [v]

    relation, entries, pairs = {}, 0, 0
    for juz in sorted(data, key=int):
        for e in data[juz]:
            entries += 1
            src = expand(e["src"]["ayah"])
            muts = [n for m in e["muts"] for n in expand(m["ayah"])]
            for a in src:
                for b in muts:
                    if a == b:
                        continue
                    relation.setdefault(a, set()).add(b)
                    relation.setdefault(b, set()).add(a)
                    pairs += 1
    return relation, {"entries": entries, "pairs": pairs}


def check_abs_range(relation, verse_count):
    """Every absolute number the CC0 list names must resolve against this text."""
    bad = sorted(n for n in relation if not 1 <= n <= verse_count)
    if bad:
        raise SystemExit(
            f"mutashabihat list names absolute ayat outside 1..{verse_count}: {bad[:10]}"
        )


def build_successors(verses):
    """word -> {words the source itself puts immediately after it}.

    Corpus-derived, so a "plausible continuation" claim needs no external list
    and no hand-typed word list. 77,881 token pairs, one pass.
    """
    succ = {}
    for v in verses:
        t = tokenize(v["text"])
        for a, b in zip(t, t[1:]):
            succ.setdefault(a, set()).add(b)
    return succ


def shared_bigrams(a, b):
    ga = {tuple(a[i:i + 2]) for i in range(len(a) - 1)}
    gb = {tuple(b[i:i + 2]) for i in range(len(b) - 1)}
    return len(ga & gb)


def spread_sample(seq, k):
    """k occurrences evenly spaced across the Qur'an, not the first k.

    Picking the ends of the list biases every distractor towards Al-Baqarah, so
    the picks sit at the centre of k equal buckets. Deterministic, no shuffling.
    """
    m = len(seq)
    picks = [(2 * i + 1) * m // (2 * k) for i in range(k)]
    return [seq[i] for i in dict.fromkeys(picks)]


def candidate_pool(abs_no, tokens, split, first_tok_idx, successors, relation, cfg, verse_count):
    """Bounded, deterministic candidate pool for one item's distractors."""
    pool, seen = [], set()

    def add(n):
        if n == abs_no or n in seen or not 1 <= n <= verse_count:
            return
        seen.add(n)
        pool.append(n)

    for n in sorted(relation.get(abs_no, ())):
        add(n)
    for w in [w for w in sorted(successors.get(tokens[split - 1], ())) if w in first_tok_idx][
        : cfg["distractor_pool_successor_words"]
    ]:
        for n in spread_sample(first_tok_idx[w], cfg["distractor_pool_per_successor"]):
            add(n)
    for j in range(cfg["distractor_pool_spread"]):
        add((abs_no * 37 + j * 149) % verse_count + 1)
    return pool


def pick_distractors(abs_no, corr, fragment_last, pool, verses, successors, relation, cfg):
    """Three distractors: plausible continuations first, curated mutashabih second.

    Length bracketing is deliberate. If the correct continuation is the longest
    or the shortest option, the answer is guessable from length alone, and
    slicing every option to the same word count makes that a coin flip on rank.
    Selection therefore insists on one shorter and one longer option, so the
    length gate is a safety net rather than the thing that kills half the set.

    Plausibility outranks curation here on purpose: a curated mutashabih whose
    opening cannot follow this fragment is a visibly wrong option, not a good
    distractor. Where a curated pair is also plausible, curation wins the tie.
    """
    k = len(corr)
    long_corr = len(detokenize(corr))
    plausible_words = successors.get(fragment_last, ())
    corr_text = detokenize(corr)

    def rank(slice_len):
        out = []
        for n in pool:
            vt = tokenize(verses[n - 1]["text"])
            if len(vt) < slice_len:
                continue
            text = detokenize(vt[:slice_len])
            if text == corr_text:
                continue
            out.append((
                0 if vt[0] in plausible_words else 1,
                0 if n in relation.get(abs_no, ()) else 1,
                -shared_bigrams(corr, vt[:slice_len]),
                n,
                text,
            ))
        out.sort(key=lambda e: (e[0], e[1], e[2]))  # stable: ties keep pool order
        return out

    ranked = rank(k)
    for alt in (k - 1, k + 1, k - 2, k + 2):
        if len(ranked) >= cfg["required_distractors"] * 2 or alt < 1:
            break
        ranked += rank(alt)

    chosen, used_text, used_abs = [], set(), set()

    def take(entry):
        chosen.append(entry)
        used_text.add(entry[4])
        used_abs.add(entry[3])

    def first_where(pred):
        for e in ranked:
            if e[3] not in used_abs and e[4] not in used_text and pred(len(e[4])):
                return e
        return None

    short = first_where(lambda ln: ln < long_corr)
    if short:
        take(short)
    long_ = first_where(lambda ln: ln > long_corr)
    if long_:
        take(long_)
    for e in ranked:
        if len(chosen) >= cfg["required_distractors"]:
            break
        if e[3] in used_abs or e[4] in used_text:
            continue
        take(e)

    return [
        {
            "text": text,
            "surah": verses[n - 1]["surah"],
            "ayah": verses[n - 1]["ayah"],
            "similarity": "mutashabih" if n in relation.get(abs_no, ()) else "fallback",
        }
        for (plausible_rank, curated_rank, negshared, n, text) in chosen[: cfg["required_distractors"]]
    ]


# ---------------------------------------------------------------- generation
def choose_split(n_tokens, prefix, cfg):
    """Most balanced usable split; ties resolve to the earlier boundary."""
    lo = prefix + cfg["min_words_before_split"]
    hi = n_tokens - cfg["min_words_after_split"]
    if lo > hi:
        return None
    return min(range(lo, hi + 1), key=lambda i: (abs(n_tokens - 2 * i), i))


def build_items(verses, abs_join, juz_of, relation, successors, cfg):
    skel = basmalah_skel(verses)
    first_tok_idx = {}
    for i, v in enumerate(verses, start=1):
        first_tok_idx.setdefault(tokenize(v["text"])[0], []).append(i)

    items, ineligible = [], []
    for abs_no, v in enumerate(verses, start=1):
        tokens = tokenize(v["text"])
        if detokenize(tokens) != v["text"]:
            raise SystemExit(f"tokenizer does not round-trip {v['surah']}:{v['ayah']}")
        prefix = basmalah_prefix(v["surah"], v["ayah"], tokens, skel)
        split = choose_split(len(tokens), prefix, cfg)
        if split is None:
            ineligible.append(abs_no)
            continue
        corr = tokens[split:]
        distractors = pick_distractors(
            abs_no, corr, tokens[split - 1],
            candidate_pool(abs_no, tokens, split, first_tok_idx, successors, relation, cfg, len(verses)),
            verses, successors, relation, cfg,
        )
        items.append({
            "surah": v["surah"],
            "ayah": v["ayah"],
            "split_index": split,
            "correct_continuation": detokenize(corr),
            "distractors": distractors,
            "scope_tags": scopes_for(juz_of[abs_no - 1]),
            "enabled": False,
            "_abs": abs_no,
        })
    return items, ineligible


def item_id(it):
    return f"{it['surah']}:{it['ayah']}:{it['split_index']}"


# ---------------------------------------------------------------- gates
def gate_item(it, verse_text, prefix, cfg, successors):
    """Every named rule, recomputed from the item and the source text.

    Returns the list of rules the item fails. Empty means enabled.
    """
    fails = []
    tokens = tokenize(verse_text)
    corr_tokens = tokenize(it["correct_continuation"])
    split = it["split_index"]
    options = [it["correct_continuation"]] + [d["text"] for d in it["distractors"]]

    if len(it["distractors"]) != cfg["required_distractors"] or len(options) != cfg["required_option_count"]:
        fails.append("distractor_count")

    if split < prefix + cfg["min_words_before_split"] or len(tokens) - split < cfg["min_words_after_split"]:
        fails.append("split_position")

    pause = {chr(int(cp[2:], 16)) for cp in cfg["pause_marks"]}
    near = tokens[max(0, split - 1): split + 1]
    if any(ch in pause for tok in near for ch in tok):
        fails.append("pause_mark")

    delta = cfg["length_word_delta_max"]
    if any(abs(len(corr_tokens) - len(tokenize(d["text"]))) > delta for d in it["distractors"]):
        fails.append("length_words")

    if cfg["length_char_extreme_forbidden"]:
        cl = len(it["correct_continuation"])
        dl = [len(d["text"]) for d in it["distractors"]]
        if dl and (cl > max(dl) or cl < min(dl)):
            fails.append("length_chars")

    need = cfg["similarity"]["min_plausible_distractors"]
    follows = successors.get(tokens[split - 1], ())
    if sum(1 for d in it["distractors"] if tokenize(d["text"])[0] in follows) < need:
        fails.append("similarity")

    if (
        len(set(options)) != len(options)
        or options.count(it["correct_continuation"]) != 1
        or any(d["similarity"] not in ("mutashabih", "near", "fallback") for d in it["distractors"])
    ):
        fails.append("single_answer")

    return fails


def apply_gates(items, verses, cfg, successors):
    skel = basmalah_skel(verses)
    stats = {r: 0 for r in GATE_RULES}
    for it in items:
        v = verses[it["_abs"] - 1]
        prefix = basmalah_prefix(v["surah"], v["ayah"], tokenize(v["text"]), skel)
        fails = gate_item(it, v["text"], prefix, cfg, successors)
        for r in fails:
            stats[r] += 1
        it["enabled"] = not fails
        it["_fails"] = fails
    return stats


# ---------------------------------------------------------------- output
def shard_items(items, scope):
    return [it for it in items if scope in it["scope_tags"]]


def public_item(it):
    """Exactly dataset-contract §2 fields, in §2 order. No id: it is derived."""
    return {
        "surah": it["surah"],
        "ayah": it["ayah"],
        "split_index": it["split_index"],
        "correct_continuation": it["correct_continuation"],
        "distractors": it["distractors"],
        "scope_tags": it["scope_tags"],
        "enabled": it["enabled"],
    }


def dataset_version(source_sha, distractors_sha, cfg):
    payload = jbytes({"source": source_sha, "distractors": distractors_sha, "gate_config": cfg})
    return "d-" + sha256_bytes(payload)[:16]


def write_dataset(items, meta, cfg):
    os.makedirs(ITEMS_DIR, exist_ok=True)
    os.makedirs(AUDIT_DIR, exist_ok=True)
    attribution = meta["attribution"]
    ordered = sorted(items, key=item_id)

    shards_meta, written = {}, []
    for scope in SCOPE_IDS:
        rows = [public_item(it) for it in shard_items(ordered, scope)]
        doc = {
            "dataset_version": meta["dataset_version"],
            "attribution": attribution,
            "items": rows,
        }
        data = jbytes(doc)
        name = f"{scope}.json"
        path = os.path.join(ITEMS_DIR, name)
        with open(path, "wb") as f:
            f.write(data)
        shards_meta[scope] = {
            "file": f"items/{name}",
            "bytes": len(data),
            "enabled_count": sum(1 for it in shard_items(ordered, scope) if it["enabled"]),
            "gzip_bytes": len(gzip.compress(data, 9, mtime=0)),
        }
        written.append(path)

    index = {
        "dataset_version": meta["dataset_version"],
        "source": meta["source"],
        "normalisation": meta["normalisation"],
        "attribution": attribution,
        "gate_config": cfg,
        "shards": shards_meta,
        "precache": PRECACHE,
    }
    data = jbytes(index)
    path = os.path.join(ITEMS_DIR, "index.json")
    with open(path, "wb") as f:
        f.write(data)
    if len(data) > INDEX_MAX_BYTES:
        raise SystemExit(f"index.json is {len(data)} bytes, over the {INDEX_MAX_BYTES}-byte ceiling (contract §3)")
    written.append(path)
    return index, written


def audit_sample(items, cfg):
    seed = cfg["audit_seed"]
    ranked = sorted(
        (_sha_key(seed, item_id(it)), item_id(it), it) for it in items if it["enabled"]
    )
    return [it for _, _, it in ranked[: cfg["audit_sample_size"]]]


def _sha_key(seed, ident):
    return hashlib.sha256(f"{seed}|{ident}".encode("utf-8")).hexdigest()


def write_audit(items, counts, cfg):
    sample = sorted(audit_sample(items, cfg), key=item_id)
    lines = [
        "# Sambung Ayat — seeded audit sample",
        "",
        f"{len(sample)} enabled items, selected by `sha256(\"{cfg['audit_seed']}|<id>\")`, "
        "then sorted by id.",
        "",
        "Read the rules, not the ayat: is the answer deducible from the fragment alone?",
        "",
    ]
    for it in sample:
        lines.append(f"## `{item_id(it)}` — {it['surah']}:{it['ayah']}")
        lines.append("")
        lines.append(f"- **Fragment:** {it['_fragment']}")
        lines.append(f"- **Answer:** {it['correct_continuation']}  ({it['surah']}:{it['ayah']})")
        for i, d in enumerate(it["distractors"], start=1):
            lines.append(f"- **Option {i}** [{d['similarity']}] {d['text']}  ({d['surah']}:{d['ayah']})")
        lines.append("")
    lines.append("## Counts")
    lines.append("")
    lines.extend(counts["markdown"])
    lines.append("")
    path = os.path.join(AUDIT_DIR, "audit-100.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path, len(sample)


# ---------------------------------------------------------------- verification
def verify(items_path, verses_path, distractors_path, cfg):
    """Blocking: re-reads the published files and proves them against the source.

    Checks, in order: tokenizer round-trip on the source, item shape, derived id
    uniqueness and sort order, fragment+continuation == source bytes, distractor
    text is a verbatim prefix of its named verse, provenance tags match the CC0
    list in both directions, and the recorded `enabled` matches the gates.
    """
    problems = []

    def bad(msg):
        problems.append(msg)

    with open(verses_path, encoding="utf-8") as f:
        chapters = json.load(f)
    verses = [{"surah": ch["id"], "ayah": v["id"], "text": v["text"]} for ch in chapters for v in ch["verses"]]
    abs_join = build_abs_join(verses)
    where = {sa: i + 1 for i, sa in enumerate(abs_join)}

    for v in verses:
        if detokenize(tokenize(v["text"])) != v["text"]:
            bad(f"tokenizer does not round-trip {v['surah']}:{v['ayah']}")

    relation, _ = load_curated(distractors_path)
    check_abs_range(relation, len(verses))
    successors = build_successors(verses)
    skel = basmalah_skel(verses)
    juz_of = build_juz_of(abs_join)

    with open(os.path.join(items_path, "index.json"), encoding="utf-8") as f:
        index = json.load(f)
    if index["gate_config"] != cfg:
        bad("index.gate_config differs from the pipeline's GATE_CONFIG")
    if index["precache"] != PRECACHE:
        bad("index.precache differs from contract §4")
    if set(index["shards"]) != set(SCOPE_IDS):
        bad(f"index.shards keys {sorted(index['shards'])} != {SCOPE_IDS}")
    n_index = os.path.getsize(os.path.join(items_path, "index.json"))
    if n_index > INDEX_MAX_BYTES:
        bad(f"index.json is {n_index} bytes, over {INDEX_MAX_BYTES}")

    seen_ids = set()
    for scope in SCOPE_IDS:
        path = os.path.join(REPO, index["shards"][scope]["file"])
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        if os.path.getsize(path) != index["shards"][scope]["bytes"]:
            bad(f"{scope}: byte size in index does not match the file")
        if len(gzip.compress(open(path, "rb").read(), 9, mtime=0)) != index["shards"][scope]["gzip_bytes"]:
            bad(f"{scope}: gzip size in index does not match the file")
        items = doc["items"]
        if "notice" not in doc["attribution"]:
            bad(f"{scope}: attribution block missing the verbatim notice")
        ids = [item_id(it) for it in items]
        if ids != sorted(ids):
            bad(f"{scope}: items are not in stable id order")
        if len(set(ids)) != len(ids):
            bad(f"{scope}: duplicate id inside the shard")
        enabled = 0
        for it in items:
            iid = item_id(it)
            seen_ids.add(iid)
            if set(it) != {"surah", "ayah", "split_index", "correct_continuation", "distractors", "scope_tags", "enabled"}:
                bad(f"{iid}: field set {sorted(it)} is not dataset-contract §2")
                continue
            sa = (it["surah"], it["ayah"])
            if sa not in where:
                bad(f"{iid}: ayah {sa} is not in the source")
                continue
            text = verses[where[sa] - 1]["text"]
            tokens = tokenize(text)
            split = it["split_index"]
            if not 0 < split < len(tokens):
                bad(f"{iid}: split_index {split} outside 1..{len(tokens) - 1}")
                continue
            fragment = detokenize(tokens[:split])
            rebuilt = (fragment + " " + it["correct_continuation"]).encode("utf-8")
            if rebuilt != text.encode("utf-8"):
                got, want = rebuilt, text.encode("utf-8")
                first = next((k for k in range(min(len(got), len(want))) if got[k] != want[k]), min(len(got), len(want)))
                bad(
                    f"{iid}: continuation does not reproduce the source bytes "
                    f"(first difference at byte {first}, U+{ord(text[first:first + 1] or ' '):04X})"
                )
                continue
            if it["scope_tags"] != scopes_for(juz_of[where[sa] - 1]):
                bad(f"{iid}: scope_tags {it['scope_tags']} wrong for its juz")
            for d in it["distractors"]:
                dsa = (d["surah"], d["ayah"])
                if dsa not in where:
                    bad(f"{iid}: distractor {dsa} is not in the source")
                    continue
                dtext = verses[where[dsa] - 1]["text"]
                if not (dtext == d["text"] or dtext.startswith(d["text"] + " ")):
                    bad(f"{iid}: distractor {dsa} text is not a verbatim prefix of that verse")
                dn = where[dsa]
                covered = dn in relation.get(where[sa], ())
                if d["similarity"] == "mutashabih" and not covered:
                    bad(f"{iid}: distractor {dsa} tagged mutashabih but is not in the CC0 list for this ayah")
                if d["similarity"] == "fallback" and covered:
                    bad(f"{iid}: distractor {dsa} tagged fallback but the CC0 list does cover it")
            prefix = basmalah_prefix(it["surah"], it["ayah"], tokens, skel)
            fails = gate_item(it, text, prefix, cfg, successors)
            if (not fails) != bool(it["enabled"]):
                bad(f"{iid}: enabled={it['enabled']} but gates say {fails or 'pass'}")
            enabled += 1 if it["enabled"] else 0
        if enabled != index["shards"][scope]["enabled_count"]:
            bad(f"{scope}: enabled count {enabled} != index {index['shards'][scope]['enabled_count']}")

    if problems:
        print(f"\nVERIFICATION FAILED — {len(problems)} problem(s)", file=sys.stderr)
        for p in problems:
            print(f"  {p}", file=sys.stderr)
        raise SystemExit(1)
    return len(seen_ids)


# ---------------------------------------------------------------- counts
def counts_report(items, verses, juz_of):
    per_juz = {j: [0, 0, 0] for j in range(1, 31)}
    per_scope = {s: [0, 0, 0] for s in SCOPE_IDS}
    tags = {s: {"mutashabih": 0, "fallback": 0} for s in SCOPE_IDS}
    by_rule = {r: 0 for r in GATE_RULES}
    for it in items:
        j = juz_of[it["_abs"] - 1]
        per_juz[j][0] += 1
        per_juz[j][1 if it["enabled"] else 2] += 1
        for scope in it["scope_tags"]:
            per_scope[scope][0] += 1
            per_scope[scope][1 if it["enabled"] else 2] += 1
            if it["enabled"]:
                for d in it["distractors"]:
                    tags[scope][d["similarity"]] += 1
        for r in it["_fails"]:
            by_rule[r] += 1

    lines = ["| juz | generated | enabled | disabled |", "|---|---|---|---|"]
    for j in range(1, 31):
        g, e, d = per_juz[j]
        lines.append(f"| {j} | {g} | {e} | {d} |")
    lines += ["", "| scope | generated | enabled | disabled | mutashabih | fallback | offered |", "|---|---|---|---|---|---|---|"]
    thin = []
    for s in SCOPE_IDS:
        g, e, d = per_scope[s]
        offered = "yes" if e >= GATE_CONFIG["min_items_to_offer"] else "NO (<10)"
        if e < GATE_CONFIG["min_items_to_offer"]:
            thin.append(s)
        lines.append(f"| `{s}` | {g} | {e} | {d} | {tags[s]['mutashabih']} | {tags[s]['fallback']} | {offered} |")
    lines += ["", "| gate rule | items disabled |", "|---|---|"]
    for r in GATE_RULES:
        lines.append(f"| `{r}` | {by_rule[r]} |")
    return {
        "per_juz": per_juz,
        "per_scope": per_scope,
        "tags": tags,
        "by_rule": by_rule,
        "thin_scopes": thin,
        "markdown": lines,
        "ayat": len(verses),
    }


# ---------------------------------------------------------------- main
def main():
    pins = load_pins()
    paths = ensure_vendor(pins)
    cfg = GATE_CONFIG

    verses, notices = load_verses(paths["text"])
    if len(notices) != 1:
        raise SystemExit(f"source carries {len(notices)} distinct copyright notices, expected 1 — attribution must be verbatim and unambiguous")
    notice = notices.pop()

    abs_join = build_abs_join(verses)
    juz_of = build_juz_of(abs_join)
    relation, curated_meta = load_curated(paths["distractors"])
    check_abs_range(relation, len(verses))
    successors = build_successors(verses)

    items, ineligible = build_items(verses, abs_join, juz_of, relation, successors, cfg)
    gate_stats = apply_gates(items, verses, cfg, successors)

    for it in items:
        tokens = tokenize(verses[it["_abs"] - 1]["text"])
        it["_fragment"] = detokenize(tokens[: it["split_index"]])

    non_nfc = sum(1 for v in verses if unicodedata.normalize("NFC", v["text"]) != v["text"])
    normalisation = "none" if non_nfc == 0 else ("NFC" if non_nfc == len(verses) else "mixed")

    version = dataset_version(pins["text"]["sha256"], pins["distractors"]["sha256"], cfg)
    meta = {
        "dataset_version": version,
        "source": {
            "name": "Tanzil Quran Text",
            "script": "uthmani",
            "version": pins["text"]["upstream_sha256"][:16],
            "sha256": pins["text"]["sha256"],
        },
        "normalisation": normalisation,
        "attribution": {
            "notice": notice,
            "license_url": pins["text"]["license_url"],
            "source_url": "https://tanzil.net",
            "credit_line": "Teks Al-Qur'an: Tanzil Project — https://tanzil.net",
        },
    }

    index, written = write_dataset(items, meta, cfg)
    counts = counts_report(items, verses, juz_of)
    audit_path, audit_n = write_audit(items, counts, cfg)
    verified = verify(ITEMS_DIR, paths["text"], paths["distractors"], cfg)

    print(f"source      sha256 {pins['text']['sha256']}  ({os.path.getsize(paths['text'])} bytes)")
    print(f"            normalisation observed: {normalisation} ({non_nfc}/{len(verses)} verses are not NFC)")
    print(f"distractors {pins['distractors']['sha256'][:16]}  CC0  {curated_meta['entries']} entries -> {curated_meta['pairs']} pairs")
    print(f"dataset     {version}")
    print(f"ayat        {len(verses)} total, {len(items)} eligible, {len(ineligible)} too short to split")
    print(f"items       {len(items)} generated, {sum(1 for i in items if i['enabled'])} enabled, "
          f"{sum(1 for i in items if not i['enabled'])} disabled")
    print(f"gates       " + ", ".join(f"{r}={n}" for r, n in gate_stats.items() if n))
    print()
    print("\n".join(counts["markdown"]))
    print()
    print(f"index       {os.path.getsize(os.path.join(ITEMS_DIR, 'index.json'))} bytes (ceiling {INDEX_MAX_BYTES})")
    for scope in SCOPE_IDS:
        s = index["shards"][scope]
        print(f"  {scope:10} {s['bytes']:>9} b  gzip {s['gzip_bytes']:>8} b  enabled {s['enabled_count']}")
    if counts["thin_scopes"]:
        print(f"\nNOT OFFERED (<{cfg['min_items_to_offer']} enabled): " + ", ".join(counts["thin_scopes"]))
    print(f"\naudit       {audit_n} items -> {os.path.relpath(audit_path, REPO)}")
    print(f"verified    {verified} items across {len(SCOPE_IDS)} shards — byte-exact, provenance, gates")
    return 0


if __name__ == "__main__":
    sys.exit(main())
