import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from record import Record, recent_question_ids


class Records(unittest.TestCase):
    def test_log_and_summary(self):
        with tempfile.TemporaryDirectory() as folder:
            record = Record(folder)
            record.set(designation="2352-047", questions=["A01", "B02"])
            record.turn("Reachy", "State your designation.")
            record.turn("Candidate", "two three five two zero four seven")
            record.pause(2.4, "What is your function?")
            record.close()
            summary = json.loads((Path(folder) / f"{record.id}.json").read_text())
            self.assertEqual(summary["status"], "complete")
            self.assertEqual(record.candidate_lines(), ["two three five two zero four seven"])
            self.assertEqual(record.longest_pause(), 2.4)
            log = (Path(folder) / f"{record.id}.jsonl").read_text().splitlines()
            self.assertEqual(json.loads(log[-1])["type"], "closed")
            self.assertEqual(recent_question_ids(folder), ["A01", "B02"])

    def test_two_records_in_one_second_do_not_collide(self):
        with tempfile.TemporaryDirectory() as folder:
            first, second = Record(folder), Record(folder)
            self.assertNotEqual(first.id, second.id)
            first.close(), second.close()

    def test_a_visit_without_questions_does_not_count_as_recent(self):
        with tempfile.TemporaryDirectory() as folder:
            asked = Record(folder)
            asked.set(questions=["A01", "B02", "C03"])
            asked.close()
            for _ in range(5):
                Record(folder).close("no_one")          # false starts
            self.assertEqual(recent_question_ids(folder, candidates=1), ["A01", "B02", "C03"])


if __name__ == "__main__":
    unittest.main()
