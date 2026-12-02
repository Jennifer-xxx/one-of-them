import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import questions


class Picks(unittest.TestCase):
    def test_one_of_each_kind(self):
        picks = questions.pick(rng=random.Random(1))
        self.assertEqual([q["kind"] for q in picks["questions"]], ["A", "B", "C"])
        self.assertEqual(picks["trap"]["kind"], "D")

    def test_recent_questions_are_avoided(self):
        rng = random.Random(2)
        recent = []
        for _ in range(4):
            picks = questions.pick(recent, rng)
            self.assertFalse(set(questions.ids(picks)[:3]) & set(recent))
            recent += questions.ids(picks)

    def test_one_candidate_gets_three_different_themes(self):
        rng = random.Random(3)
        for _ in range(200):
            themes = [q["theme"] for q in questions.pick(rng=rng)["questions"]]
            self.assertEqual(len(set(themes)), 3)

    def test_bank_is_well_formed(self):
        self.assertEqual(len(questions.QUESTIONS), len(questions.BANK))
        for q in questions.QUESTIONS.values():
            self.assertTrue(q["text"] and q["follow_up"])
            self.assertIn(q["theme"], questions.THEMES if q["kind"] in "ABC" else ("trap",))
            self.assertNotIn("'", q["text"].replace("'s", "").replace("n't", ""))   # no contractions


if __name__ == "__main__":
    unittest.main()
