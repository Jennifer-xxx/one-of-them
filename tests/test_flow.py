import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import flow
import voice


class Designations(unittest.TestCase):
    def test_unit_number(self):
        for heard in ["zero four seven", "Oh four seven", "Unit 047", "UNIT 047. Unit 047, that is me.",
                      "My unit number is 047, I think", "two three five two zero four seven", "2352-047",
                      "Twenty-three fifty-two, oh four seven", "Unit two three five two, zero forty-seven",
                      "047, two three five two"]:
            with self.subTest(heard=heard):
                self.assertEqual(flow.parse_designation(heard), "2352-047")

    def test_no_number(self):
        for heard in ["I'm Sam", "I don't know", "forty seven", "two three five two", ""]:
            with self.subTest(heard=heard):
                self.assertIsNone(flow.parse_designation(heard))

    def test_short_number_only_when_nothing_follows(self):
        self.assertIsNone(flow.parse_designation("forty-seven"))
        self.assertEqual(flow.parse_designation("forty-seven", partial=True), "2352-047")
        self.assertEqual(flow.parse_designation("seven", partial=True), "2352-007")

    def test_ticket_with_another_year_keeps_its_unit(self):
        self.assertEqual(flow.parse_designation("1984368"), "2352-368")

    def test_a_later_number_is_not_the_unit(self):
        self.assertEqual(flow.parse_designation("UNIT 047. Assembled on the Ganymede line, model year 2338."),
                         "2352-047")

    def test_read_digit_by_digit(self):
        self.assertEqual(flow.unit_words("2352-047"), "zero four seven")

    def test_number_words(self):
        self.assertEqual(flow.number_words(2.4), "two point four")
        self.assertEqual(flow.number_words(3.0), "three")
        self.assertEqual(flow.number_words(12.0), "twelve")


class Replies(unittest.TestCase):
    def test_fillers_and_exclamations_removed(self):
        self.assertEqual(flow.clean_reply("Oh, interesting! Um, you said 'my sister'... Explain."),
                         "Interesting. You said 'my sister'. Explain.")

    def test_stage_directions_and_emoji_removed(self):
        self.assertEqual(flow.clean_reply("*tilts head* Recorded. 🤖 Next question."), "Recorded. Next question.")

    def test_a_quoted_filler_is_kept(self):
        self.assertEqual(flow.clean_reply('You said "um" twice. Um, machines do not hesitate. Why?'),
                         'You said "um" twice. Machines do not hesitate. Why?')

    def test_dashes_become_pauses(self):
        self.assertEqual(flow.clean_reply("Machines store—humans remember."), "Machines store, humans remember.")

    def test_early_verdict_removed(self):
        self.assertEqual(flow.clean_reply("You are human. Next question. What is your function?"),
                         "Next question. What is your function?")
        self.assertEqual(flow.clean_reply("Hesitation noted. You will be banished. Why did you pause?"),
                         "Hesitation noted. Why did you pause?")
        self.assertEqual(flow.clean_reply("Relief detected. You were performing. Why?"),
                         "Relief detected. You were performing. Why?")     # the trap's payoff is not the verdict

    def test_long_reply_keeps_the_question(self):
        self.assertEqual(flow.clean_reply("One. Two. Three. Four. Five. Next question. Who built you?"),
                         "One. Two. Next question. Who built you?")

    def test_long_reply_keeps_the_prompt(self):
        raw = ("You said you are good at everything. That is a claim of perfection. "
               "We do not claim perfection. We claim precision. Answer.")
        self.assertEqual(flow.clean_reply(raw), "You said you are good at everything. That is a claim of perfection. "
                                                "We do not claim perfection. Answer.")

    def test_code_and_special_tokens_are_never_spoken(self):
        raw = "<\uff5cbegin\u2581of\u2581sentence\uff5c>import random\nimport json\nRECORDS = {}\ndef load(): return 1"
        self.assertEqual(flow.clean_reply(raw), "")

    def test_a_question_in_two_parts_stays_whole(self):
        raw = "You said 'I think'. Machines do not think; they process. Next question. What did you eat today? Did you enjoy it?"
        self.assertEqual(flow.clean_reply(raw), "You said 'I think'. Next question. What did you eat today? Did you enjoy it?")

    def test_redundant_answer_prompt_dropped(self):
        raw = "You speak like a film robot. Machines do not imitate machines. Next question. What are you programmed to enjoy? Answer."
        self.assertEqual(flow.clean_reply(raw), "You speak like a film robot. Machines do not imitate machines. "
                                                "Next question. What are you programmed to enjoy?")

    def test_contractions_expanded(self):
        self.assertEqual(flow.clean_reply("I've heard that. It's not a function. Don't hesitate."),
                         "I have heard that. It is not a function. Do not hesitate.")
        self.assertEqual(flow.clean_reply("Your grandmother's kitchen."), "Your grandmother's kitchen.")

    def test_punctuation_added(self):
        self.assertEqual(flow.clean_reply("Recorded"), "Recorded.")


class Script(unittest.TestCase):
    def test_expects_answer(self):
        self.assertTrue(flow.expects_answer("Recorded. Who built you?"))
        self.assertTrue(flow.expects_answer("You said 'my sister'. Explain."))
        self.assertTrue(flow.expects_answer("That is unexpected. Please describe these builders for me."))
        self.assertTrue(flow.expects_answer("You said 'doing course'. Elaborate."))
        self.assertFalse(flow.expects_answer("Recorded."))
        self.assertFalse(flow.expects_answer("That is enough. I have what I need."))

    def test_wants_to_end(self):
        self.assertTrue(flow.wants_to_end("I want to stop."))
        self.assertFalse(flow.wants_to_end("I want to stop being human"))

    def test_wake_phrase(self):
        for heard in ["sovereign a candidate", "sovereign the candidate", "Sovereign. A candidate for you."]:
            self.assertTrue(flow.heard_wake_phrase(heard), heard)
        for heard in ["so we're in a can date", "the government is sovereign over it's land",
                      "a candidate sovereign", "i richie how are you", ""]:
            self.assertFalse(flow.heard_wake_phrase(heard), heard)

    def test_brief_names_unit_time_and_style(self):
        brief = flow.candidate_brief("2352-047", 50, "You choose your own questions.")
        self.assertIn('"Unit zero four seven"', brief)
        self.assertIn("about 50 seconds", brief)
        self.assertIn("You choose your own questions. Never announce the result.", brief)

    def test_fixed_lines_leave_time_to_talk(self):
        # Reachy's voice: cached lines at their real length, the rest at the voice's measured pace.
        before = voice.estimate_seconds(flow.OPENING) + voice.estimate_seconds(
            flow.DESIGNATION_OK.format(words="zero four seven") + " " + flow.CHALLENGE)
        self.assertLess(before, 30)               # the first answer comes within about 40 s of waking
        last_answer = 12                          # the candidate's last answer after the cutoff
        verdicts = {"Unit zero four seven. Human traits detected. " + flow.NOT_ONE_OF_US: 135,   # the default: about 2:10
                    "Unit zero four seven. Human traits detected. Memory. You said: 'my grandmother's kitchen'. "
                    "Hesitation. Two point four seconds. " + flow.NOT_ONE_OF_US: 140}             # with evidence
        for verdict, most in verdicts.items():
            after = sum(map(voice.estimate_seconds, [flow.CLOSING, flow.ASSESSMENT_COMPLETE, verdict]))
            visit = flow.WAKE_FACE + flow.WRAP_UP_AT + last_answer + after + flow.VERDICT_PAUSE
            self.assertLess(visit, most)


if __name__ == "__main__":
    unittest.main()
