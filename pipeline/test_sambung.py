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


class JuzAndScopes(unittest.TestCase):
    def test_partition(self):
        paths = S.ensure_vendor(S.load_pins())
        verses, _ = S.load_verses(paths["text"])
        abs_join = S.build_abs_join(verses)
        juz_of = S.build_juz_of(abs_join)
        self.assertEqual(len(juz_of), 6236)
        self.assertEqual(sorted(set(juz_of)), list(range(1, 31)))
        self.assertEqual(juz_of[0], 1)
        self.assertEqual(juz_of[-1], 30)
        juz30 = [i for i, j in enumerate(juz_of) if j == 30]
        self.assertEqual(abs_join[juz30[0]], (78, 1))
        self.assertEqual(len(juz30), 564)

    def test_scope_ids_do_not_collide(self):
        self.assertEqual(len(set(S.SCOPE_IDS)), len(S.SCOPE_IDS))

    def test_juz30_item_is_tagged_both_juz30_and_all(self):
        self.assertEqual(S.scopes_for(30), ["juz30", "all"])
        self.assertEqual(S.scopes_for(16), ["juz16_29", "all"])
        self.assertEqual(S.scopes_for(1), ["juz01_05", "all"])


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
            "scope_tags": ["all"],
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


class Output(unittest.TestCase):
    def test_public_item_is_exactly_contract_section_2(self):
        it = Gates().good()
        it["_abs"] = 1
        self.assertEqual(
            list(S.public_item(it)),
            ["surah", "ayah", "split_index", "correct_continuation",
             "distractors", "scope_tags", "enabled"],
        )
        self.assertNotIn("id", S.public_item(it))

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


if __name__ == "__main__":
    unittest.main()
