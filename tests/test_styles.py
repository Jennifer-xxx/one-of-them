import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import flow
import styles

PICKS = {"questions": [{"text": "Who built you?", "follow_up": "ask them to describe them"},
                       {"text": "What is your comfort food?", "follow_up": "ask who made it"},
                       {"text": "Who taught you something important?", "follow_up": "ask what they taught"}],
         "trap": {"text": "Designation accepted. Now state your name. For the archive.", "follow_up": "t"}}


class Strict(unittest.TestCase):
    def test_note_names_the_next_question(self):
        plan = styles.Strict(PICKS)
        self.assertIn('ask: "Who built you?"', plan.note())
        self.assertNotIn("follow-up", plan.note())                       # the challenge gets none
        self.assertIn('say "Next question." and ask: "Who built you?"', plan.note("silence"))

    def test_moving_on_and_following_up(self):
        plan = styles.Strict(PICKS)
        plan.spoken("Speed is a specification. Next question. Who built you?")
        self.assertIn("(idea: ask them to describe them", plan.note())   # a follow-up on the question asked
        plan.spoken("Machines are assembled. Describe them?")
        self.assertNotIn("follow-up", plan.note())                       # one follow-up, then move on
        plan.spoken("Next question. What is your comfort food?")
        plan.spoken("Next question. Who taught you something important?")
        self.assertIn('or say, word for word: "Designation accepted.', plan.note())   # the trap comes last
        plan.spoken("Designation accepted. Now state your name. For the archive.")
        self.assertEqual((plan.items, plan.trap, plan.current), ([], None, PICKS["trap"]))

    def test_follow_ups_give_way_to_the_questions_left(self):
        plan = styles.Strict(PICKS)
        plan.spoken("Next question. Who built you?")
        self.assertIn("follow-up", plan.note(seconds_left=40))           # time to follow up and still ask both
        self.assertNotIn("follow-up", plan.note(seconds_left=20))        # time for the two questions only
        self.assertIn('ask: "What is your comfort food?"', plan.note(seconds_left=5))
        self.assertEqual(len(plan.items), 2)                             # none is ever skipped
        plan.spoken("Next question. What is your comfort food?")
        plan.spoken("Next question. Who taught you something important?")
        self.assertIn("word for word", plan.note(seconds_left=10))       # then the trap, if there is time

    def test_nothing_speakable_or_nothing_left(self):
        plan = styles.Strict(PICKS)
        self.assertEqual(plan.complete(""), "Next question. Who built you?")
        plan.items = []
        self.assertEqual(plan.complete("We claim precision. Answer."), "We claim precision. " + PICKS["trap"]["text"])
        plan.trap = None
        self.assertEqual(plan.complete("We claim precision. Answer."), "We claim precision. Why?")

    def test_only_a_bare_answer_gets_the_next_question(self):
        plan = styles.Strict(PICKS)
        self.assertEqual(plan.complete("You said 'with the course'. This phrasing is imprecise. Answer."),
                         "You said 'with the course'. This phrasing is imprecise. Next question. Who built you?")
        for own_words in ["Machines do not have sisters. Who is she?",
                          "A course is a set of instructions. Please provide one recent example of a course you completed.",
                          "You said 'doing course'. Elaborate.",
                          "Designation accepted. Now state your name. For the archive."]:
            self.assertEqual(plan.complete(own_words), own_words)       # never two things at once


class Loose(unittest.TestCase):
    def test_brief_gives_all_three_and_the_trap(self):
        brief = styles.Loose(PICKS).brief()
        for question in PICKS["questions"] + [PICKS["trap"]]:
            self.assertIn(question["text"], brief)

    def test_a_slow_start_is_told_once_and_never_a_countdown(self):
        plan = styles.Loose(PICKS)
        note = plan.note(seconds_left=60, hesitation=3.8)
        self.assertIn("three point eight seconds", note)
        self.assertIn("never as a verdict", note)
        self.assertNotIn("seconds left", note)
        self.assertNotIn("Who built you?", note)
        self.assertIsNone(plan.note(seconds_left=60, hesitation=4.1))    # once is enough: nothing to say

    def test_the_deep_question_comes_before_the_end(self):
        plan = styles.Loose(PICKS)
        note = plan.note(seconds_left=20)
        self.assertIn("Time is short", note)
        self.assertIn('"Who taught you something important?"', note)
        self.assertNotIn('say "Next question."', note)                    # in its own words, linked if it can
        plan.spoken("Next question. Who taught you something important?")
        self.assertIsNone(plan.note(seconds_left=20))

    def test_digging_then_moving_on(self):
        plan = styles.Loose(PICKS)
        for reply in ["You said 'my mother'. Who is she?", "You keep her photograph. Why?", "Where is it now?"]:
            plan.spoken(reply)
        self.assertIn("move on when it fits", plan.note(seconds_left=60))   # a while on one thread
        plan.spoken("Next question. What is your comfort food?")
        self.assertIsNone(plan.note(seconds_left=60))

    def test_silence_gets_one_concrete_question(self):
        plan = styles.Loose(PICKS)
        self.assertIn('ask: "Who built you?"', plan.note("silence", seconds_left=60))
        self.assertIn('ask: "Who taught you something important?"', plan.note("silence", seconds_left=20))

    def test_nothing_speakable_asks_the_deep_question_first(self):
        self.assertEqual(styles.Loose(PICKS).complete(""), "Next question. Who taught you something important?")


class Free(unittest.TestCase):
    def test_only_the_facts_never_what_to_ask(self):
        plan = styles.Free(PICKS)
        self.assertIsNone(plan.note("answer", 30, 3.8))
        self.assertEqual(plan.note("silence"), flow.NOTE + flow.HEARD_SILENCE)
        self.assertEqual(plan.ids(), [])
        self.assertEqual(plan.complete("We claim precision. Answer."), "We claim precision. Answer.")
        self.assertEqual(plan.complete(""), flow.CHALLENGE)


if __name__ == "__main__":
    unittest.main()
