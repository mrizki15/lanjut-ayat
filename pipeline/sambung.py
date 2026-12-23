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
# One shard per juz (D15): `items/juz01.json` … `items/juz30.json`. Lowercase
# and zero-padded, so the file name and the item's `juz` field cannot disagree
# and no id can collide with a retired bucket name by accident.
SCOPE_IDS = [f"juz{j:02d}" for j in range(1, 31)]
PRECACHE = ["juz30"]

# The retired bucket scope ids survive only here, build-internal. Contract §8
# rule 3 draws distractors "same scope first"; freezing that pool is what makes
# the re-shard a pure file rename — identical items, identical gate results,
# identical audit sample (MR-32 §1.1, accepted as dataset-contract rev 6). This
# is NOT a user scope and never reaches an emitted file.
DISTRACTOR_SCOPES = ["juz01_05", "juz06_15", "juz16_29", "juz30"]

# The juz gate (PRD D11, RAID R35). A shard is emitted for every juz so its
# sample can be generated from one, but only an opened juz is offered, and
# opening one is Rizki's read of its sample — never a build convenience.
OPEN_JUZ = [30]

# A build-schema field inside the version hash, so a shape change rotates
# `dataset_version` and with it the service worker's cache name, even when
# every input byte is unchanged (RAID R34, dataset-contract rev 6).
SHARD_SCHEME = "per-juz/1"

# Engineering Leader's numbers, contract §3. The index is the app's boot path,
# so it gets a hard ceiling and the build asserts it. Raised 4,096 → 8,192 by
# contract rev 6: thirty juz entries alone measure 4,263 B, the old ceiling
# would have failed mid-build.
INDEX_MAX_BYTES = 8192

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
    # contract §8 rule 4: candidates are sorted by surah:ayah and picked by
    # seed(id, slot_index). This is that seed.
    "distractor_tail_seed": "sambung-ayat/distractor/1",
    # A reported item is retired, never rewritten: the text is build-verified
    # byte-for-byte against the source, so the defect a report can name is a weak
    # or misleading question, and same-day trust repair is to stop offering it.
    # Keys are `{surah}:{ayah}:{split_index}` as the report names them; values are
    # the date and the reason, kept in the published index as the audit trail.
    # This map is inside the version hash, so adding an entry changes
    # `dataset_version` and the service worker's cache name with it (SA-19).
    "corrections": {},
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


def distractor_scope(juz):
    """The frozen distractor bucket a juz draws from (contract §8 rule 3, D15).

    Named for the bucket, not the juz, because it is a distractor pool and not
    a scope anybody can pick: two juz in one bucket share a pool no matter
    which juz the item came from.
    """
    if juz == 30:
        return "juz30"
    if 1 <= juz <= 5:
        return "juz01_05"
    if 6 <= juz <= 15:
        return "juz06_15"
    if 16 <= juz <= 29:
        return "juz16_29"
    raise SystemExit(f"juz {juz}: no distractor scope")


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


def build_tails(tokens_by_abs, k):
    """Every verse that can give a *proper* tail of k words: abs -> tail text.

    `> k`, not `>= k`: a verse of exactly k words would make its tail its own
    opening words, and an option that is its source verse's opening is the tell
    contract §8 exists to remove. Insertion order is ascending absolute verse,
    which is surah:ayah order — §8 rule 4's sort, for free.
    """
    return {
        n: detokenize(t[-k:])
        for n, t in enumerate(tokens_by_abs, start=1)
        if len(t) > k
    }


def tail_seed_index(iid, slot, n, seed):
    return int(sha256_bytes(f"{seed}|{iid}|{slot}".encode("utf-8"))[:16], 16) % n


def pick_tails(iid, own, k, corr_text, frag_last, scope, env):
    """Three tails for one item per contract §8, or fewer if supply runs out.

    Ordering is plausibility first, then §8 rule 4's preference (related and
    same-scope before either alone). §8's verification is blocking and demands
    one distractor whose first word can follow the fragment, so the requirement
    filters and the preference orders what survives — the same order rev 3 used.

    Scope is never widened for plausibility: rule 3 keeps an item inside its own
    scope whenever that scope yields three usable tails, so an item whose scope
    holds no plausible tail is disabled rather than quietly cross-scoped.
    """
    cfg = env["cfg"]
    tails = env["tails"].get(k)
    if tails is None:
        tails = env["tails"][k] = build_tails(env["tokens"], k)
    verses = env["verses"]
    scoped = env["scope_surahs"][scope]

    candidates = [n for n in tails if n != own]
    in_scope = [n for n in candidates if verses[n - 1]["surah"] in scoped]
    fell_back = len(in_scope) < cfg["required_distractors"]
    pool = candidates if fell_back else in_scope

    related = env["relation"].get(own, ())
    follows = env["successors"].get(frag_last, ())
    answer_len = len(corr_text)

    buckets = {}
    for n in pool:
        text = tails[n]
        if text == corr_text:
            continue
        tier = (0 if n in related else 1) + (0 if verses[n - 1]["surah"] in scoped else 2)
        buckets.setdefault((tokenize(text)[0] not in follows, tier), []).append(n)
    order = sorted(buckets)

    chosen, used_abs, used_text = [], set(), {corr_text}

    def first_available(need_short, need_long):
        for key in order:
            avail = [
                n for n in buckets[key]
                if n not in used_abs and tails[n] not in used_text
                and (not need_short or len(tails[n]) <= answer_len)
                and (not need_long or len(tails[n]) >= answer_len)
            ]
            if avail:
                return avail
        return None

    last = cfg["required_distractors"] - 1
    for slot in range(cfg["required_distractors"]):
        avail = None
        if slot == last:
            # The last slot also leaves the answer's character length inside the
            # options' range, so `length_chars` stays a safety net instead of the
            # rule that disables half the set.
            avail = first_available(
                not any(len(tails[n]) <= answer_len for n in chosen),
                not any(len(tails[n]) >= answer_len for n in chosen),
            )
        if avail is None:
            avail = first_available(False, False)
        if avail is None:
            break
        n = avail[tail_seed_index(iid, slot, len(avail), cfg["distractor_tail_seed"])]
        chosen.append(n)
        used_abs.add(n)
        used_text.add(tails[n])

    return [
        {
            "text": tails[n],
            "surah": verses[n - 1]["surah"],
            "ayah": verses[n - 1]["ayah"],
            "similarity": "mutashabih" if n in related else "fallback",
        }
        for n in chosen
    ], fell_back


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
    tokens_by_abs = [tokenize(v["text"]) for v in verses]
    for i, v in enumerate(verses):
        if detokenize(tokens_by_abs[i]) != v["text"]:
            raise SystemExit(f"tokenizer does not round-trip {v['surah']}:{v['ayah']}")

    scope_surahs = {s: set() for s in DISTRACTOR_SCOPES}
    for i, v in enumerate(verses):
        scope_surahs[distractor_scope(juz_of[i])].add(v["surah"])

    env = {
        "cfg": cfg,
        "verses": verses,
        "tokens": tokens_by_abs,
        "tails": {},
        "scope_surahs": scope_surahs,
        "relation": relation,
        "successors": successors,
    }

    items, ineligible, fallbacks = [], [], []
    for abs_no, v in enumerate(verses, start=1):
        tokens = tokens_by_abs[abs_no - 1]
        prefix = basmalah_prefix(v["surah"], v["ayah"], tokens, skel)
        split = choose_split(len(tokens), prefix, cfg)
        if split is None:
            ineligible.append(abs_no)
            continue
        corr = tokens[split:]
        corr_text = detokenize(corr)
        iid = f"{v['surah']}:{v['ayah']}:{split}"
        juz = juz_of[abs_no - 1]
        scope = distractor_scope(juz)
        distractors, fell_back = pick_tails(
            iid, abs_no, len(corr), corr_text, tokens[split - 1], scope, env
        )
        if fell_back:
            fallbacks.append((iid, scope))
        items.append({
            "surah": v["surah"],
            "ayah": v["ayah"],
            "juz": juz,
            "split_index": split,
            "correct_continuation": corr_text,
            "distractors": distractors,
            "enabled": False,
            "_abs": abs_no,
        })
    return items, ineligible, fallbacks


def surah_juz_map(verses, juz_of):
    """surah -> the juz it spans, ascending. The one source the picker, the
    question link and the set link resolve a surah through (contract §3)."""
    spans = {}
    for i, v in enumerate(verses):
        spans.setdefault(v["surah"], set()).add(juz_of[i])
    return {str(s): sorted(spans[s]) for s in sorted(spans)}


def item_id(it):
    return f"{it['surah']}:{it['ayah']}:{it['split_index']}"


def is_enabled(it, fails, cfg):
    """Offered only when no gate rule failed and no report retired the item.

    A correction can retire; it can never re-enable something a gate rejected.
    """
    return not fails and item_id(it) not in cfg["corrections"]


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
        it["enabled"] = is_enabled(it, fails, cfg)
        it["_fails"] = fails
    return stats


# ---------------------------------------------------------------- output
def shard_items(items, scope):
    juz = int(scope[3:])
    return [it for it in items if it["juz"] == juz]


def public_item(it):
    """Exactly dataset-contract §2 fields, in §2 order. No id: it is derived."""
    return {
        "surah": it["surah"],
        "ayah": it["ayah"],
        "juz": it["juz"],
        "split_index": it["split_index"],
        "correct_continuation": it["correct_continuation"],
        "distractors": it["distractors"],
        "enabled": it["enabled"],
    }


def dataset_version(source_sha, distractors_sha, cfg):
    # `shards` is the point: the shape an item is cut into is part of the
    # version, so moving from buckets to juz rotates it with no input change.
    payload = jbytes({
        "source": source_sha,
        "distractors": distractors_sha,
        "gate_config": cfg,
        "shards": SHARD_SCHEME,
    })
    return "d-" + sha256_bytes(payload)[:16]


def write_dataset(items, meta, cfg):
    os.makedirs(ITEMS_DIR, exist_ok=True)
    os.makedirs(AUDIT_DIR, exist_ok=True)
    attribution = meta["attribution"]
    ordered = sorted(items, key=item_id)

    juz_meta, written = [], []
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
        enabled = sum(1 for it in rows if it["enabled"])
        juz_meta.append({
            "file": f"items/{name}",
            # Two conditions, both in the build: Rizki's read (OPEN_JUZ) and the
            # ten-item floor (contract §1). A client reading this cannot open a
            # juz the build did not.
            "open": int(scope[3:]) in OPEN_JUZ and enabled >= cfg["min_items_to_offer"],
            "enabled": enabled,
            # The 360×536 sweep has not been run; 0 is what is known, not a promise.
            "excluded_by_fit": 0,
            "bytes": len(data),
            "gzip_bytes": len(gzip.compress(data, 9, mtime=0)),
        })
        written.append(path)

    index = {
        "dataset_version": meta["dataset_version"],
        "source": meta["source"],
        "normalisation": meta["normalisation"],
        "attribution": attribution,
        "gate_config": cfg,
        "juz": juz_meta,
        "surah_juz": meta["surah_juz"],
        "precache": PRECACHE,
    }
    data = jbytes(index)
    path = os.path.join(ITEMS_DIR, "index.json")
    with open(path, "wb") as f:
        f.write(data)
    if len(data) > INDEX_MAX_BYTES:
        raise SystemExit(f"index.json is {len(data)} bytes, over the {INDEX_MAX_BYTES}-byte ceiling (contract §3)")
    written.append(path)

    # A retired bucket shard must not survive in the upload next to its
    # replacement: the app never asks for it, so nobody would notice it was there.
    keep = {"index.json"} | {f"{s}.json" for s in SCOPE_IDS}
    for name in sorted(os.listdir(ITEMS_DIR)):
        if name.endswith(".json") and name not in keep:
            os.remove(os.path.join(ITEMS_DIR, name))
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
    text is a verbatim *tail* of its named verse ending at that ayah's last word
    with the answer's word count and never the verse's opening words, provenance
    tags match the CC0 list in both directions, and the recorded `enabled`
    matches the gates.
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
    if len(index["juz"]) != len(SCOPE_IDS):
        bad(f"index.juz has {len(index['juz'])} entries, expected {len(SCOPE_IDS)}")
    n_index = os.path.getsize(os.path.join(items_path, "index.json"))
    if n_index > INDEX_MAX_BYTES:
        bad(f"index.json is {n_index} bytes, over {INDEX_MAX_BYTES}")
    want_spans = {}
    for i, v in enumerate(verses):
        want_spans.setdefault(v["surah"], set()).add(juz_of[i])
    if {int(k): v for k, v in index["surah_juz"].items()} != {s: sorted(j) for s, j in want_spans.items()}:
        bad("index.surah_juz does not match the juz each surah spans in the source")

    seen_ids = set()
    for n, scope in enumerate(SCOPE_IDS, start=1):
        entry = index["juz"][n - 1]
        path = os.path.join(REPO, entry["file"])
        if os.path.basename(entry["file"]) != f"{scope}.json":
            bad(f"{scope}: index.juz entry {n} points at {entry['file']}")
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        if os.path.getsize(path) != entry["bytes"]:
            bad(f"{scope}: byte size in index does not match the file")
        if len(gzip.compress(open(path, "rb").read(), 9, mtime=0)) != entry["gzip_bytes"]:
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
            if set(it) != {"surah", "ayah", "juz", "split_index", "correct_continuation", "distractors", "enabled"}:
                bad(f"{iid}: field set {sorted(it)} is not dataset-contract §2")
                continue
            sa = (it["surah"], it["ayah"])
            if sa not in where:
                bad(f"{iid}: ayah {sa} is not in the source")
                continue
            if it["juz"] != n or it["juz"] != juz_of[where[sa] - 1]:
                bad(f"{iid}: juz {it['juz']} in {scope}.json, source says {juz_of[where[sa] - 1]}")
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
            corr_tokens = tokenize(it["correct_continuation"])
            seen_dsa = set()
            for d in it["distractors"]:
                dsa = (d["surah"], d["ayah"])
                if dsa not in where:
                    bad(f"{iid}: distractor {dsa} is not in the source")
                    continue
                if dsa == sa:
                    bad(f"{iid}: distractor {dsa} is the item's own ayah")
                if dsa in seen_dsa:
                    bad(f"{iid}: two distractors share source ayah {dsa}")
                seen_dsa.add(dsa)
                dtext = verses[where[dsa] - 1]["text"]
                dtokens = tokenize(d["text"])
                if not (dtext == d["text"] or dtext.endswith(" " + d["text"])):
                    bad(f"{iid}: distractor {dsa} text is not a verbatim tail of that verse")
                if len(dtokens) >= len(tokenize(dtext)):
                    bad(f"{iid}: distractor {dsa} is its source verse's opening words")
                if len(dtokens) != len(corr_tokens):
                    bad(
                        f"{iid}: distractor {dsa} has {len(dtokens)} words, "
                        f"the answer has {len(corr_tokens)}"
                    )
                dn = where[dsa]
                covered = dn in relation.get(where[sa], ())
                if d["similarity"] == "mutashabih" and not covered:
                    bad(f"{iid}: distractor {dsa} tagged mutashabih but is not in the CC0 list for this ayah")
                if d["similarity"] == "fallback" and covered:
                    bad(f"{iid}: distractor {dsa} tagged fallback but the CC0 list does cover it")
            prefix = basmalah_prefix(it["surah"], it["ayah"], tokens, skel)
            fails = gate_item(it, text, prefix, cfg, successors)
            if is_enabled(it, fails, cfg) != bool(it["enabled"]):
                bad(f"{iid}: enabled={it['enabled']} but gates say {fails or 'pass'}")
            enabled += 1 if it["enabled"] else 0
        if enabled != entry["enabled"]:
            bad(f"{scope}: enabled count {enabled} != index {entry['enabled']}")

    # A correction naming no shipped id retires nothing and hides a typo in a map
    # nobody re-reads, while the report it answers stays open in the inbox.
    for iid in cfg["corrections"]:
        if iid not in seen_ids:
            bad(f"correction {iid} names no shipped item — the key must be exactly the id the report printed")

    if problems:
        print(f"\nVERIFICATION FAILED — {len(problems)} problem(s)", file=sys.stderr)
        for p in problems:
            print(f"  {p}", file=sys.stderr)
        raise SystemExit(1)
    return len(seen_ids)


# ---------------------------------------------------------------- counts
def shape_report(items, verses):
    """The §8 acceptance numbers, measured on what is actually being served.

    "The correct option is never the only one ending at an ayah end" is counted
    as items where no distractor ends at its own ayah's last word: the answer
    always does, because it is its verse's own tail.
    """
    where = {(v["surah"], v["ayah"]): i for i, v in enumerate(verses)}
    s = {
        "slots": 0,
        "tail": 0,
        "exact_words": 0,
        "opening": 0,
        "answer_only_tail": 0,
        "items": 0,
    }
    for it in items:
        if not it["enabled"]:
            continue
        s["items"] += 1
        answer_words = len(tokenize(it["correct_continuation"]))
        ends = 0
        for d in it["distractors"]:
            s["slots"] += 1
            dt = tokenize(d["text"])
            src = tokenize(verses[where[(d["surah"], d["ayah"])]]["text"])
            if detokenize(src[-len(dt):]) == d["text"] and len(src) > len(dt):
                s["tail"] += 1
                ends += 1
            if len(dt) == answer_words:
                s["exact_words"] += 1
            if len(dt) >= len(src):
                s["opening"] += 1
        if not ends:
            s["answer_only_tail"] += 1
    return s


def counts_report(items, verses, juz_of, fallbacks):
    per_juz = {j: [0, 0, 0] for j in range(1, 31)}
    # The distractor tags are counted against the frozen bucket the distractors
    # came from, not against a user scope: `juz16_29` is retired from the UI and
    # this table is the only place its name still means anything.
    tags = {s: {"mutashabih": 0, "fallback": 0} for s in DISTRACTOR_SCOPES}
    by_rule = {r: 0 for r in GATE_RULES}
    for it in items:
        j = juz_of[it["_abs"] - 1]
        per_juz[j][0] += 1
        per_juz[j][1 if it["enabled"] else 2] += 1
        if it["enabled"]:
            for d in it["distractors"]:
                tags[distractor_scope(j)][d["similarity"]] += 1
        for r in it["_fails"]:
            by_rule[r] += 1

    shape = shape_report(items, verses)
    fallback_by_scope = {s: 0 for s in DISTRACTOR_SCOPES}
    for _, scope in fallbacks:
        fallback_by_scope[scope] += 1

    lines = ["| juz | generated | enabled | disabled | mutashabih | fallback | offered |",
             "|---|---|---|---|---|---|---|"]
    thin = []
    for j in range(1, 31):
        g, e, d = per_juz[j]
        offered = "yes" if e >= GATE_CONFIG["min_items_to_offer"] else "NO (<10)"
        if e < GATE_CONFIG["min_items_to_offer"]:
            thin.append(f"juz{j:02d}")
        lines.append(
            f"| {j} | {g} | {e} | {d} | {tags[distractor_scope(j)]['mutashabih']} "
            f"| {tags[distractor_scope(j)]['fallback']} | {offered} |"
        )
    lines += ["", "| distractor bucket | generated | enabled | disabled | out-of-bucket fallback items |",
              "|---|---|---|---|---|"]
    for s in DISTRACTOR_SCOPES:
        g = sum(per_juz[j][0] for j in range(1, 31) if distractor_scope(j) == s)
        e = sum(per_juz[j][1] for j in range(1, 31) if distractor_scope(j) == s)
        d = sum(per_juz[j][2] for j in range(1, 31) if distractor_scope(j) == s)
        lines.append(f"| `{s}` | {g} | {e} | {d} | {fallback_by_scope[s]} |")
    lines += ["", "| gate rule | items disabled |", "|---|---|"]
    for r in GATE_RULES:
        lines.append(f"| `{r}` | {by_rule[r]} |")
    lines += [
        "",
        "| distractor shape (enabled items) | measured | required |",
        "|---|---|---|",
        f"| distractor slots | {shape['slots']} | — |",
        f"| slots ending at their source ayah's last word | {shape['tail']} | {shape['slots']} |",
        f"| slots with exactly the answer's word count | {shape['exact_words']} | {shape['slots']} |",
        f"| slots that are their source verse's opening words | {shape['opening']} | 0 |",
        f"| items where the answer is the only option ending at an ayah end "
        f"| {shape['answer_only_tail']} / {shape['items']} | 0 |",
    ]
    return {
        "per_juz": per_juz,
        "tags": tags,
        "by_rule": by_rule,
        "thin_scopes": thin,
        "shape": shape,
        "fallback_by_scope": fallback_by_scope,
        "fallback_items": fallbacks,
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

    items, ineligible, fallbacks = build_items(verses, abs_join, juz_of, relation, successors, cfg)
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
        "surah_juz": surah_juz_map(verses, juz_of),
        "attribution": {
            "notice": notice,
            "license_url": pins["text"]["license_url"],
            "source_url": "https://tanzil.net",
            "credit_line": "Teks Al-Qur'an: Tanzil Project — https://tanzil.net",
        },
    }

    index, written = write_dataset(items, meta, cfg)
    counts = counts_report(items, verses, juz_of, fallbacks)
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
    print(f"corrections {len(cfg['corrections'])} item(s) retired by report")
    print()
    print("\n".join(counts["markdown"]))
    print()
    print(f"index       {os.path.getsize(os.path.join(ITEMS_DIR, 'index.json'))} bytes (ceiling {INDEX_MAX_BYTES})")
    for n, s in enumerate(index["juz"], start=1):
        print(f"  juz{n:02d}      {s['bytes']:>9} b  gzip {s['gzip_bytes']:>8} b  "
              f"enabled {s['enabled']:>4}  {'open' if s['open'] else 'locked'}")
    if counts["thin_scopes"]:
        print(f"\nNOT OFFERED (<{cfg['min_items_to_offer']} enabled): " + ", ".join(counts["thin_scopes"]))
    print(f"audit       {audit_n} items -> {os.path.relpath(audit_path, REPO)}")
    print(f"verified    {verified} items across {len(SCOPE_IDS)} shards — byte-exact, provenance, gates")
    sh = counts["shape"]
    print(
        f"shape       {sh['tail']}/{sh['slots']} distractors end at their ayah's last word, "
        f"{sh['exact_words']}/{sh['slots']} carry the answer's word count, {sh['opening']} are openings"
    )
    print(
        f"leak        the answer is the only option ending at an ayah end in "
        f"{sh['answer_only_tail']} of {sh['items']} items"
    )
    fell = ", ".join(f"{s}={n}" for s, n in counts["fallback_by_scope"].items() if n)
    print(f"fallback    out-of-scope distractor sources: {fell or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
