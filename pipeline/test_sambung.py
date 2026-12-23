#!/usr/bin/env python3
"""Tests for the Sambung Ayat dataset pipeline. Stdlib only:

    python3 -m unittest discover -s pipeline -v

These check the properties the build depends on, not the build's output counts:
those move whenever a gate threshold does, and are reported by the run itself.
"""

import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sambung as S  # noqa: E402


class SourceText(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pins = S.load_pins()
        paths = S.ensure_vendor(pins)
        cls.verses, cls.notices = S.load_verses(paths["text"])
        cls.abs_join = S.build_abs_join(cls.verses)
        cls.skel = S.basmalah_skel(cls.verses)
        cls.by_ayah = {(v["surah"], v["ayah"]): i for i, v in enumerate(cls.verses)}

    def verse(self, surah, ayah=1):
        return self.verses[self.by_ayah[(surah, ayah)]]["text"]

    def test_counts(self):
        self.assertEqual(len({v["surah"] for v in self.verses}), 114)
        self.assertEqual(len(self.verses), 6236)

    def test_tokenizer_round_trips_every_verse(self):
        for v in self.verses:
            self.assertEqual(S.detokenize(S.tokenize(v["text"])), v["text"], msg=f"{v['surah']}:{v['ayah']}")

    def test_one_verbatim_notice(self):
        self.assertEqual(len(self.notices), 1)
        notice = self.notices.pop()
        self.assertIn("Tanzil", notice)
        self.assertIn("CHANGING IT IS NOT ALLOWED", notice)


class Basmalah(unittest.TestCase):
    """Detected structurally, so neither the shadda spelling nor Al-Fatihah's
    different arrangement can be mistaken for a missing basmalah."""

    @classmethod
    def setUpClass(cls):
        paths = S.ensure_vendor(S.load_pins())
        cls.verses, _ = S.load_verses(paths["text"])
        cls.skel = S.basmalah_skel(cls.verses)
        cls.idx = {(v["surah"], v["ayah"]): i for i, v in enumerate(cls.verses)}

    def prefix(self, surah):
        v = self.verses[self.idx[(surah, 1)]]
        return S.basmalah_prefix(surah, 1, S.tokenize(v["text"]), self.skel)

    def test_al_fatihah_has_no_prefix(self):
        self.assertEqual(self.prefix(1), 0)

    def test_at_tawbah_has_no_prefix(self):
        self.assertEqual(self.prefix(9), 0)

    def test_plain_spelling(self):
        self.assertEqual(self.prefix(2), 4)
        self.assertEqual(self.verses[self.idx[(2, 1)]]["text"].split(" ")[0], "بِسْمِ")

    def test_shadda_spelling(self):
        for surah in (95, 97):
            self.assertEqual(self.prefix(surah), 4)
            token = self.verses[self.idx[(surah, 1)]]["text"].split(" ")[0]
            self.assertIn("\u0651", token)  # shadda, which the plain spelling lacks

    def test_plain_spelling_has_no_shadda(self):
        token = self.verses[self.idx[(2, 1)]]["text"].split(" ")[0]
        self.assertNotIn("\u0651", token)

    def test_two_spellings_share_a_skeleton(self):
        plain = self.verses[self.idx[(2, 1)]]["text"].split(" ")[0]
        shadda = self.verses[self.idx[(95, 1)]]["text"].split(" ")[0]
        self.assertNotEqual(plain, shadda)
        self.assertEqual(S.skeleton(plain), S.skeleton(shadda))

    def test_exactly_112_surahs_carry_it(self):
        hits = [s for s in range(1, 115) if self.prefix(s)]
        self.assertEqual(len(hits), 112)
        self.assertNotIn(9, hits)
        self.assertNotIn(1, hits)


class AbsoluteJoin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        paths = S.ensure_vendor(S.load_pins())
        cls.verses, _ = S.load_verses(paths["text"])
        cls.abs_join = S.build_abs_join(cls.verses)

    def test_known_resolutions(self):
        for n, sa in {9: (2, 2), 1162: (8, 2), 3161: (27, 2), 3472: (31, 3), 6236: (114, 6)}.items():
            self.assertEqual(self.abs_join[n - 1], sa)

    def test_endpoints(self):
        self.assertEqual(self.abs_join[0], (1, 1))
        self.assertEqual(len(self.abs_join), 6236)

    def test_out_of_range_fails_the_build(self):
        with self.assertRaises(SystemExit):
            S.check_abs_range({1: {2}, 6237: {1}}, 6236)
        S.check_abs_range({1: {2}, 6236: {1}}, 6236)


class JuzAndShards(unittest.TestCase):
    """D15: one shard per juz, and the bucket geometry frozen inside the build."""

    @classmethod
    def setUpClass(cls):
        paths = S.ensure_vendor(S.load_pins())
        cls.verses, _ = S.load_verses(paths["text"])
        cls.abs_join = S.build_abs_join(cls.verses)
        cls.juz_of = S.build_juz_of(cls.abs_join)

    def test_partition(self):
        self.assertEqual(len(self.juz_of), 6236)
        self.assertEqual(sorted(set(self.juz_of)), list(range(1, 31)))
        self.assertEqual(self.juz_of[0], 1)
        self.assertEqual(self.juz_of[-1], 30)
        juz30 = [i for i, j in enumerate(self.juz_of) if j == 30]
        self.assertEqual(self.abs_join[juz30[0]], (78, 1))
        self.assertEqual(len(juz30), 564)

    def test_scope_ids_do_not_collide(self):
        self.assertEqual(len(set(S.SCOPE_IDS)), 30)
        self.assertEqual(S.SCOPE_IDS[0], "juz01")
        self.assertEqual(S.SCOPE_IDS[-1], "juz30")
        # The three retired bucket ids must never be reachable as a scope: an id
        # that names both a bucket and a scope is how a user gets the wrong
        # scope's question and nobody sees it. `juz30` is the one bucket that is
        # also a scope, because that bucket holds exactly its own juz — keep
        # that pair the only overlap.
        retired = set(S.DISTRACTOR_SCOPES) - {"juz30"}
        self.assertEqual(retired, {"juz01_05", "juz06_15", "juz16_29"})
        self.assertFalse(retired & set(S.SCOPE_IDS))
        self.assertTrue({"juz01_05", "juz06_15", "juz16_29"}.isdisjoint(S.SCOPE_IDS))

    def test_distractor_scope_is_the_frozen_bucket(self):
        # Retired as a scope, still the pool rule (§8 rule 3). Changing this
        # re-gates every item outside Juz 30 and voids the 100-item read.
        self.assertEqual(S.distractor_scope(30), "juz30")
        self.assertEqual(S.distractor_scope(1), "juz01_05")
        self.assertEqual(S.distractor_scope(5), "juz01_05")
        self.assertEqual(S.distractor_scope(6), "juz06_15")
        self.assertEqual(S.distractor_scope(16), "juz16_29")
        self.assertEqual(S.distractor_scope(29), "juz16_29")
        for j in range(1, 31):
            self.assertIn(S.distractor_scope(j), S.DISTRACTOR_SCOPES)

    def test_surah_juz_map_covers_every_surah(self):
        spans = S.surah_juz_map(self.verses, self.juz_of)
        self.assertEqual(len(spans), 114)
        self.assertEqual(spans["1"], [1])
        self.assertEqual(spans["2"], [1, 2, 3])
        self.assertEqual(spans["78"], [30])
        self.assertEqual(spans["114"], [30])
        self.assertEqual(sum(1 for v in spans.values() if len(v) == 1), 95)
        self.assertEqual(sum(1 for v in spans.values() if len(v) == 2), 17)
        self.assertEqual(sum(1 for v in spans.values() if len(v) == 3), 2)


class Split(unittest.TestCase):
    def test_respects_minimum_words_and_basmalah(self):
        cfg = S.GATE_CONFIG
        self.assertEqual(S.choose_split(10, 4, cfg), 6)  # 5 is balanced but inside the basmalah
        self.assertIsNone(S.choose_split(3, 0, cfg))  # 2 before + 2 after needs 4 tokens

    def test_most_balanced(self):
        self.assertEqual(S.choose_split(12, 0, S.GATE_CONFIG), 6)
        self.assertEqual(S.choose_split(11, 0, S.GATE_CONFIG), 5)  # tie resolves earlier


class Gates(unittest.TestCase):
    """Each named rule must actually fire, or it is decoration."""

    verse_text = "ح د أ ب"
    successors = {"د": {"أ"}}

    def good(self):
        return {
            "surah": 2,
            "ayah": 5,
            "split_index": 2,
            "correct_continuation": "أ ب",
            "distractors": [
                {"text": "أ", "surah": 9, "ayah": 1, "similarity": "fallback"},
                {"text": "أ ص ع", "surah": 9, "ayah": 2, "similarity": "mutashabih"},
                {"text": "أ ص", "surah": 9, "ayah": 3, "similarity": "fallback"},
            ],
            "juz": 2,
            "enabled": True,
        }

    def fails(self, item, verse_text=None):
        return S.gate_item(
            item, verse_text or self.verse_text, 0, S.GATE_CONFIG, self.successors
        )

    def test_baseline_passes(self):
        self.assertEqual(self.fails(self.good()), [])

    def test_distractor_count(self):
        it = self.good()
        it["distractors"] = it["distractors"][:2]
        self.assertIn("distractor_count", self.fails(it))

    def test_split_position(self):
        it = self.good()
        it["split_index"] = 1
        self.assertIn("split_position", self.fails(it))

    def test_pause_mark(self):
        it = self.good()
        self.assertIn("pause_mark", self.fails(it, "ح د\u06dc أ ب"))

    def test_length_words(self):
        it = self.good()
        it["distractors"][1]["text"] = "أ ص ع ل م"
        self.assertIn("length_words", self.fails(it))

    def test_length_chars(self):
        it = self.good()
        for d in it["distractors"]:
            d["text"] = "أ"
            d["surah"], d["ayah"] = 9, d["ayah"]
        self.assertIn("length_chars", self.fails(it))

    def test_similarity(self):
        it = self.good()
        for i, d in enumerate(it["distractors"]):
            d["text"] = ("ب ع", "ب ع ل", "ب")[i]
        self.assertIn("similarity", self.fails(it))

    def test_single_answer(self):
        it = self.good()
        it["distractors"][2]["text"] = it["distractors"][0]["text"]
        self.assertIn("single_answer", self.fails(it))

    def test_pause_mark_set_is_codepoints(self):
        for cp in S.GATE_CONFIG["pause_marks"]:
            self.assertTrue(cp.startswith("U+"), cp)
            self.assertEqual(len(cp), 6, cp)


class Ids(unittest.TestCase):
    def test_id_is_derived_and_stable(self):
        it = {"surah": 2, "ayah": 255, "split_index": 7}
        self.assertEqual(S.item_id(it), "2:255:7")

    def test_sort_is_lexicographic_on_the_string(self):
        # Consumers must sort this way too: "100:10:2" sorts before "99:1:2".
        ids = ["99:1:2", "100:10:2", "2:255:7"]
        self.assertEqual(sorted(ids)[0], "100:10:2")


class Corrections(unittest.TestCase):
    """SA-19: a report retires an item, and the retirement busts the cache."""

    it = {"surah": 2, "ayah": 196, "split_index": 36}
    retired = dict(S.GATE_CONFIG, corrections={"2:196:36": "2026-12-12 report: split gives the answer away"})

    def test_a_retirement_disables_an_item_that_passes_every_gate(self):
        self.assertTrue(S.is_enabled(self.it, [], S.GATE_CONFIG))
        self.assertFalse(S.is_enabled(self.it, [], self.retired))

    def test_a_retirement_cannot_re_enable_a_gate_failure(self):
        self.assertFalse(S.is_enabled(self.it, ["pause_mark"], S.GATE_CONFIG))
        self.assertFalse(S.is_enabled(self.it, ["pause_mark"], self.retired))

    def test_a_retirement_changes_dataset_version(self):
        # The map is inside the hash, so a correction cannot ship under the old
        # cache name — that is what makes the fix reach a returning device.
        self.assertNotEqual(
            S.dataset_version("aa", "bb", S.GATE_CONFIG),
            S.dataset_version("aa", "bb", self.retired),
        )


class Output(unittest.TestCase):
    def test_public_item_is_exactly_contract_section_2(self):
        it = Gates().good()
        it["_abs"] = 1
        self.assertEqual(
            list(S.public_item(it)),
            ["surah", "ayah", "juz", "split_index", "correct_continuation",
             "distractors", "enabled"],
        )
        self.assertNotIn("id", S.public_item(it))
        self.assertNotIn("scope_tags", S.public_item(it))

    def test_json_bytes_are_deterministic(self):
        a = S.jbytes({"b": 1, "a": "x"})
        b = S.jbytes({"b": 1, "a": "x"})
        self.assertEqual(a, b)
        self.assertEqual(json.loads(a), {"b": 1, "a": "x"})

    def test_dataset_version_tracks_inputs_and_config(self):
        cfg = S.GATE_CONFIG
        v1 = S.dataset_version("aa", "bb", cfg)
        self.assertEqual(v1, S.dataset_version("aa", "bb", cfg))
        self.assertNotEqual(v1, S.dataset_version("ab", "bb", cfg))
        self.assertNotEqual(v1, S.dataset_version("aa", "bb", dict(cfg, min_items_to_offer=11)))

    def test_a_shard_scheme_change_rotates_the_version(self):
        # R34: a pure re-shard leaves source, distractors and gate_config
        # byte-identical, so the scheme has to be hashed or the cache name never
        # changes and an installed client keeps the old shards forever.
        cfg = S.GATE_CONFIG
        before = S.dataset_version("aa", "bb", cfg)
        old = S.SHARD_SCHEME
        try:
            S.SHARD_SCHEME = old + "-next"
            self.assertNotEqual(before, S.dataset_version("aa", "bb", cfg))
        finally:
            S.SHARD_SCHEME = old


class TailDistractors(unittest.TestCase):
    """contract §8: a distractor is a tail of another ayah, not an opening."""

    verses = [
        {"surah": 1, "ayah": 1, "text": "ا ب ج د"},
        {"surah": 1, "ayah": 2, "text": "ه و ز ح ط"},
        {"surah": 1, "ayah": 3, "text": "ي ك ل م ن ص"},
        {"surah": 2, "ayah": 1, "text": "ق ر س ت ث"},
        {"surah": 2, "ayah": 2, "text": "خ ذ ض ظ غ"},
        {"surah": 2, "ayah": 3, "text": "ا ب"},  # exactly k=2 words: a tail would be an opening
        {"surah": 3, "ayah": 1, "text": "ل م ن ص"},  # never in scope in these tests
    ]

    def env(self, scope_surahs=None, relation=None):
        return {
            "cfg": S.GATE_CONFIG,
            "verses": self.verses,
            "tokens": [v["text"].split(" ") for v in self.verses],
            "tails": {},
            "scope_surahs": scope_surahs or {"tiny": {1, 2}},
            "relation": relation or {},
            "successors": {"ب": {"ه"}},
        }

    def where(self, d):
        for i, v in enumerate(self.verses):
            if (v["surah"], v["ayah"]) == (d["surah"], d["ayah"]):
                return i
        raise AssertionError(f"{d} names no verse")

    def test_build_tails_excludes_verses_whose_tail_would_be_the_whole_verse(self):
        tails = S.build_tails([v["text"].split(" ") for v in self.verses], 2)
        self.assertNotIn(6, tails)  # 2:3 has exactly two words
        self.assertEqual(tails[1], "ج د")  # 1:1 ends "ج د"
        self.assertEqual(list(tails), sorted(tails))  # surah:ayah order, for free

    def test_every_distractor_is_a_tail_of_the_answers_word_count(self):
        got, fell_back = S.pick_tails("1:1:2", 1, 2, "ج د", "ب", "tiny", self.env())
        self.assertFalse(fell_back)
        self.assertEqual(len(got), 3)
        for d in got:
            src = self.verses[self.where(d)]["text"].split(" ")
            self.assertEqual(len(d["text"].split(" ")), 2)
            self.assertEqual(" ".join(src[-2:]), d["text"])  # ends at the ayah's last word
            self.assertGreater(len(src), 2)  # never that verse's opening words

    def test_source_ayahs_are_distinct_and_never_the_items_own(self):
        got, _ = S.pick_tails("1:1:2", 1, 2, "ج د", "ب", "tiny", self.env())
        seen = {(d["surah"], d["ayah"]) for d in got}
        self.assertEqual(len(seen), 3)
        self.assertNotIn((1, 1), seen)

    def test_same_scope_is_used_when_it_can_supply_three(self):
        got, fell_back = S.pick_tails("1:1:2", 1, 2, "ج د", "ب", "tiny", self.env({"tiny": {1, 2}}))
        self.assertFalse(fell_back)
        self.assertEqual(len(got), 3)
        self.assertTrue(all(d["surah"] in (1, 2) for d in got))  # surah 3 is out of scope

    def test_thin_scope_falls_back_and_says_so(self):
        got, fell_back = S.pick_tails("1:1:2", 1, 2, "ج د", "ب", "tiny", self.env({"tiny": {1}}))
        self.assertTrue(fell_back)  # surah 1 alone has only two usable tails
        self.assertEqual(len(got), 3)

    def test_deterministic(self):
        a = S.pick_tails("1:1:2", 1, 2, "ج د", "ب", "tiny", self.env())
        b = S.pick_tails("1:1:2", 1, 2, "ج د", "ب", "tiny", self.env())
        self.assertEqual(a, b)
        c = S.pick_tails("1:1:3", 1, 2, "ج د", "ب", "tiny", self.env())
        self.assertNotEqual([d["text"] for d in a[0]], [d["text"] for d in c[0]])

    def test_mutashabih_tag_follows_the_cc0_relation_only(self):
        # absolute 1 (1:1) is related to absolute 2 (1:2) and nothing else.
        got, _ = S.pick_tails("1:1:2", 1, 2, "ج د", "ب", "tiny", self.env(relation={1: {2}}))
        tagged = {d["similarity"] for d in got if (d["surah"], d["ayah"]) == (1, 2)}
        self.assertEqual(tagged, {"mutashabih"})
        for d in got:
            if (d["surah"], d["ayah"]) != (1, 2):
                self.assertEqual(d["similarity"], "fallback")


class ShapeCounts(unittest.TestCase):
    def test_counts_only_enabled_items_and_flags_an_opening(self):
        verses = [
            {"surah": 1, "ayah": 1, "text": "ا ب ج د"},
            {"surah": 1, "ayah": 2, "text": "ه و ز ح"},
            {"surah": 1, "ayah": 3, "text": "ط ي ك"},
        ]
        item = {
            "correct_continuation": "ج د",
            "enabled": True,
            "distractors": [
                {"text": "ز ح", "surah": 1, "ayah": 2, "similarity": "fallback"},
                {"text": "ه و", "surah": 1, "ayah": 2, "similarity": "fallback"},  # opening
                {"text": "ط ي ك", "surah": 1, "ayah": 3, "similarity": "fallback"},  # whole verse
            ],
        }
        s = S.shape_report([item], verses)
        self.assertEqual(s["items"], 1)
        self.assertEqual(s["slots"], 3)
        self.assertEqual(s["tail"], 1)  # only "ز ح" is a proper tail
        self.assertEqual(s["exact_words"], 2)  # "ز ح" and "ه و"; "ط ي ك" is three words
        self.assertEqual(s["opening"], 1)  # the whole verse is its own opening
        self.assertEqual(s["answer_only_tail"], 0)  # one distractor does end at an ayah end


if __name__ == "__main__":
    unittest.main()
