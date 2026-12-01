"""Reachy the Sovereign: one assessment after another, inside the official Conversation App.

For every candidate:  dormant -> wake -> opening -> unit number -> conversation
-> soft cutoff -> verdict -> leave -> dormant.  The language model speaks only
during the conversation; every other line is fixed and comes from the voice
cache. Nothing needs an operator, and nothing can stall the loop: without a
backend, a voice or a model reply, Reachy still reaches the verdict. If ElevenLabs
fails, Reachy speaks only sentences it has saved: the fixed lines, bank questions
it has asked before, and a verdict naming only traits it has named before. A backstage
panel (panel.py) can still start a visit, end it early (Reachy finishes its
line, then gives the verdict) or cancel it (Reachy falls silent at once), and
choose the style, whether the verdict gives its evidence, and whether faces wake
Reachy (both off by default).

Reachy never talks over the candidate. It answers only once they have really
finished: a reply written while they paused is dropped if they go on. After
the cutoff the candidate's answer is the last word, and the verdict follows.

The backend is used sparingly: one session per candidate, opened on waking and
closed on leaving; replies are text only (Reachy's voice is ElevenLabs), and
the verdict evidence, when it is on, is one extra reply inside that same session.
"""
import asyncio
import logging
import time
from contextlib import suppress

import numpy as np

import backend
import flow
import questions
import styles
import verdict
import voice
import wake
from body import Body
from keys import key
from record import Record, recent_question_ids

log = logging.getLogger("one_of_them")
RATE = voice.RATE
CHUNK = RATE // 10          # 100 ms of audio per output frame
VAD_LAG = 0.4               # the backend reports speech this long after it starts
LOCAL_VAD_LAG = 0.2         # ...and the computer's own voice detection this long
REPLY_TIMEOUT = 10          # a reply that has not come by now is not coming
LISTENING = {"designation", "conversation"}
ENDABLE = {"opening", "designation", "conversation"}   # the panel can send a visit to the verdict here
CANCELLABLE = ENDABLE | {"verdict"}                    # ...and cancel it here, verdict and all
running = None              # the Sovereign's handler once the app has made it (for the panel)


class _Output(asyncio.Queue):
    """The app's output queue, carrying only Reachy's ElevenLabs voice (backend audio is dropped)."""

    def __init__(self, owner):
        super().__init__()
        self.owner = owner

    async def put(self, item):
        if isinstance(item, tuple):
            owner = self.owner
            if owner.playback_frame_epochs.pop(id(item[1]), None) is not None and owner.paced_playback:
                owner.playback_pending_frames = max(0, owner.playback_pending_frames - 1)
            return
        await super().put(item)

    async def put_voice(self, pcm):
        owner = self.owner
        for start in range(0, pcm.size, CHUNK):
            frame = pcm[start:start + CHUNK].reshape(1, -1)
            owner.playback_frame_epochs[id(frame)] = owner.playback_epoch
            if owner.paced_playback:
                owner.playback_pending_frames += 1
            await super().put((RATE, frame))


class _Observed:
    """The backend client, wrapped so the handler sees every event it receives."""

    def __init__(self, client, on_event):
        self._client, self._on_event = client, on_event
        self.realtime = self

    def __getattr__(self, name):
        return getattr(self._client, name)

    def connect(self, **kwargs):
        return _ObservedManager(self._client.realtime.connect(**kwargs), self._on_event)


class _ObservedManager:
    def __init__(self, manager, on_event):
        self._manager, self._on_event = manager, on_event

    async def __aenter__(self):
        return _ObservedConnection(await self._manager.__aenter__(), self._on_event)

    async def __aexit__(self, *exc):
        return await self._manager.__aexit__(*exc)


class _ObservedConnection:
    def __init__(self, connection, on_event):
        self._connection, self._on_event = connection, on_event

    def __getattr__(self, name):
        return getattr(self._connection, name)

    async def __aiter__(self):
        async for event in self._connection:
            self._on_event(event)
            yield event


def install(records_dir, voice_name=voice.VOICE, style="strict", evidence=False, faces=False):
    """Replace the app's conversation handler with the Sovereign (in this process only).
    style: how the conversation is steered at first (styles.py); evidence: whether the
    verdict names the traits and quotes the candidate; faces: whether a face seen by the
    camera wakes Reachy and tells it the circle is empty (off for a room too dark to see
    them). The panel can change all three."""
    from reachy_mini_conversation_app import huggingface_realtime as realtime
    from reachy_mini_conversation_app.streaming import audio_to_int16
    base = getattr(realtime, "_official_handler", realtime.HuggingFaceRealtimeHandler)
    realtime._official_handler = base

    class SovereignHandler(base):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.output_queue = _Output(self)
            self.phase = "dormant"
            self.body = None
            self.record = None
            self._events = asyncio.Queue()
            self._session = None
            self._speaking = False
            self._mic_open_at = 0.0
            self._turn_since = None         # since when the floor is the candidate's and they are silent
            self._asked = False             # Reachy's last line asked them something
            self._answering = False         # ...and they have made a sound since that line
            self._heard_at = None           # when the candidate last started speaking
            self._quiet_since = None        # ...and when they last stopped
            self._voice_at = None           # the last moment a voice was heard since Reachy's line (local detection)
            self._pause_noted = False       # the pause before answering that line is recorded
            self._untranscribed = {}        # speech still being transcribed: item id -> when it stopped
            self._replies_due = 0           # conversation replies asked for that have not arrived
            self._evidence = None
            self._replies_seen = set()
            self._stop = None               # "suspended" (the candidate asked) or "ended" (the panel)
            self._assessment = None         # the running assessment's task: the panel's cancel stops it
            self._called = None             # "phrase" or "panel": wake now
            self._listener = None           # hears the escorts' phrase (wake.py)
            self.style = style              # for the next conversation (the panel may change it)
            self.evidence = evidence        # for the next verdict (the panel may change it)
            self.faces = faces              # faces decide when to wake (the panel may change it)
            global running
            running = self

        # --- official-app behaviour the Sovereign does not use -------------------
        async def _send_startup_greeting_prompt(self):
            """No greeting from the model: Reachy speaks its own opening."""

        def _idle_behavior_ready(self):
            return False

        async def _interrupt_playback(self, **kwargs):
            return None                      # the Sovereign is never interrupted

        def _get_session_config(self, tool_specs):
            session = super()._get_session_config([])
            session["instructions"] = backend.instructions()  # the Sovereign, whatever profile the app loaded
            session["audio"]["input"]["transcription"]["language"] = "en"
            session["audio"]["input"]["turn_detection"] = {
                "type": "server_vad", "interrupt_response": False, "create_response": False}
            session["audio"]["output"]["voice"] = "Aiden"     # required by the backend, never heard
            session["tools"], session["tool_choice"] = [], "none"
            return session

        async def _build_realtime_client(self):
            return _Observed(await super()._build_realtime_client(), self._on_event)

        # --- the show loop (replaces the app's single conversation) --------------
        async def start_up(self):
            if realtime.config.LOCAL_VAD_ENABLED:
                try:
                    self._local_vad = await asyncio.to_thread(realtime.SileroVAD)
                except Exception as exc:
                    log.warning("Local voice detection unavailable (%s).", exc)
                    self.paced_playback = False
            self.body = Body(self.deps.reachy_mini, self.deps.movement_manager)
            problem = wake.problem()
            if problem:
                log.warning("The wake phrase cannot be heard (%s): Reachy wakes for a face or the panel.", problem)
            else:
                self._listener = await asyncio.to_thread(wake.PhraseListener)
            try:
                await voice.prepare(voice_name)
            except Exception as exc:
                log.warning("Voice cache not prepared (%s); lines will be synthesized live.", exc)
            log.info("The Sovereign is ready. Voice: %s. Records: %s", voice_name, records_dir)
            while True:
                await self._one_candidate()

        async def _one_candidate(self):
            self._reset()
            self.body.dormant()
            called_by = await self._wait_for_candidate()
            self.record = Record(records_dir)
            self.record.set(called_by=called_by)
            log.info("Assessment %s begins (called by %s).", self.record.id, called_by)
            status = "interrupted"                           # if the app closes mid-visit
            try:
                status = await self._visit()
            finally:
                self.record.close(status)
                log.info("Assessment %s ended: %s.", self.record.id, status)
            if status not in ("cancelled", "no_one"):
                await asyncio.sleep(flow.LEAVE_WAIT)         # the escorts lead the candidate out

        async def _visit(self):
            """Run the assessment as its own task, which the panel's cancel stops at once.
            Returns how it ended: complete, ended, suspended, no_one, error or cancelled."""
            self._assessment = asyncio.create_task(self._assess())
            try:
                return await self._assessment
            except asyncio.CancelledError:
                if asyncio.current_task().cancelling():
                    raise                                    # the app is closing, not the panel
                await self._silence()
                return "cancelled"
            finally:
                self.phase = "leaving"
                self._assessment = None
                await self._close_session()

        def _reset(self):
            self.phase, self._stop, self._evidence, self._called = "dormant", None, None, None
            if self._listener is not None:
                self._listener.listen()
            self._events = asyncio.Queue()
            self._replies_seen.clear()
            self._untranscribed.clear()
            self._turn_since = self._heard_at = self._quiet_since = self._voice_at = None
            self._asked = self._answering = self._pause_noted = False
            self._replies_due = 0

        async def _wait_for_candidate(self):
            """Until someone is called; returns by what: "phrase", "panel" or "face".

            The escorts' phrase and the panel wake Reachy at once. A face (when faces
            are on) counts only once the circle has been empty for a moment (the last
            candidate has gone).
            """
            ready, empty_since, give_up, face_since = False, None, time.monotonic() + flow.EMPTY_MAX_WAIT, None
            while True:
                now = time.monotonic()
                if self._listener is not None and self._listener.heard.is_set():
                    self._called = self._called or "phrase"
                if self._called:
                    return self._called
                face = self._face_seen()
                if not ready:
                    empty_since = None if face else (empty_since or now)
                    ready = bool(empty_since and now - empty_since >= flow.EMPTY_BEFORE_NEXT) or now >= give_up
                else:
                    face_since = (face_since or now) if face else None
                    if face_since and now - face_since >= flow.WAKE_FACE:
                        return "face"
                await asyncio.sleep(0.1)

        # --- one assessment ------------------------------------------------------
        async def _assess(self):
            """One assessment; returns how it ended. If a step fails, the verdict is still given."""
            woke = time.monotonic()
            opening = asyncio.create_task(self._open_session())
            try:
                self.phase = "opening"
                self.body.wake()
                await asyncio.sleep(flow.FIRST_WORD)
                await self._say(flow.OPENING, tell_model=False)
                connected = await opening
                if connected:
                    await self._tell("assistant", flow.OPENING)
                designation = await self._designation() if connected and not self._stop else None
                if self._stop is None and designation is None and await self._nobody_here():
                    return "no_one"                            # a false start: back to waiting, quietly
                if self._stop is None:
                    await self._conversation(woke, designation, connected)
                if self._stop == "suspended":
                    await self._say(flow.SUSPENDED, tell_model=False)
                else:
                    await self._verdict()
                return self._stop or "complete"
            except Exception as exc:
                log.exception("Assessment failed; giving the verdict anyway.")
                self.record.error("assessment", exc)
                if self.phase != "verdict":
                    with suppress(Exception):
                        await self._verdict()
                return "error"
            finally:
                opening.cancel()                               # still connecting when the visit was cancelled

        async def _conversation(self, woke, designation, connected):
            style = self.style
            plan = styles.make(style, questions.pick(recent_question_ids(records_dir)))
            self.record.set(style=style, designation=designation, questions=plan.ids())
            if connected:
                seconds = int(flow.conversation_seconds(woke, time.monotonic()))
                await self._tell("system", flow.candidate_brief(designation, seconds, plan.brief()))
            self.phase = "conversation"
            await self._say(f"{flow.unit_confirmation(designation)} {flow.CHALLENGE}")
            if connected:
                now = time.monotonic()
                await self._converse(now + flow.conversation_seconds(woke, now), plan)
            else:
                await asyncio.sleep(flow.NO_BACKEND_WAIT)      # let them perform, then judge

        def _hesitation(self):
            """How long the candidate took to begin this answer, if slower than Reachy's own replies."""
            pauses = self.record.data["pauses"]
            return verdict.hesitation(pauses[-1], self.record.data["reply_delays"]) if self._pause_noted and pauses else None

        async def _nobody_here(self):
            """Nobody answered the unit number and no face is before Reachy: woken by mistake.
            Without faces (off, or no camera) nobody can be seen to be absent: the visit goes on."""
            if self.record.candidate_lines() or not (self.faces and self.body.camera_works()):
                return False
            for _ in range(10):
                if self._face_seen():
                    return False
                await asyncio.sleep(0.1)
            return True

        def _face_seen(self):
            return self.faces and self.body.face_seen()

        async def _designation(self):
            """Listen for the unit number; ask once more, then go on without it."""
            self.phase = "designation"
            for attempt in range(2):
                heard, maybe = [], None
                now = time.monotonic()
                deadline, give_up = now + flow.DESIGNATION_WAIT, now + flow.DESIGNATION_WAIT + 10
                while True:
                    text = await self._next_user(deadline - time.monotonic())
                    if text is None and self._stop:
                        return None
                    if text is None:
                        now = time.monotonic()
                        if self._candidate_mid_turn(now) and now < give_up:
                            deadline = now + 1.0             # still reading it out
                            continue
                        break
                    heard.append(text)
                    found = flow.parse_designation(" ".join(heard))
                    if found:
                        await self._until_finished(limit=6)  # let them finish the sentence
                        return found
                    maybe = flow.parse_designation(" ".join(heard), partial=True) or maybe
                    deadline = min(deadline, time.monotonic() + (3 if maybe else 4))   # more digits may follow
                if maybe:
                    return maybe                             # "forty-seven"
                if attempt == 0 and not self._stop:
                    await self._say(flow.DESIGNATION_RETRY)
            return None

        async def _next_user(self, timeout):
            """The candidate's next words, or None after `timeout` or once the panel stops the visit."""
            end = time.monotonic() + max(0.0, timeout)
            while (left := end - time.monotonic()) > 0 and self._stop is None:
                try:
                    kind, value = await asyncio.wait_for(self._events.get(), min(left, 0.2))
                except asyncio.TimeoutError:
                    continue
                if kind == "user":
                    return value
            return None

        async def _converse(self, deadline, plan):
            """Talk until the soft cutoff; after it, the candidate's answer is the last word.

            A reply is asked for as soon as the candidate's words arrive, so it is ready
            when they finish, but it is spoken only once they have really finished. If
            they go on after a pause it is dropped and asked for again, with all they
            said. After the cutoff nothing more is asked: the candidate finishes, or
            takes up the question Reachy has just asked, and the assessment closes.
            `plan` steers the model in this assessment's style (styles.py).
            """
            asked_at, unanswered = None, False          # asked_at: when the reply in progress was asked for

            async def ask(heard="answer"):
                note = plan.note(heard, deadline - time.monotonic(), self._hesitation())
                if note:
                    await self._tell("system", note)
                return await self._request_reply()

            while self._stop is None:
                now = time.monotonic()
                if self.connection is None:
                    log.warning("Backend connection lost; moving to the verdict.")
                    return
                if asked_at is not None and now - asked_at > REPLY_TIMEOUT:
                    self.record.event("reply_timeout")
                    asked_at = None
                if now >= deadline:
                    if self._conversation_over(now, deadline):
                        self.record.event("cutoff", overrun=round(now - deadline, 1))
                        return
                elif asked_at is None and unanswered and self._finished(now):
                    asked_at = await ask()                       # they went on after a pause: answer it all
                try:
                    kind, value = await asyncio.wait_for(self._events.get(), 0.1)
                except asyncio.TimeoutError:
                    kind, value = None, None
                now = time.monotonic()
                if kind == "user":
                    if flow.wants_to_end(value):
                        self._stop = "suspended"
                        return
                    unanswered = True
                    if asked_at is None and now < deadline and not self._candidate_mid_turn(now):
                        asked_at = await ask()
                elif kind == "reply":
                    since, asked_at = asked_at, None
                    self.record.event("model_reply", text=value)
                    if since is None or now >= deadline:
                        continue                                 # after the cutoff they have the last word
                    text = plan.complete(flow.clean_reply(value))
                    clips = await self._voice(text)
                    if clips is None:                            # ElevenLabs failed: a saved question instead
                        text = self._saved_question()
                        if text is None:
                            self.record.event("no_saved_question")
                            return                               # nothing left to ask aloud: the verdict
                        clips = await self._voice(text)
                    if clips is None or not await self._still_finished(since) or time.monotonic() >= deadline:
                        self.record.event("reply_dropped", text=text)
                        continue
                    if text.startswith("Interesting"):
                        self.body.tilt()
                    if self._voice_at is not None:              # how fast a machine answers: the verdict's yardstick
                        self.record.reply_delay(time.monotonic() - self._voice_at)
                    unanswered = False
                    await self._play(text, clips)
                    plan.spoken(text)
                elif kind is None and asked_at is None and now < deadline and self._silent_too_long(now, flow.SILENCE):
                    if self._answering:                          # a sound with no words ("um") is an answer too
                        asked_at = await ask("sound")
                        continue
                    # Some cannot answer the first questions: however many go unanswered, the next
                    # one comes, until the cutoff. (If the candidate has left, the panel ends the visit.)
                    await self._say(flow.NO_RESPONSE)
                    asked_at = await ask("silence")

        def _conversation_over(self, now, deadline):
            """After the cutoff: has the candidate had the last word?"""
            if now - deadline >= flow.MAX_OVERRUN:
                return True                         # constant noise must not hold the room
            if not self._finished(now):
                return False                        # they are speaking, or have only just stopped
            if self._answering or not self._asked:
                return True                         # they answered (no reply follows), or nothing was asked
            return now - max(self._turn_since or deadline, deadline) >= flow.ANSWER_WINDOW

        def _candidate_mid_turn(self, now):
            """Speaking, or stopped with their words still being transcribed."""
            return bool(self._server_speech or any(now - t < 3 for t in self._untranscribed.values()))

        def _finished(self, now):
            """Not speaking, and quiet long enough that a pause would have ended."""
            return not self._candidate_mid_turn(now) and (
                self._quiet_since is None or now - self._quiet_since >= flow.END_OF_TURN)

        def _silent_too_long(self, now, limit):
            return (self._turn_since is not None and now - self._turn_since >= limit
                    and not self._candidate_mid_turn(now))

        async def _until_finished(self, limit):
            give_up = time.monotonic() + limit
            while time.monotonic() < give_up and not self._finished(time.monotonic()) and self._stop is None:
                await asyncio.sleep(0.05)

        async def _still_finished(self, since, limit=8.0):
            """Wait until the candidate has really finished; False if they spoke again after `since`
            (or the panel ended the visit meanwhile)."""
            give_up = time.monotonic() + limit
            while time.monotonic() < give_up:
                if self._stop or (self._heard_at is not None and self._heard_at > since):
                    return False
                if self._finished(time.monotonic()):
                    return True
                await asyncio.sleep(0.05)
            return False

        async def _verdict(self):
            """The verdict; with evidence, it names the traits found and quotes the candidate.
            Without it (the default) no evidence is asked for: no extra model reply."""
            self.phase = "verdict"
            with_evidence = self.evidence                        # a change on the panel waits for the next verdict
            lines = self.record.candidate_lines()
            evidence = asyncio.create_task(self._find_evidence(lines)) if with_evidence else None
            await self._say(flow.CLOSING, tell_model=False)
            self.body.lower()
            await asyncio.sleep(flow.VERDICT_PAUSE)
            await self._say(flow.ASSESSMENT_COMPLETE, tell_model=False)
            self.body.raise_head()
            chosen = []
            if evidence is not None:
                try:
                    found = await asyncio.wait_for(evidence, 8)
                except Exception as exc:
                    self.record.error("evidence", exc)
                    found = []
                chosen = verdict.choose(found, self.record.longest_pause(), lines, self.record.data["reply_delays"])
            text = verdict.verdict_text(self.record.data["designation"], chosen)
            clips = await self._voice(text)
            if clips is None:                                    # ElevenLabs failed: a verdict of saved sentences
                chosen = self._saved_evidence(chosen) if with_evidence else []
                text = verdict.verdict_text(None, chosen)
            self.record.set(with_evidence=with_evidence, evidence=chosen, verdict=text)
            if clips is None:
                await self._say(text, tell_model=False)
            else:
                await self._play(text, clips, tell_model=False)
            self.body.face_exit()

        def _saved_evidence(self, chosen):
            """The chosen traits Reachy can name in saved sentences ("Attachment."), else Effort."""
            saved = []
            for item in chosen:
                name = flow.split_sentences(verdict.item_line(item))[0]
                if voice.is_cached(name, voice_name):
                    saved.append({**item, "line": name})
            return saved or [verdict.EFFORT]

        def _saved_question(self):
            """A bank question saved in Reachy's voice and not yet asked in this visit, taking
            A, B and C in turn; None if there is none."""
            said = " ".join(t["text"] for t in self.record.data["transcript"] if t["speaker"] == "Reachy")
            bank = [q for q in questions.QUESTIONS.values() if q["kind"] in "ABC"]
            asked = {q["kind"] for q in bank if q["text"] in said}
            left = sorted((q for q in bank if q["text"] not in said and voice.is_cached(q["text"], voice_name)),
                          key=lambda q: (q["kind"] in asked, q["kind"]))
            if not left:
                return None
            lead = flow.NEXT_QUESTION if voice.is_cached(flow.NEXT_QUESTION, voice_name) else ""
            return f"{lead} {left[0]['text']}".strip()

        async def _find_evidence(self, lines):
            """Evidence from this session's model (one extra reply), else DeepSeek, else none."""
            if not lines:
                return []
            if self.connection is not None:
                self._evidence = asyncio.get_running_loop().create_future()
                try:
                    await self._safe_response_create(response={
                        "conversation": "none", "output_modalities": ["text"],
                        "instructions": verdict.EVIDENCE_PROMPT})
                    raw = await asyncio.wait_for(self._evidence, 4)
                    self.record.event("evidence_reply", text=raw)      # kept to see why one was rejected
                    found = verdict.parse_evidence(raw, lines)
                    if found:
                        self.record.set(evidence_source="reachy model")
                        return found
                except Exception as exc:
                    self.record.error("evidence_reachy", exc)
            if key("OPENROUTER_API_KEY"):
                try:
                    found = await verdict.deepseek_evidence(self.record.data["transcript"], timeout=5)
                    self.record.set(evidence_source="deepseek")
                    return found
                except Exception as exc:
                    self.record.error("evidence_deepseek", exc)
            return []

        # --- speaking and listening ----------------------------------------------
        async def _voice(self, text):
            """Reachy's voice for a line (cache or ElevenLabs); None if it failed."""
            try:
                return await voice.utterance(text, voice_name)
            except Exception as exc:
                log.warning("Voice failed (%s); saved sentences only for: %s", exc, text)
                self.record.error("voice", exc)
                return None

        async def _say(self, text, tell_model=True):
            """Speak a line; if ElevenLabs fails, only its saved sentences ("Recorded. Prove to me...")."""
            text = text.strip()
            clips = await self._voice(text) if text else None
            if clips is None and text:
                text = " ".join(s for s in flow.split_sentences(text) if voice.is_cached(s, voice_name))
                clips = await self._voice(text) if text else None
            if clips is not None:
                await self._play(text, clips, tell_model)

        async def _play(self, text, clips, tell_model=True):
            """Speak in Reachy's voice. The microphone stays closed until the line has been heard."""
            self._speaking = True
            try:
                if tell_model:
                    await self._tell("assistant", text)
                self.record.turn("Reachy", text)
                start = time.monotonic()
                self.body.speak(clips, text, start, grave=self.phase == "verdict")
                for pcm, gap in clips:
                    await self.output_queue.put_voice(pcm)
                    if gap:
                        await self.output_queue.put_voice(np.zeros(int(RATE * gap), dtype=np.int16))
                heard_by = start + voice.seconds(clips)
                while time.monotonic() < heard_by + 3:
                    playing = self.paced_playback and (
                        self.playback_pending_frames > 0 or self.playback_until > time.monotonic())
                    if not playing and (self.paced_playback or time.monotonic() >= heard_by):
                        break
                    await asyncio.sleep(0.05)
            finally:
                self._speaking = False
                now = time.monotonic()
                self._mic_open_at = now + flow.MIC_REOPEN
                self._turn_since = now if self.phase in LISTENING else None
                self._asked = flow.expects_answer(text)
                self._answering = self._pause_noted = False
                self._voice_at = None

        async def _silence(self):
            """Silence Reachy at once: drop its queued voice and whatever the speaker still holds."""
            self.body.hush()
            if self._clear_queue is not None:              # set by the app's audio loop
                with suppress(Exception):
                    await self._clear_queue()

        async def _tell(self, role, text):
            """Add a line to the model's context: what Reachy said, or a private note."""
            if self.connection is None:
                return
            try:
                await self.connection.conversation.item.create(item=backend.message_item(role, text))
            except Exception as exc:
                self.record.error("backend_context", exc)

        async def _request_reply(self):
            """Ask the model for its next line; returns when it was asked, or None.

            Out of band: a reply joins the conversation only once it is spoken, so one
            that is dropped never makes the model think it was said.
            """
            if self.connection is None:
                return None
            self._replies_due += 1
            await self._safe_response_create(response={"conversation": "none", "output_modalities": ["text"]})
            return time.monotonic()

        async def receive(self, frame):
            """Microphone: the escorts' phrase while dormant; the candidate only between Reachy's lines."""
            if self.phase == "dormant" and self._listener is not None:
                rate, samples = frame
                if samples.ndim == 2:                             # channels: keep the first
                    samples = (samples.T if samples.shape[1] > samples.shape[0] else samples)[:, 0]
                self._listener.feed(audio_to_int16(samples), rate)
            elif self.phase in LISTENING and not self._speaking and time.monotonic() >= self._mic_open_at:
                await super().receive(frame)
                if self._local_speech and self.phase in LISTENING:
                    now = time.monotonic()
                    self._note_pause(now, LOCAL_VAD_LAG)
                    self._voice_at = now

        # --- the backstage panel (panel.py calls these from its own thread) -------
        def panel_status(self):
            data = self.record.data if self.record is not None and self.phase != "dormant" else {}
            return {"phase": self.phase, "style": self.style, "visit_style": data.get("style"),
                    "evidence": self.evidence, "faces": self.faces,
                    "designation": data.get("designation"),
                    "called_by": data.get("called_by"),
                    "seconds": round(time.monotonic() - self.record.started) if data else None,
                    "transcript": list(data.get("transcript", []))[-14:],
                    "phrase": flow.WAKE_PHRASE if self._listener is not None else None,
                    "can_end": self.phase in ENDABLE and self._stop is None,
                    "can_cancel": self.phase in CANCELLABLE,
                    "saved_voice_only": not voice.available()}

        def panel_action(self, action):
            """"start" a visit now; "end" it (Reachy finishes its line, then the verdict);
            "cancel" it (Reachy falls silent at once; no verdict). Cancel overrides end."""
            if action == "start":
                if self.phase != "dormant":
                    raise ValueError("Reachy is busy with a visit.")
                self._called = "panel"
            elif action == "end":
                if self.phase not in ENDABLE:
                    raise ValueError("There is no conversation to end (the verdict has begun).")
                self._stop = self._stop or "ended"
            elif action == "cancel":
                task = self._assessment
                if task is None or self.phase not in CANCELLABLE:
                    raise ValueError("There is no visit to cancel.")
                task.get_loop().call_soon_threadsafe(task.cancel)   # the panel runs on its own thread
            else:
                raise ValueError(f"Unknown action: {action}.")
            log.info("Panel: %s.", action)
            return self.phase

        def panel_style(self, name):
            """The style of the next conversation; a conversation already under way keeps its own."""
            if name not in styles.STYLES:
                raise ValueError(f"Unknown style: {name}.")
            self.style = name
            log.info("Panel: style %s from the next conversation.", name)
            return name

        def panel_evidence(self, state):
            """"on": the next verdict names the traits and quotes the candidate; "off": it does not."""
            if state not in ("on", "off"):
                raise ValueError(f"Evidence is on or off, not {state}.")
            self.evidence = state == "on"
            log.info("Panel: evidence %s from the next verdict.", state)
            return state

        def panel_faces(self, state):
            """"on": a face wakes Reachy and the circle must be empty before the next one; "off" (a
            room too dark for faces): only the escorts' phrase and Start wake it. Applies at once."""
            if state not in ("on", "off"):
                raise ValueError(f"Faces are on or off, not {state}.")
            self.faces = state == "on"
            log.info("Panel: faces %s.", state)
            return state

        def _note_pause(self, now, lag):
            """The first sound after Reachy's question: record how long they took to start."""
            if (self.phase == "conversation" and self.record and self._asked and not self._pause_noted
                    and self._turn_since is not None):
                self._pause_noted = True
                pause = now - self._turn_since - lag
                self.record.pause(max(0.0, pause), after=self.record.data["transcript"][-1]["text"])

        def _emit_transcript(self, role, text, final=True):
            if role == "user" and final and text.strip() and self.record is not None:
                self.record.turn("Candidate", text.strip())
                self._events.put_nowait(("user", text.strip()))

        def _on_event(self, event):
            kind, now = event.type, time.monotonic()
            if kind == "input_audio_buffer.speech_started":
                self._note_pause(now, VAD_LAG)           # if the computer's own detection missed it
                self._heard_at, self._turn_since, self._answering = now, None, True
                self.body.heard()                        # Reachy leans in
            elif kind == "input_audio_buffer.speech_stopped":
                self._quiet_since = self._turn_since = now
                self.body.quiet()
                self._untranscribed[getattr(event, "item_id", None) or now] = now
            elif kind in ("conversation.item.input_audio_transcription.completed",
                          "conversation.item.input_audio_transcription.failed"):
                item = getattr(event, "item_id", None)
                if item not in self._untranscribed and self._untranscribed:
                    item = min(self._untranscribed, key=self._untranscribed.get)
                self._untranscribed.pop(item, None)
            elif kind in ("response.output_text.done", "response.output_audio_transcript.done"):
                response_id = getattr(event, "response_id", None)
                if response_id in self._replies_seen:
                    return
                self._replies_seen.add(response_id)
                text = getattr(event, "text", None) or getattr(event, "transcript", None) or ""
                if self._replies_due:                    # replies come back in the order they were asked
                    self._replies_due -= 1
                    if self.phase == "conversation":
                        self._events.put_nowait(("reply", text))
                elif self._evidence is not None and not self._evidence.done():
                    self._evidence.set_result(text)
            elif kind == "error" and self.record is not None:
                code = str(getattr(getattr(event, "error", None), "code", "") or "backend_error")[:80]
                if code not in {"input_audio_buffer_commit_empty", "conversation_already_has_active_response"}:
                    self.record.event("backend_error", code=code)

        # --- the backend session ---------------------------------------------------
        async def _open_session(self):
            try:
                self.client = await self._build_realtime_client()
                self._connected_event.clear()
                self._session = asyncio.create_task(self._run_session(), name="sovereign-session")
                await asyncio.wait_for(self._connected_event.wait(), 10)
                return True
            except Exception as exc:
                log.error("Backend unavailable (%s): judging this candidate without conversation.", exc)
                self.record.error("backend", exc)
                return False

        async def _run_session(self):
            try:
                await self._run_realtime_session()
            except Exception as exc:                     # a cancellation is not an Exception: it passes through
                log.warning("Backend session ended: %s", exc)
                if self.record is not None:
                    self.record.error("session", exc)

        async def _close_session(self):
            if self.connection is not None:
                with suppress(Exception):
                    await self.connection.close()
            if self._session is not None:
                try:
                    await asyncio.wait_for(self._session, 5)
                except Exception:
                    self._session.cancel()
                self._session = None
            self.connection = None

    realtime.HuggingFaceRealtimeHandler = SovereignHandler
    return SovereignHandler
