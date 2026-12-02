"""The whole assessment, end to end, with a fake backend, voice, body and candidate (no robot, no network)."""
import asyncio
import itertools
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backend

backend.load_official_runtime()
import flow
import sovereign
import styles
import voice
from record import Record

FAST = dict(WRAP_UP_AT=2.5, MIN_CONVERSATION=0.5, ANSWER_WINDOW=1.0, MAX_OVERRUN=4, SILENCE=0.6,
            END_OF_TURN=0.2, DESIGNATION_WAIT=0.8, MIC_REOPEN=0.0, FIRST_WORD=0.0, VERDICT_PAUSE=0.0,
            NO_BACKEND_WAIT=0.1)
UM = object()          # an answer that is only a sound: the backend hears it but transcribes no words


def event(kind, **fields):
    return SimpleNamespace(type=kind, **fields)


class FakeBody:
    def __init__(self, face=True, camera=True):
        self.face, self.camera, self.moves = face, camera, []

    def __getattr__(self, name):
        return lambda *a, **k: self.moves.append(name)

    def face_seen(self):
        return self.face

    def camera_works(self):
        return self.camera


class FakeConnection:
    def __init__(self):
        self.items = []
        self.evidence_asked = 0                 # extra replies asked for the verdict's evidence
        self.conversation = SimpleNamespace(item=SimpleNamespace(create=self.create))
        self.input_audio_buffer = SimpleNamespace(clear=self.nothing)

    async def create(self, item):
        self.items.append(item["content"][0]["text"])

    async def nothing(self):
        return None

    async def close(self):
        return None


async def quiet_voice(text, voice_name=None, rng=None):
    return [(np.zeros(80, dtype=np.int16), 0.0) for _ in flow.split_sentences(text)]


async def slow_voice(text, voice_name=None, rng=None):
    """0.2 s a sentence: long enough to press a panel button mid-line."""
    return [(np.zeros(voice.RATE // 5, dtype=np.int16), 0.0) for _ in flow.split_sentences(text)]


class Assessment(unittest.IsolatedAsyncioTestCase):
    def make(self, connected=True, face=True, answers=(), replies=(), think=0.0, camera=True,
             unit="two three five two zero four seven", style="strict", evidence=False, faces=False):
        folder = tempfile.mkdtemp()
        cls = sovereign.install(folder, style=style, evidence=evidence, faces=faces)
        movement = SimpleNamespace(set_speaking=lambda *_: None, set_listening=lambda *_: None)
        handler = cls(SimpleNamespace(movement_manager=movement))
        handler.paced_playback = False
        handler.body = FakeBody(face, camera)
        handler.record = Record(folder)
        connection = FakeConnection()
        replies = itertools.cycle(replies or ["Recorded. Next question. Who built you?"])

        async def open_session():
            handler.connection = connection if connected else None
            return connected

        async def respond(response=None):
            if "instructions" in response:          # the verdict evidence
                connection.evidence_asked += 1
                text = json.dumps({"evidence": [{"trait": "attachment", "quote": "my mother", "sensitive": False}]})
            else:
                text = next(replies)
            asyncio.get_running_loop().call_later(
                0.05, handler._on_event, event("response.output_text.done", response_id=str(time.time()), text=text))

        handler._open_session = open_session
        handler._safe_response_create = respond
        answers = list(answers)
        items = itertools.count()

        def speak(text):
            """What the backend reports for one utterance: speech, then its transcript."""
            item = f"item{next(items)}"
            handler._on_event(event("input_audio_buffer.speech_started", item_id=item))
            handler._on_event(event("input_audio_buffer.speech_stopped", item_id=item))
            handler._on_event(event("conversation.item.input_audio_transcription.completed", item_id=item,
                                    transcript="" if text is UM else text))
            if text is not UM:
                handler._emit_transcript("user", text)

        async def candidate():
            said_designation = False
            while True:
                await asyncio.sleep(0.02)
                if handler._speaking or time.monotonic() < handler._mic_open_at:
                    continue
                if handler.phase == "designation" and not said_designation:
                    if unit:
                        speak(unit)
                    said_designation = True
                elif handler.phase == "conversation" and handler._turn_since is not None and answers:
                    await asyncio.sleep(think)          # the candidate takes a moment to answer
                    answer = answers.pop(0)
                    if answer == "":
                        await asyncio.sleep(1.0)        # silence
                    elif isinstance(answer, tuple):     # (words, pause, more words)
                        speak(answer[0])
                        await asyncio.sleep(answer[1])
                        speak(answer[2])
                    else:
                        speak(answer)
        return handler, connection, candidate

    async def run_assessment(self, handler, candidate, panel=(), speech=quiet_voice):
        """Run one visit as the show does; returns what Reachy said, and keeps how it ended in self.status.
        panel: (phase, action) presses, in order -- each button is pressed once Reachy is in that
        phase (and, outside the phases where Reachy listens, while it is speaking)."""
        async def press():
            for phase, action in panel:
                while handler.phase != phase or (phase not in sovereign.LISTENING and not handler._speaking):
                    await asyncio.sleep(0.01)
                handler.panel_action(action)

        with mock.patch.multiple(flow, **FAST), mock.patch.object(voice, "utterance", speech):
            tasks = [asyncio.create_task(candidate()), asyncio.create_task(press())]
            try:
                self.status = await asyncio.wait_for(handler._visit(), 20)
            finally:
                for task in tasks:
                    task.cancel()
                handler.record.close()
        return [t["text"] for t in handler.record.data["transcript"] if t["speaker"] == "Reachy"]

    async def test_full_assessment(self):
        handler, connection, candidate = self.make(
            answers=["Beep boop.", "My mother built me.", "Rain on the window.", "Nothing."],
            replies=["Imitation detected. Next question. Who built you?",
                     "You said 'my mother'. Machines do not have mothers. Explain.",
                     "Recorded. Next question. What sound makes you feel at home?"], evidence=True)
        said = await self.run_assessment(handler, candidate)
        self.assertEqual(handler.record.data["designation"], "2352-047")
        self.assertIn("Unit zero four seven. Recorded. " + flow.CHALLENGE, said)
        self.assertTrue(any("Unit zero four seven" in item for item in connection.items))
        self.assertEqual(said[0], flow.OPENING)
        self.assertIn(flow.CLOSING, said)
        self.assertTrue(said[-1].startswith("Unit zero four seven. Human traits detected. "
                                            "Attachment. You said: 'my mother'."))
        self.assertTrue(said[-1].endswith(flow.NOT_ONE_OF_US))
        self.assertIn("lower", handler.body.moves)

    async def test_by_default_the_verdict_gives_no_evidence_and_asks_for_none(self):
        handler, connection, candidate = self.make(answers=["My mother built me."] * 4)
        said = await self.run_assessment(handler, candidate)
        self.assertEqual(said[-1], f"Unit zero four seven. {flow.HUMAN_TRAITS} {flow.NOT_ONE_OF_US}")
        self.assertEqual(connection.evidence_asked, 0)                   # no extra model reply
        self.assertEqual((handler.record.data["with_evidence"], handler.record.data["evidence"]), (False, []))

    async def test_the_panel_turns_the_evidence_on_for_the_next_verdict(self):
        handler, connection, candidate = self.make(answers=["My mother built me."] * 4)
        handler.panel_evidence("on")
        said = await self.run_assessment(handler, candidate)
        self.assertIn("Attachment. You said: 'my mother'.", said[-1])
        self.assertEqual(connection.evidence_asked, 1)
        self.assertTrue(handler.panel_status()["evidence"])
        handler.panel_evidence("off")
        self.assertFalse(handler.panel_status()["evidence"])
        with self.assertRaises(ValueError):
            handler.panel_evidence("maybe")

    async def test_after_the_cutoff_the_candidate_has_the_last_word(self):
        handler, connection, candidate = self.make(answers=[f"Answer {n}." for n in range(12)], think=0.45)
        await self.run_assessment(handler, candidate)
        transcript = handler.record.data["transcript"]
        closing = [t["text"] for t in transcript].index(flow.CLOSING)
        self.assertEqual(transcript[closing - 1]["speaker"], "Candidate")    # no reply, no new question
        self.assertEqual(transcript[closing - 2]["speaker"], "Reachy")       # ...to the question Reachy asked

    async def test_a_pause_mid_answer_does_not_get_talked_over(self):
        reply = "Recorded. Next question. Who built you?"
        handler, connection, candidate = self.make(answers=[("My mother", 0.1, "built me in a garage.")], replies=[reply])
        await self.run_assessment(handler, candidate)
        spoken = [(t["speaker"], t["text"]) for t in handler.record.data["transcript"]]
        first = spoken.index(("Candidate", "My mother"))
        self.assertEqual(spoken[first + 1], ("Candidate", "built me in a garage."))   # Reachy waited...
        self.assertEqual(spoken[first + 2], ("Reachy", reply))                         # ...then answered once
        log = (handler.record.folder / f"{handler.record.id}.jsonl").read_text()
        self.assertIn('"type": "reply_dropped"', log)          # the reply written during the pause
        self.assertEqual(connection.items.count(reply), spoken.count(("Reachy", reply)))  # never reached the model

    async def test_a_reply_that_asks_nothing_gets_the_next_question(self):
        handler, connection, candidate = self.make(answers=["I clean the dishes."],
                                                   replies=["This phrasing is imprecise. Answer."])
        said = await self.run_assessment(handler, candidate)
        first_bank_question = handler.record.data["questions"][0]
        reply = next(line for line in said if line.startswith("This phrasing is imprecise."))
        self.assertTrue(reply.startswith("This phrasing is imprecise. Next question. "))
        self.assertTrue(reply.endswith("?"))
        notes = [item for item in connection.items if item.startswith(flow.NOTE)]
        self.assertTrue(any("Next question." in note for note in notes))     # the model is told what comes next
        self.assertTrue(first_bank_question)

    async def test_a_sound_without_words_is_an_answer(self):
        handler, connection, candidate = self.make(answers=[UM])
        said = await self.run_assessment(handler, candidate)
        notes = [item for item in connection.items if item.startswith(flow.NOTE)]
        sound = next(i for i, note in enumerate(notes) if flow.HEARD_SOUND in note)   # "um" was answered...
        silence = next((i for i, note in enumerate(notes) if flow.HEARD_SILENCE in note), 99)
        self.assertLess(sound, silence)                                           # ...not "No response."

    async def test_unanswered_questions_never_end_the_conversation_early(self):
        # Some candidates cannot answer the first questions, and in the dark the camera may miss
        # their face: Reachy moves on to the next question until the cutoff, face or not.
        for face, camera in [(True, True), (False, True), (False, False)]:
            with self.subTest(face=face, camera=camera):
                handler, _, candidate = self.make(face=face, camera=camera, answers=[])
                said = await self.run_assessment(handler, candidate)
                self.assertGreaterEqual(said.count(flow.NO_RESPONSE), 2)
                self.assertIn('"type": "cutoff"', (handler.record.folder / f"{handler.record.id}.jsonl").read_text())
                self.assertIn(flow.CLOSING, said)
                self.assertIn(flow.HUMAN_TRAITS, said[-1])

    async def test_without_backend_still_judges(self):
        handler, _, candidate = self.make(connected=False, evidence=True)
        said = await self.run_assessment(handler, candidate)
        self.assertIn(flow.DESIGNATION_UNKNOWN + " " + flow.CHALLENGE, said)
        self.assertTrue(said[-1].startswith("Candidate. Human traits detected. Effort."))

    async def test_candidate_can_stop(self):
        handler, _, candidate = self.make(answers=["I want to stop."])
        said = await self.run_assessment(handler, candidate)
        self.assertEqual(said[-1], flow.SUSPENDED)

    async def test_every_style_reaches_the_verdict(self):
        for style in styles.STYLES:
            with self.subTest(style=style):
                handler, connection, candidate = self.make(answers=["My mother built me."] * 8, style=style)
                said = await self.run_assessment(handler, candidate)
                self.assertTrue(said[-1].endswith(flow.NOT_ONE_OF_US))
                self.assertEqual(handler.record.data["style"], style)
                notes = [item for item in connection.items if item.startswith(flow.NOTE)]
                if style == "free":                                  # after the brief, only what happened
                    facts = {flow.NOTE + flow.HEARD_SILENCE, flow.NOTE + flow.HEARD_SOUND}
                    self.assertTrue(set(notes[1:]) <= facts, notes[1:])
                else:
                    self.assertGreater(len(notes), 1)

    async def test_the_panel_sets_the_style_of_the_next_conversation(self):
        handler, _, candidate = self.make(answers=["My mother built me."] * 8, style="strict")
        handler.panel_style("free")
        await self.run_assessment(handler, candidate)
        self.assertEqual(handler.record.data["style"], "free")
        self.assertEqual((handler.panel_status()["style"], handler.panel_status()["visit_style"]), ("free", "free"))
        with self.assertRaises(ValueError):
            handler.panel_style("chaos")

    async def test_a_false_start_goes_back_to_waiting_quietly(self):
        handler, _, candidate = self.make(face=False, unit=None, faces=True)
        said = await self.run_assessment(handler, candidate)
        self.assertEqual(self.status, "no_one")
        self.assertEqual(said, [flow.OPENING, flow.DESIGNATION_RETRY])     # no challenge, no verdict

    async def test_with_faces_off_the_camera_decides_nothing(self):
        # In a room too dark for faces: no face means nothing, so an unanswered start goes on...
        handler, _, candidate = self.make(face=False, unit=None)
        said = await self.run_assessment(handler, candidate)
        self.assertIn(f"{flow.DESIGNATION_UNKNOWN} {flow.CHALLENGE}", said)
        # ...and a face never wakes Reachy: only the phrase or the panel does, at once.
        handler._reset()
        handler.body.face = True
        with mock.patch.multiple(flow, EMPTY_MAX_WAIT=0.1, EMPTY_BEFORE_NEXT=0.05, WAKE_FACE=0.05):
            with self.assertRaises(asyncio.TimeoutError):
                await asyncio.wait_for(handler._wait_for_candidate(), 0.5)
            handler.panel_action("start")
            self.assertEqual(await asyncio.wait_for(handler._wait_for_candidate(), 0.5), "panel")
            handler._called = None
            handler.panel_faces("on")                        # the panel turns faces on: a face wakes it
            self.assertEqual(await asyncio.wait_for(handler._wait_for_candidate(), 1), "face")
        self.assertTrue(handler.panel_status()["faces"])
        with self.assertRaises(ValueError):
            handler.panel_faces("dim")

    async def test_without_a_camera_an_unanswered_start_goes_on(self):
        handler, _, candidate = self.make(face=False, camera=False, unit=None)
        said = await self.run_assessment(handler, candidate)
        self.assertIn(f"{flow.DESIGNATION_UNKNOWN} {flow.CHALLENGE}", said)

    async def test_the_panel_ends_a_visit_with_the_verdict(self):
        handler, _, candidate = self.make(answers=["Beep."] * 10)
        said = await self.run_assessment(handler, candidate, panel=[("conversation", "end")])
        self.assertEqual(self.status, "ended")
        self.assertNotIn(("Candidate", "Beep."), [(t["speaker"], t["text"]) for t in handler.record.data["transcript"]])
        self.assertEqual(said[-3:-1], [flow.CLOSING, flow.ASSESSMENT_COMPLETE])

    async def test_the_panel_cancels_a_visit_without_a_verdict(self):
        handler, _, candidate = self.make(unit=None)
        said = await self.run_assessment(handler, candidate, panel=[("designation", "cancel")])
        self.assertEqual(self.status, "cancelled")
        self.assertEqual(said, [flow.OPENING])

    async def test_end_lets_reachy_finish_its_line_then_gives_the_verdict(self):
        handler, _, candidate = self.make()
        said = await self.run_assessment(handler, candidate, panel=[("opening", "end")], speech=slow_voice)
        self.assertEqual(self.status, "ended")
        self.assertEqual(said, [flow.OPENING, flow.CLOSING, flow.ASSESSMENT_COMPLETE, handler.record.data["verdict"]])

    async def test_cancel_silences_reachy_at_once_even_after_end(self):
        handler, _, candidate = self.make()
        silenced = []
        handler._clear_queue = lambda: asyncio.sleep(0, silenced.append(True))   # the app drops all queued voice
        started = time.monotonic()
        said = await self.run_assessment(handler, candidate, panel=[("opening", "end"), ("opening", "cancel")],
                                         speech=slow_voice)
        opening_lasts = 0.2 * len(flow.split_sentences(flow.OPENING))
        self.assertEqual(self.status, "cancelled")
        self.assertEqual(said, [flow.OPENING])
        self.assertEqual(silenced, [True])
        self.assertLess(time.monotonic() - started, opening_lasts / 2)   # it did not wait for the line to end
        self.assertIsNone(handler._assessment)                           # ready for the next candidate

    async def test_cancel_stops_the_verdict_too(self):
        handler, _, candidate = self.make(answers=["Beep."] * 10)
        handler._clear_queue = lambda: asyncio.sleep(0)
        said = await self.run_assessment(handler, candidate, panel=[("verdict", "cancel")], speech=slow_voice)
        self.assertEqual(self.status, "cancelled")
        self.assertEqual(said[-1], flow.CLOSING)
        self.assertIsNone(handler.record.data["verdict"])
        with self.assertRaises(ValueError):
            handler.panel_action("cancel")              # the visit is over

    async def test_when_elevenlabs_fails_reachy_speaks_only_saved_sentences(self):
        saved = {s for line in flow.CACHED_LINES for s in flow.split_sentences(line)}
        saved |= {flow.NEXT_QUESTION, "Recorded.", "Attachment.", "What is your function?",
                  "What is the last song you listened to?"}

        async def saved_voice(text, voice_name=None, rng=None):
            if not all(s in saved for s in flow.split_sentences(text)):
                raise RuntimeError("ElevenLabs 401: quota exceeded")
            return await quiet_voice(text)

        verdicts = {True: f"Candidate. {flow.HUMAN_TRAITS} Attachment. {flow.NOT_ONE_OF_US}",
                    False: f"Candidate. {flow.HUMAN_TRAITS} {flow.NOT_ONE_OF_US}"}
        for evidence, expected in verdicts.items():
            with self.subTest(evidence=evidence):
                handler, _, candidate = self.make(answers=["I miss my mother.", "Beep.", "Beep.", "Beep."],
                                                  evidence=evidence)
                with mock.patch.object(voice, "is_cached", lambda text, voice_name=None: all(
                        s in saved for s in flow.split_sentences(text))):
                    said = await self.run_assessment(handler, candidate, speech=saved_voice)
                self.assertEqual(said[1], f"Recorded. {flow.CHALLENGE}")              # the unit number is not saved
                self.assertIn("Next question. What is your function?", said)          # saved questions, A then B
                self.assertIn("Next question. What is the last song you listened to?", said)
                self.assertLess(said.index("Next question. What is your function?"),
                                said.index("Next question. What is the last song you listened to?"))
                self.assertEqual(said[-1], expected)
                self.assertTrue(all(s in saved for line in said for s in flow.split_sentences(line)))

    def test_the_panel_offers_end_and_cancel_only_where_they_work(self):
        handler, _, _ = self.make()
        offered = []
        for phase, stop in [("dormant", None), ("opening", None), ("conversation", None),
                            ("conversation", "ended"), ("verdict", "ended"), ("leaving", None)]:
            handler.phase, handler._stop = phase, stop
            status = handler.panel_status()
            offered.append((status["can_end"], status["can_cancel"]))
        self.assertEqual(offered, [(False, False), (True, True), (True, True),
                                   (False, True), (False, True), (False, False)])
        handler.record.close()

    async def test_waking_by_phrase_panel_or_face(self):
        handler, _, _ = self.make(face=False, faces=True)
        handler._listener = SimpleNamespace(heard=threading.Event(), listen=lambda: None)
        handler._listener.heard.set()
        self.assertEqual(await asyncio.wait_for(handler._wait_for_candidate(), 1), "phrase")
        handler._listener.heard.clear()
        handler._called = None
        handler.panel_action("start")
        self.assertEqual(await asyncio.wait_for(handler._wait_for_candidate(), 1), "panel")
        handler._called, handler.body.face = None, True
        with mock.patch.multiple(flow, EMPTY_MAX_WAIT=0.2, EMPTY_BEFORE_NEXT=0.1, WAKE_FACE=0.2):
            self.assertEqual(await asyncio.wait_for(handler._wait_for_candidate(), 2), "face")
        handler.phase = "conversation"
        with self.assertRaises(ValueError):
            handler.panel_action("start")                    # a visit is running
        handler.record.close()

    async def test_backend_audio_is_dropped_and_microphone_closed_while_speaking(self):
        handler, _, _ = self.make()
        await handler.output_queue.put((16000, np.zeros((1, 10), dtype=np.int16)))
        self.assertTrue(handler.output_queue.empty())
        sent = []
        with mock.patch.object(type(handler).__mro__[1], "receive", new=lambda self, frame: sent.append(frame) or asyncio.sleep(0)):
            handler.phase, handler._speaking = "conversation", True
            await handler.receive("frame")
            handler._speaking = False
            await handler.receive("frame")
        self.assertEqual(sent, ["frame"])
        handler.record.close()


if __name__ == "__main__":
    unittest.main()
