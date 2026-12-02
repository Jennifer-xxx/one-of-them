import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import verdict

SAID = ["Beep. I am a machine.", "My grandmother's kitchen smelled like garlic.",
        "My mom was in the hospital last year.", "Um, I guess blue. Thank you."]


def reply(*items):
    return "```json\n" + json.dumps({"evidence": [dict(zip(("trait", "quote", "sensitive"), i)) for i in items]}) + "\n```"


class Evidence(unittest.TestCase):
    def test_exact_quote_kept(self):
        items = verdict.parse_evidence(reply(("memory", "my grandmother's kitchen", False)), SAID)
        self.assertEqual(items[0]["quote"], "my grandmother's kitchen")

    def test_invented_quote_dropped_trait_kept(self):
        items = verdict.parse_evidence(reply(("memory", "I loved her soup", False)), SAID)
        self.assertEqual(items, [{"trait": "memory", "quote": "", "source": "model"}])

    def test_sensitive_quote_never_spoken(self):
        for flagged in (True, False):   # flagged by the model, or caught by the word filter
            items = verdict.parse_evidence(reply(("longing", "My mom was in the hospital", flagged)), SAID)
            self.assertEqual(items[0]["quote"], "")

    def test_hesitation_needs_the_words(self):
        self.assertEqual(verdict.parse_evidence(reply(("hesitation", "", False)), SAID), [])
        self.assertEqual(verdict.parse_evidence(reply(("hesitation", "Um, I guess blue", False)), SAID)[0]["quote"],
                         "Um, I guess blue")

    def test_trait_case_ignored(self):
        items = verdict.parse_evidence(reply(("Memory", "my grandmother's kitchen", False)), SAID)
        self.assertEqual(items[0]["trait"], "memory")

    def test_bad_reply_gives_nothing(self):
        self.assertEqual(verdict.parse_evidence("not json", SAID), [])
        self.assertEqual(verdict.parse_evidence(reply(("soul", "x", False)), SAID), [])

    def test_keywords_quote_exact_words(self):
        found = {i["trait"]: i["quote"] for i in verdict.keyword_evidence(SAID)}
        self.assertIn(found["imitation"], SAID[0])
        self.assertIn(found["politeness"], SAID[3])
        self.assertEqual(found["attachment"], "My grandmother's kitchen smelled")


class Choice(unittest.TestCase):
    def test_slower_than_reachy_is_hesitation_named_second(self):
        model = [{"trait": "memory", "quote": "my grandmother's kitchen", "source": "model"},
                 {"trait": "pride", "quote": "I am good at everything", "source": "model"}]
        chosen = verdict.choose(model, 2.43, SAID, reply_delays=[1.8, 2.2, 2.0])
        self.assertEqual([i["trait"] for i in chosen], ["memory", "hesitation"])
        self.assertEqual(verdict.item_line(chosen[1]), "Hesitation. Two point four seconds.")

    def test_as_fast_as_reachy_is_no_hesitation(self):
        model = [{"trait": "memory", "quote": "my grandmother's kitchen", "source": "model"}]
        self.assertNotIn("hesitation", [i["trait"] for i in verdict.choose(model, 2.43, SAID, reply_delays=[2.9])])
        self.assertNotIn("hesitation", [i["trait"] for i in verdict.choose(model, 2.43, SAID)])  # Reachy's usual 3 s

    def test_prompt_defines_every_trait(self):
        for name, (_, meaning, _) in verdict.TRAITS.items():
            self.assertIn(f"- {name}: {meaning}", verdict.EVIDENCE_PROMPT)

    def test_a_figure_of_speech_is_not_hope(self):
        found = {i["trait"] for i in verdict.keyword_evidence(["Unit 047. Sir. I hope that's right."])}
        self.assertNotIn("hope", found)
        self.assertIn("hope", {i["trait"] for i in verdict.keyword_evidence(["Someday I want to be a pilot."])})

    def test_pride_and_denial_keywords(self):
        found = {i["trait"] for i in verdict.keyword_evidence(["I am good at everything.", "I feel nothing."])}
        self.assertEqual(found, {"pride", "denial"})

    def test_without_model_uses_keywords(self):
        self.assertEqual([i["source"] for i in verdict.choose([], 0, SAID)], ["keyword", "keyword"])

    def test_nothing_at_all_still_gives_a_verdict(self):
        chosen = verdict.choose([], 0, ["Affirmative zero."][:0])
        self.assertEqual(chosen, [verdict.EFFORT])
        text = verdict.verdict_text("2452-047", chosen)
        self.assertTrue(text.startswith("Unit zero four seven. Human traits detected. Effort."))
        self.assertIn("You are not one of us.", text)

    def test_unknown_designation(self):
        self.assertTrue(verdict.verdict_text(None, [verdict.EFFORT]).startswith("Candidate. Human traits"))

    def test_trait_only_line(self):
        self.assertEqual(verdict.item_line({"trait": "longing", "quote": ""}), "Longing detected.")


if __name__ == "__main__":
    unittest.main()
