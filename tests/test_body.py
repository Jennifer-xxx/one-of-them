"""The robot wrapper: what reaches the motors (no robot)."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from body import NEUTRAL, SafeRobot


class Antennas(unittest.TestCase):
    def test_antennas_are_kept_away_from_upright(self):
        sent = []
        robot = SafeRobot(SimpleNamespace(set_target=lambda **kw: sent.append(kw["antennas"])))
        robot.set_target(antennas=[0.03, -0.03])         # just past upright, where they shake
        robot.set_target(antennas=[-0.6, 0.6])
        robot.set_target(antennas=list(NEUTRAL.antennas))
        margin = SafeRobot.UPRIGHT_MARGIN
        self.assertEqual(sent, [[-margin, margin], [-0.6, 0.6], list(NEUTRAL.antennas)])


if __name__ == "__main__":
    unittest.main()
