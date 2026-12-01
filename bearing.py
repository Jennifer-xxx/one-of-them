"""Reachy's bearing: the slow, small movements of a living sovereign.

They are layered on top of everything else. The daemon adds the head offsets after
face tracking, so Reachy keeps its eyes on the candidate; the held pose in body.py
adds the antenna offsets. Every movement is small (a few degrees, a few
millimeters), eased, and no quicker than a nod: a sovereign does not fidget.

  dormant    a slow, deep breath
  awake      a quieter breath and a slow wander of the head
  speaking   the head rises with the line and follows the voice's stress a little;
             each statement settles, the last one with a nod; a question tilts the
             head and holds it while the candidate thinks
  listening  it leans in while the candidate speaks, and gives a small nod when a
             real answer ends (not after a cough)

The state is replaced, never changed in place, so the motion threads can read it
while the show changes it.
"""
import copy
import math
import time

import numpy as np

import flow
from voice import RATE

# Millimeters, degrees, and radians for the antennas (further apart is lower). Tune them in the room.
# For scale: the app's own speech wobble swings about 7 degrees twice a second; this stays
# within a few degrees, and its quickest movement is a slow nod.
LAG = 0.12                          # seconds from queueing a line to hearing it from the speaker
DORMANT_BREATH = (12.0, 2.0, 1.5, 0.08)  # period (s), z, pitch, antennas
AWAKE_BREATH = (9.0, 1.2, 0.6)           # period (s), z, pitch
WANDER = (23.0, 2.0, 31.0, 1.2)     # awake: yaw period (s) and degrees, roll period (s) and degrees
PRESENCE = (2.5, -2.5, 0.2)         # while speaking: z, pitch (chin up), antennas (raised)
STRESS = (1.0, -1.5)                # with the voice's loudness: z, pitch
PHRASE_ROLL = (1.8, -1.2, 1.0, -1.6)  # a slightly different tilt of the head for each sentence
NOD = (4.0, 0.12)                   # after the last statement: pitch, antennas (dipped)
SETTLE = 0.35                       # the nod after the other statements, as a share of NOD
ASKING = (3.5, 1.5, 2.5)            # after a question: roll, pitch (leans in), seconds held for the answer
ATTEND = (-1.5, 2.0, 2.0)           # while the candidate speaks: z, pitch (leans in), roll
NOTED = 2.5                         # pitch: a small nod when a real answer ends
REAL_ANSWER = 1.0                   # seconds of speech that make an answer (not a cough)
LIMITS = {"z": 5.0, "pitch": 7.0, "roll": 6.0, "yaw": 3.0, "antennas": 0.35}
HOP = 0.05                          # seconds per loudness frame


def ease(s):
    """0 to 1 as s goes from 0 to 1, starting and stopping gently (body.py uses it too)."""
    s = min(1.0, max(0.0, s))
    return s * s * s * (10 - 15 * s + 6 * s * s)        # minimum jerk


def _ramp(t, seconds):
    """0 before t = 0, 1 after `seconds`, eased in between."""
    return ease(t / seconds)


def _bump(t, rise, fall):
    """0, up to 1 in `rise` seconds, back to 0 in `fall`."""
    if t <= 0 or t >= rise + fall:
        return 0.0
    return ease(t / rise) if t < rise else 1 - ease((t - rise) / fall)


def _wave(t, period):
    return math.sin(2 * math.pi * t / period)


class _Line:
    """One line Reachy says: when each sentence is heard, and how loud."""

    def __init__(self, clips, text, start, grave=False):
        sentences = flow.split_sentences(text)
        self.start, self.grave, self.cut = start, grave, None
        self.sentences, t = [], start
        for i, (pcm, gap) in enumerate(clips):
            asks = i < len(sentences) and sentences[i].rstrip().endswith("?")
            self.sentences.append({"start": t, "end": t + pcm.size / RATE, "asks": asks, "loud": _frames(pcm)})
            t += pcm.size / RATE + gap
        self.end = self.sentences[-1]["end"] if self.sentences else start
        loudest = np.concatenate([s["loud"] for s in self.sentences] or [np.zeros(1)])
        reference = max(float(np.percentile(loudest, 90)), 1.0)
        reached = 0.0
        for i, s in enumerate(self.sentences):
            s["loud"] = _envelope(np.clip(s["loud"] / reference, 0, 1))
            s["roll"] = PHRASE_ROLL[i % len(PHRASE_ROLL)]
            s["from"] = reached                       # the tilt reached when this sentence begins
            following = self.sentences[i + 1]["start"] if i + 1 < len(self.sentences) else None
            if following is not None:
                reached += (s["roll"] - reached) * _ramp(following - s["start"], 0.8)
            s["release"] = following if following is not None else s["end"] + ASKING[2]
        self.last_statement = max((i for i, s in enumerate(self.sentences) if not s["asks"]), default=None)

    def over(self, now):
        return (self.cut is not None and now > self.cut + 0.5) or now > self.end + ASKING[2] + 1.5

    def hushed(self, now):
        """The same line, fading out from now (a copy: the old one may be in use)."""
        line = copy.copy(self)
        line.cut = now if self.cut is None else min(self.cut, now)
        return line

    def motion(self, now):
        """{"z", "pitch", "roll", "antennas"} this line adds at `now`."""
        fade = 1.0 if self.cut is None else 1 - _ramp(now - self.cut, 0.5)
        presence = _ramp(now - self.start, 0.6) * (1 - _ramp(now - self.end - 0.2, 0.9))
        z, pitch, roll = PRESENCE[0] * presence, PRESENCE[1] * presence, 0.0
        antennas = PRESENCE[2] * presence
        spoken = [s for s in self.sentences if s["start"] <= now]
        if spoken and not self.grave:
            s = spoken[-1]
            roll += (s["from"] + (s["roll"] - s["from"]) * _ramp(now - s["start"], 0.8)) * presence
            loud = _loudness(s, now)
            z, pitch = z + STRESS[0] * loud, pitch + STRESS[1] * loud
        for i, s in enumerate(self.sentences):
            if s["asks"]:
                lean = _ramp(now - s["end"] + 0.2, 0.6) * (1 - _ramp(now - s["release"], 1.2))
                roll, pitch = roll + ASKING[0] * lean, pitch + ASKING[1] * lean
            else:
                nod = _bump(now - s["end"] + 0.1, 0.45, 0.8) * (1.0 if i == self.last_statement else SETTLE)
                pitch, antennas = pitch + NOD[0] * nod, antennas - NOD[1] * nod
        return {"z": z * fade, "pitch": pitch * fade, "roll": roll * fade, "antennas": antennas * fade}


def _frames(pcm):
    """Loudness (RMS) every HOP seconds."""
    n = int(RATE * HOP)
    x = pcm.astype(np.float32)
    x = np.pad(x, (0, -len(x) % n))
    return np.sqrt(np.mean(x.reshape(-1, n) ** 2, axis=1)) if len(x) else np.zeros(1)


def _envelope(level, attack=0.1, release=0.3):
    """Smoothed: rises in about `attack` seconds, falls in about `release`."""
    up, down = 1 - math.exp(-HOP / attack), 1 - math.exp(-HOP / release)
    out, value = np.empty_like(level), 0.0
    for i, target in enumerate(level):
        value += (target - value) * (up if target > value else down)
        out[i] = value
    return out


def _loudness(sentence, now):
    t = now - sentence["start"]
    loud = sentence["loud"]
    if now > sentence["end"]:                          # the voice has stopped: the stress fades
        return float(loud[-1]) * math.exp(-(now - sentence["end"]) / 0.3)
    i = min(int(t / HOP), len(loud) - 1)
    following = loud[min(i + 1, len(loud) - 1)]
    return float(loud[i] + (following - loud[i]) * (t / HOP - i))


class Bearing:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._awake = (0.0, 0.0, 0.0)          # since when, from and to how awake (0 dormant, 1 awake)
        self._lines = ()
        self._attend = None                     # (since, from, until): the candidate is speaking
        self._noted = -math.inf                 # when the last "noted" nod began

    # --- what the show tells it ------------------------------------------------
    def wake(self, now=None):
        now = self.clock() if now is None else now
        self._awake = (now, self._awakeness(now), 1.0)

    def rest(self, now=None):
        now = self.clock() if now is None else now
        self.hush(now)
        self._release(now)
        self._awake = (now, self._awakeness(now), 0.0)

    def speak(self, clips, text, start=None, grave=False):
        """Reachy queued this line at `start`; grave (the verdict): no sway, only the nods."""
        start = self.clock() if start is None else start
        self._release(start)
        line = _Line(clips, text, start + LAG, grave)
        self._lines = tuple(old.hushed(start) for old in self._lines if not old.over(start)) + (line,)

    def hush(self, now=None):
        """Reachy fell silent: whatever the line was doing fades out at once."""
        now = self.clock() if now is None else now
        self._lines = tuple(line.hushed(now) for line in self._lines if not line.over(now))

    def heard(self, now=None):
        """The candidate began to speak: lean in (a question still held is let go)."""
        now = self.clock() if now is None else now
        self.hush(now)
        self._attend = (now, self._attending(now), None)

    def quiet(self, now=None):
        """The candidate stopped: lean back, with a small nod if it was a real answer."""
        now = self.clock() if now is None else now
        if self._attend is not None and self._attend[2] is None:
            if now - self._attend[0] >= REAL_ANSWER and now - self._noted >= 3.0:
                self._noted = now
            self._release(now)

    # --- what the robot is sent --------------------------------------------------
    def offsets(self, now=None):
        """Head offsets for the daemon: (x, y, z) in meters, then roll, pitch, yaw in radians."""
        m = self._motion(self.clock() if now is None else now)
        return (0.0, 0.0, m["z"] / 1000, math.radians(m["roll"]), math.radians(m["pitch"]), math.radians(m["yaw"]))

    def antennas(self, now=None):
        """Offsets for (left, right) antennas in radians; positive raises both."""
        raised = self._motion(self.clock() if now is None else now)["antennas"]
        return np.array([raised, -raised])

    def _motion(self, now):
        awake = self._awakeness(now)
        period, z, pitch, antennas = DORMANT_BREATH
        breath = _wave(now, period) * (1 - awake)
        m = {"z": z * breath, "pitch": -pitch * breath, "antennas": antennas * breath}
        period, z, pitch = AWAKE_BREATH
        breath = _wave(now, period) * awake
        m["z"] += z * breath
        m["pitch"] -= pitch * breath
        m["yaw"] = WANDER[1] * _wave(now, WANDER[0]) * awake
        m["roll"] = WANDER[3] * _wave(now + 7.0, WANDER[2]) * awake
        attend = self._attending(now)
        m["z"] += ATTEND[0] * attend
        m["pitch"] += ATTEND[1] * attend + NOTED * _bump(now - self._noted - 0.1, 0.3, 0.6)
        m["roll"] += ATTEND[2] * attend
        for line in self._lines:
            for key, value in line.motion(now).items():
                m[key] += value
        return {key: max(-LIMITS[key], min(LIMITS[key], value)) for key, value in m.items()}

    def _awakeness(self, now):
        since, start, end = self._awake
        return start + (end - start) * _ramp(now - since, 2.0)

    def _attending(self, now):
        if self._attend is None:
            return 0.0
        since, start, until = self._attend

        def rising(t):
            return start + (1 - start) * _ramp(t - since, 0.8)

        return rising(now) if until is None else rising(until) * (1 - _ramp(now - until - 0.4, 1.2))

    def _release(self, now):
        if self._attend is not None and self._attend[2] is None:
            self._attend = (self._attend[0], self._attend[1], now)
