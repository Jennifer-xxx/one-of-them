"""Reachy's body: the Sovereign's poses and gestures, face detection, and a safe robot wrapper.

Gestures are queued on the Conversation App's movement manager, so they never
fight its 100 Hz control loop. Head tracking runs on the robot's daemon:
weakly while dormant (it only detects faces), fully while assessing. On top of
both, the bearing (bearing.py) keeps Reachy alive: it breathes, speaks and
listens with small, slow movements.
"""
import asyncio
import atexit
import logging
import math
import threading
import time
from dataclasses import dataclass

import numpy as np

from bearing import Bearing, ease

log = logging.getLogger("one_of_them.body")

EXIT_YAW = -35            # degrees Reachy turns to send the candidate out (check the sign in the room)
DETECT_WEIGHT = 0.15      # tracking strength while dormant: faces are detected, the head barely moves
OFFSETS_PER_SECOND = 25   # the bearing's head offsets sent to the daemon (the SDK's own wobble sends 20)
SMOOTHING = 0.08          # seconds: what is sent follows the bearing this closely


@dataclass(frozen=True)
class Pose:
    pitch: float = 0.0                  # degrees; positive looks down (the SDK's sleep pose is +24)
    yaw: float = 0.0
    roll: float = 0.0
    z: float = 0.0                      # millimeters
    antennas: tuple = (-0.17, 0.17)     # radians; further apart is lower


NEUTRAL = Pose()
DORMANT = Pose(pitch=18, z=-5, antennas=(-1.0, 1.0))
BOWED = Pose(pitch=14, antennas=(-0.6, 0.6))
EXIT = Pose(yaw=EXIT_YAW)


def head_matrix(pose):
    from reachy_mini.utils import create_head_pose
    return create_head_pose(z=pose.z, roll=pose.roll, pitch=pose.pitch, yaw=pose.yaw, mm=True, degrees=True)


def _glide_move(bearing):
    from reachy_mini.motion.move import Move
    from reachy_mini.utils.interpolation import linear_pose_interpolation

    class Glide(Move):
        """Glide through keyframes [(seconds, 4x4 head pose, antennas)], then hold the last one.
        The bearing's antenna movements are added throughout."""

        def __init__(self, frames):
            self.frames = frames

        @property
        def duration(self):
            return float("inf")         # holding stops the app's own idle "breathing": the bearing breathes

        def evaluate(self, t):
            head, antennas = self.frames[-1][1:]
            for (t0, h0, a0), (t1, h1, a1) in zip(self.frames, self.frames[1:]):
                if t <= t1:
                    s = ease((t - t0) / max(t1 - t0, 1e-6))      # minimum jerk
                    head, antennas = linear_pose_interpolation(h0, h1, s), a0 + (a1 - a0) * s
                    break
            return head, antennas + bearing.antennas(), 0.0

    return Glide


class _HeadOffsets:
    """Sends the bearing's head offsets to the daemon, which adds them after face tracking."""

    def __init__(self, robot, bearing):
        self.bearing, self.sent, self._stop = bearing, np.zeros(6), threading.Event()
        try:
            from reachy_mini.io.protocol import SetSpeechOffsetsCmd
            self._command, self._send = SetSpeechOffsetsCmd, robot.client.send_command
        except Exception as exc:
            log.warning("Reachy's bearing cannot move the head (%s): it stays still.", exc)
            self._stop.set()
            return
        self._thread = threading.Thread(target=self._run, name="bearing", daemon=True)
        self._thread.start()
        atexit.register(self.close)

    def _run(self):
        period, failed_at = 1 / OFFSETS_PER_SECOND, -math.inf
        follow = 1 - math.exp(-period / SMOOTHING)
        while not self._stop.wait(period):
            self.sent += (np.array(self.bearing.offsets()) - self.sent) * follow
            try:
                self._send(self._command(offsets=[float(v) for v in self.sent]))
            except Exception as exc:
                if time.monotonic() - failed_at >= 60:
                    failed_at = time.monotonic()
                    log.warning("Head offsets not sent (%s).", exc)

    def close(self):
        """Stop, and leave the head without offsets."""
        if not self._stop.is_set():
            self._stop.set()
            self._thread.join(timeout=0.5)
            try:
                self._send(self._command(offsets=[0.0] * 6))
            except Exception:
                pass


class Body:
    def __init__(self, robot, movement):
        self.robot, self.movement = robot, movement
        self.bearing = Bearing()
        self.Glide = _glide_move(self.bearing)
        self._antennas = np.array(NEUTRAL.antennas)
        self._offsets = _HeadOffsets(robot, self.bearing)

    def _current(self):
        try:
            return np.asarray(self.robot.get_current_head_pose(), dtype=float)
        except Exception:
            return head_matrix(NEUTRAL)

    def _glide(self, *steps):
        """Glide from where the head is now through (seconds, Pose or 4x4[, antennas]) steps."""
        frames, t = [(0.0, self._current(), self._antennas.copy())], 0.0
        for seconds, target, *antennas in steps:
            t += seconds
            matrix = head_matrix(target) if isinstance(target, Pose) else target
            if antennas:
                antennas = np.array(antennas[0], dtype=float)
            else:
                antennas = np.array(target.antennas, dtype=float) if isinstance(target, Pose) else frames[-1][2]
            frames.append((t, matrix, antennas))
        self._antennas = frames[-1][2]
        self.movement.clear_move_queue()
        self.movement.queue_move(self.Glide(frames))

    def _track(self, weight):
        try:
            if weight is None:
                self.robot.stop_head_tracking()
            else:
                self.robot.start_head_tracking(weight=weight)
        except Exception as exc:
            log.warning("Head tracking unavailable: %s", exc)

    def _later(self, seconds, action, *args):
        asyncio.get_running_loop().call_later(seconds, action, *args)

    def face_seen(self):
        try:
            return bool(self.robot.get_tracked_face(wait=False).detected)
        except Exception:
            return False

    def camera_works(self):
        """Faces can be detected at all (the simulators never run face detection)."""
        try:
            return self.robot.get_tracked_face(wait=False).ts is not None
        except Exception:
            return False

    # --- the Sovereign's moments -------------------------------------------
    def dormant(self):
        self.bearing.rest()
        self._glide((2.0, DORMANT))
        self._track(DETECT_WEIGHT)

    def wake(self):
        """Raise the head slowly, then follow the candidate's face."""
        self.bearing.wake()
        self._track(0.0)
        self._glide((2.5, NEUTRAL))
        self._later(2.6, self._track, 1.0)

    def tilt(self):
        """The one crack: a small curious tilt with an antenna twitch ("Interesting.")."""
        self._track(0.0)
        start = self._current()
        roll = math.radians(8)
        tilted = start @ np.array([[1, 0, 0, 0], [0, math.cos(roll), -math.sin(roll), 0],
                                   [0, math.sin(roll), math.cos(roll), 0], [0, 0, 0, 1]])
        self._glide((0.4, tilted, (-0.5, 0.25)), (0.8, start, NEUTRAL.antennas))
        self._later(1.3, self._track, 1.0)

    def lower(self):
        self._track(0.0)
        self._glide((1.5, BOWED))

    def raise_head(self):
        self._glide((0.3, NEUTRAL))

    def face_exit(self):
        self._glide((1.5, EXIT))

    # --- the bearing: speaking and listening ------------------------------------
    def speak(self, clips, text, start=None, grave=False):
        """Reachy queued this line (clips: [(pcm, silence after)]); grave for the verdict."""
        self.bearing.speak(clips, text, start, grave)

    def hush(self):
        self.bearing.hush()

    def heard(self):
        self.bearing.heard()

    def quiet(self):
        self.bearing.quiet()


class SafeRobot:
    """The robot as the Conversation App sees it (adapted from the midterm).

    Antenna targets are checked and clamped, and kept about 10 degrees from upright,
    where the antennas shake (the SDK's own rest pose keeps the same margin). An
    antenna failure never stops the head, body or voice, and after repeated
    failures antennas are left alone.
    The app's speech-driven head wobble is disabled: the Sovereign moves with its
    own bearing instead (bearing.py).
    """
    HEAD_BODY_IDS = ["body_rotation"] + [f"stewart_{i}" for i in range(1, 7)]
    ANTENNA_IDS = ["left_antenna", "right_antenna"]
    ANTENNA_LIMIT = 1.2
    UPRIGHT_MARGIN = 0.17                 # radians: the first antenna stays at or below -0.17, the second at or above
    ANTENNA_FAILURE_LIMIT = 20

    def __init__(self, robot):
        self._robot = robot
        self.antennas_on = True
        self._antenna_failures = 0
        self._lock = threading.Lock()

    @property
    def MOTOR_IDS(self):
        return self.HEAD_BODY_IDS + (self.ANTENNA_IDS if self.antennas_on else [])

    def __getattr__(self, name):
        return getattr(self._robot, name)

    def enable_wobbling(self):
        return None

    def _clean(self, antennas):
        if antennas is None or not self.antennas_on:
            return None
        try:
            values = [float(v) for v in antennas]
        except (TypeError, ValueError):
            return None
        if len(values) != 2 or not all(math.isfinite(v) for v in values):
            return None
        left, right = min(values[0], -self.UPRIGHT_MARGIN), max(values[1], self.UPRIGHT_MARGIN)
        return [max(-self.ANTENNA_LIMIT, left), min(self.ANTENNA_LIMIT, right)]

    def _failed(self, exc):
        with self._lock:
            self._antenna_failures += 1
            if self._antenna_failures >= self.ANTENNA_FAILURE_LIMIT and self.antennas_on:
                self.antennas_on = False
                log.warning("Antennas switched off after repeated errors (%s).", type(exc).__name__)

    def _send(self, send, antennas, **head_body):
        clean = self._clean(antennas)
        if clean is not None:
            try:
                result = send(antennas=clean, **head_body)
                self._antenna_failures = 0
                return result
            except Exception as exc:
                if not any(v is not None for v in head_body.values()):
                    self._failed(exc)
                    return None
                result = send(**head_body)
                self._failed(exc)
                return result
        return send(**head_body) if any(v is not None for v in head_body.values()) else None

    def set_target(self, head=None, antennas=None, body_yaw=None):
        return self._send(self._robot.set_target, antennas, head=head, body_yaw=body_yaw)

    def goto_target(self, head=None, antennas=None, duration=.5, method="minjerk", body_yaw=0.0):
        return self._send(lambda **kw: self._robot.goto_target(duration=duration, method=method, **kw),
                          antennas, head=head, body_yaw=body_yaw)

    def set_target_antenna_joint_positions(self, antennas):
        clean = self._clean(antennas)
        if clean is not None:
            try:
                return self._robot.set_target_antenna_joint_positions(clean)
            except Exception as exc:
                self._failed(exc)
        return None

    def _motors(self, method, ids):
        head_body = [i for i in (self.HEAD_BODY_IDS if ids is None else ids) if i in self.HEAD_BODY_IDS]
        antennas = [i for i in (self.ANTENNA_IDS if ids is None else ids) if i in self.ANTENNA_IDS]
        result = getattr(self._robot, method)(ids=head_body) if head_body else None
        if antennas and self.antennas_on:
            try:
                getattr(self._robot, method)(ids=antennas)
            except Exception as exc:
                self._failed(exc)
        return result

    def enable_motors(self, ids=None):
        return self._motors("enable_motors", ids)

    def disable_motors(self, ids=None):
        return self._motors("disable_motors", ids)

    def wake_up(self):
        from reachy_mini.utils import create_head_pose
        return self.goto_target(head=create_head_pose(), antennas=list(NEUTRAL.antennas), body_yaw=0.0, duration=1.5)

    def goto_sleep(self):
        return self.wake_up()
