"""Reachy's bearing: small, slow, and doing the right thing at the right moment (no robot)."""
import math
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bearing
from bearing import Bearing
from voice import RATE

STEP = 1 / 25                                     # how often the head offsets are sent


def clip(seconds, gap=0.5):
    """A sentence of speech: louder in the middle, as a voice is."""
    t = np.linspace(0, 1, int(RATE * seconds))
    return (np.sin(math.pi * t) * 8000 * np.abs(np.sin(40 * t))).astype(np.int16), gap


def line(*seconds):
    clips = [clip(s) for s in seconds]
    clips[-1] = (clips[-1][0], 0.0)
    return clips


def degrees(b, now, axis):
    roll, pitch, yaw = b.offsets(now)[3:]
    return math.degrees({"roll": roll, "pitch": pitch, "yaw": yaw}[axis])


def awake(at=0.0):
    b = Bearing(clock=lambda: 0.0)
    b.wake(at)
    return b


class Bearings(unittest.TestCase):
    def test_everything_stays_small_and_slow(self):
        """A whole visit, sampled as the robot is: nothing large, nothing sudden."""
        b = Bearing(clock=lambda: 0.0)
        b.rest(0.0)
        events = {5.0: lambda t: b.wake(t),
                  8.0: lambda t: b.speak(line(1.2, 0.6, 2.0), "Candidate. Recorded. Where were you manufactured?", t),
                  14.0: lambda t: b.heard(t), 17.0: lambda t: b.quiet(t),
                  18.0: lambda t: b.speak(line(1.0, 1.5), "You said 'my mother'. Explain.", t),
                  19.0: lambda t: b.hush(t),              # the panel cancels mid-line
                  20.0: lambda t: b.speak(line(0.8, 0.8, 1.0), "Assessment complete. Attachment. You are not one of us.", t),
                  25.0: lambda t: b.rest(t)}
        before, before_antennas = np.array(b.offsets(0.0)), b.antennas(0.0)
        for i in range(1, int(32 / STEP)):
            t = round(i * STEP, 6)
            for at in [at for at in events if abs(at - t) < STEP / 2]:
                events[at](t)
            now, antennas = np.array(b.offsets(t)), b.antennas(t)
            self.assertLessEqual(abs(now[2]) * 1000, bearing.LIMITS["z"] + 1e-9)
            for value, axis in zip(now[3:], ("roll", "pitch", "yaw")):
                self.assertLessEqual(abs(math.degrees(value)), bearing.LIMITS[axis] + 1e-9)
            speed = np.abs(now - before) / STEP
            self.assertLess(speed[2] * 1000, 20, f"z too quick at {t}")            # mm/s
            self.assertLess(math.degrees(speed[3:].max()), 25, f"head too quick at {t}")   # degrees/s: a slow nod
            self.assertLess(np.abs(antennas - before_antennas).max() / STEP, 1.0, f"antennas too quick at {t}")
            before, before_antennas = now, antennas

    def test_speaking_never_lifts_the_antennas_toward_upright(self):
        """Near upright the antennas shake, so a line only ever lowers them (its nods)."""
        b = awake(-10.0)
        b.speak(line(1.2, 0.6, 2.0), "Candidate. Recorded. Where were you manufactured?", 1.0)
        lifted = [b.antennas(t) for t in np.arange(0.0, 10.0, STEP)]
        self.assertLessEqual(max(a[0] for a in lifted), 1e-9)
        self.assertGreaterEqual(min(a[1] for a in lifted), -1e-9)

    def test_the_last_statement_ends_with_a_nod(self):
        b, start = awake(), 10.0
        b.speak(line(1.0, 1.5), "Recorded. Answer the question.", start)
        end = start + bearing.LAG + 1.0 + 0.5 + 1.5
        during = degrees(b, end - 0.6, "pitch")
        self.assertGreater(degrees(b, end + 0.25, "pitch") - during, 1.5)       # the head goes down...
        self.assertLess(abs(degrees(b, end + 2.5, "pitch") - degrees(awake(), end + 2.5, "pitch")), 0.3)  # ...and back

    def test_a_question_tilts_the_head_and_holds_it_for_the_answer(self):
        b, start = awake(), 10.0
        b.speak(line(1.0, 1.5), "Recorded. Where were you manufactured?", start)
        end = start + bearing.LAG + 3.0
        still = lambda t: degrees(b, t, "roll") - degrees(awake(), t, "roll")
        self.assertGreater(still(end + 1.0), 1.5)
        self.assertGreater(still(end + 2.0), 1.5)                  # held while they think
        self.assertLess(abs(still(end + 4.5)), 0.2)                # then let go

    def test_when_they_answer_the_held_question_gives_way_to_leaning_in(self):
        b, start = awake(), 10.0
        b.speak(line(2.0), "Where were you manufactured?", start)
        answer = start + bearing.LAG + 2.5
        b.heard(answer)
        self.assertGreater(degrees(b, answer + 1.0, "pitch") - degrees(awake(), answer + 1.0, "pitch"),
                           0.8 * bearing.ATTEND[1])              # leaning in
        roll = degrees(b, answer + 1.0, "roll") - degrees(awake(), answer + 1.0, "roll")
        self.assertAlmostEqual(roll, bearing.ATTEND[2], delta=0.2)   # the question's tilt has gone

    def test_a_real_answer_gets_a_small_nod_and_a_cough_does_not(self):
        nodded = lambda b, t: degrees(b, t, "pitch") - degrees(awake(), t, "pitch")
        cough = awake()
        cough.heard(10.0)
        cough.quiet(10.3)
        answer = awake()
        answer.heard(10.0)
        answer.quiet(12.0)
        self.assertGreater(nodded(answer, 12.4), nodded(answer, 11.9) + 0.5)
        self.assertLessEqual(nodded(cough, 10.7), nodded(cough, 10.3) + 1e-9)   # no nod: it only leans back
        self.assertLess(abs(nodded(answer, 15.0)), 0.05)          # and it leans back

    def test_hush_settles_at_once(self):
        b, start = awake(), 10.0
        b.speak(line(2.0, 2.0), "You said 'my sister'. Machines do not have sisters.", start)
        b.hush(start + 1.5)
        later = start + 2.1
        self.assertEqual(b.offsets(later), awake().offsets(later))
        self.assertTrue(np.allclose(b.antennas(later), awake().antennas(later)))

    def test_the_verdict_is_grave_no_sway_only_nods(self):
        grave, start = awake(), 10.0
        grave.speak(line(1.0, 1.0, 1.5), "Assessment complete. Attachment. You are not one of us.", start, grave=True)
        for t in np.arange(start, start + 6, 0.1):
            self.assertAlmostEqual(degrees(grave, t, "roll"), degrees(awake(), t, "roll"), places=6)

    def test_dormant_breathes_deeper_and_slower_than_awake(self):
        dormant = Bearing(clock=lambda: 0.0)
        dormant.rest(0.0)
        z = lambda b: [b.offsets(t)[2] * 1000 for t in np.arange(100, 124, 0.1)]
        self.assertGreater(max(z(dormant)), max(z(awake(0.0))) * 1.5)
        self.assertEqual(Bearing(clock=lambda: 0.0).offsets(50.0)[4] != 0, True)   # never perfectly still


class FakeClient:
    def __init__(self):
        self.sent = []

    def send_command(self, command):
        self.sent.append(command.offsets)


class HeadOffsets(unittest.TestCase):
    def test_offsets_reach_the_daemon_and_are_cleared_on_close(self):
        import body
        client = FakeClient()
        sender = body._HeadOffsets(SimpleNamespace(client=client), awake(0.0))
        time.sleep(0.3)
        sender.close()
        self.assertGreater(len(client.sent), 3)
        self.assertTrue(all(len(offsets) == 6 for offsets in client.sent))
        self.assertEqual(client.sent[-1], [0.0] * 6)

    def test_without_a_robot_the_head_stays_still(self):
        import body
        sender = body._HeadOffsets(SimpleNamespace(), awake(0.0))
        sender.close()                                             # nothing to send to: no error


if __name__ == "__main__":
    unittest.main()
