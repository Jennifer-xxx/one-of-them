"""Rehearsal without the robot: the show's model, persona, questions and verdict, on a realistic clock.

    ./run.sh rehearse.py                       you are the candidate: type your answers (empty line = silence)
    ./run.sh rehearse.py --answers file.txt    the answers from a file, one per line (# lines are ignored)
    ./run.sh rehearse.py --visitor shy         a simulated visitor answers (DeepSeek plays them)
    ./run.sh rehearse.py --visitor all         every simulated visitor once, then a timing table
    ./run.sh rehearse.py --deepseek            DeepSeek instead of the Reachy backend
    ./run.sh rehearse.py --style loose         how the conversation is steered (styles.py); "all" runs each
    ./run.sh rehearse.py --evidence            the verdict names traits and quotes the candidate

Nothing is spoken (no robot, no ElevenLabs credits). The clock counts what takes time
in the room: Reachy's lines at the length of their cached voice, the candidate thinking
and speaking, and the delays of hearing, the model and the voice. So the cutoff falls
where it would, and the total is how long a visit takes. Runs are saved in records/rehearsal/.
"""
import argparse
import asyncio
import random
import re
import sys
import time

import backend
import flow
import questions
import styles
import verdict
import visitors
import voice
from keys import key
from record import Record, recent_question_ids

FOLDER = backend.HERE / "records" / "rehearsal"
HEARD = 1.1          # the backend notices the end of speech (0.5 s) and transcribes it
VOICE_DELAY = 0.75   # ElevenLabs, for a line with sentences not in the cache
MODEL_DELAY = 0.6    # the Reachy backend's reply time; stands in for DeepSeek's (slower) one
TYPED_THINK = 1.5    # a typed answer: seconds a person would take before speaking
SPACING = 150        # seconds between sessions on the Reachy backend, which cools down on bursts


class DeepSeekSession:
    """The same conversation through DeepSeek (OpenRouter), if the Reachy backend is unavailable."""

    def __init__(self, instructions_text):
        self.messages = [{"role": "system", "content": instructions_text}]

    async def __aenter__(self):
        if not key("OPENROUTER_API_KEY"):
            raise RuntimeError("Set OPENROUTER_API_KEY in .env to rehearse with DeepSeek.")
        return self

    async def __aexit__(self, *exc):
        return None

    async def add(self, role, text):
        self.messages.append({"role": role, "content": text})

    async def reply(self, **_):
        """The next line; like the show, it joins the conversation only once it is spoken (add)."""
        return await verdict.deepseek({"messages": self.messages, "temperature": 0.7, "max_tokens": 200}, timeout=30)


class Keyboard:
    """The candidate at the keyboard, or answers read from a file."""

    def __init__(self, answers=None):
        self.answers, self.echo = answers, answers is not None

    async def answer(self, heard):
        if self.answers is not None:
            return (TYPED_THINK, self.answers.pop(0)) if self.answers else (None, None)
        try:
            return TYPED_THINK, input("\n         YOU     ").strip()
        except EOFError:
            return None, None

    def seconds(self, text):
        return visitors.speaking_seconds(text)


class Rehearsal:
    def __init__(self, chat, candidate, model_delay=None, style="strict", seed=None, evidence=False):
        self.chat, self.candidate, self.style = chat, candidate, style
        self.evidence = evidence            # the verdict names traits and quotes, as in the show with --evidence
        self.seed = seed                    # the same questions for every run with this seed (comparisons)
        self.model_delay = model_delay      # None: the real reply time counts
        self.clock = 0.0                    # simulated seconds since the candidate stepped into the circle
        self.ended = None                   # when the candidate last stopped speaking
        self.record = Record(FOLDER, kind="rehearsal")
        self.heard, self.last = [], ""
        self.first_answer, self.answers = None, 0
        self.pause = None                   # how long they took to begin their last answer

    def show(self, who, text):
        print(f"\n  {minutes(self.clock)}  {who:6s}  {text}")

    async def say(self, text, tell=True, delay=0.0, reply=False):
        """Reachy speaks after `delay` (model, voice), and never before the candidate has finished."""
        if not voice.is_cached(text):
            delay += VOICE_DELAY
        start = self.clock + delay
        if self.ended is not None:
            start = max(start, self.ended + 0.5 + flow.END_OF_TURN)
            if reply:
                self.record.reply_delay(start - self.ended)
        self.clock, self.ended = start, None
        self.show("REACHY", text)
        self.clock += voice.estimate_seconds(text) + 0.1 + flow.MIC_REOPEN
        self.record.turn("Reachy", text)
        self.heard.append(text)
        self.last = text
        if tell:
            await self.chat.add("assistant", text)

    async def listen(self, window, conversation=False):
        """The candidate's turn: their words, "" if silent for `window` seconds, None if input ended."""
        think, text = await self.candidate.answer(" ".join(self.heard))
        self.heard, self.pause = [], None
        if text is None:
            return None
        if not text or think >= window:
            self.clock += window
            return ""
        if conversation and flow.expects_answer(self.last):
            self.record.pause(think, after=self.last)
            self.pause = think
        self.clock += think
        if conversation:
            self.first_answer = self.first_answer or self.clock
            self.answers += 1
        words = re.sub(r"\s*\.\.\.\s*", " ", text).strip()       # a pause is silence, not words
        if self.candidate.echo:
            self.show("YOU", words)
        self.clock += self.candidate.seconds(text)
        self.ended = self.clock
        self.clock += HEARD
        self.record.turn("Candidate", words)
        return words

    async def run(self):
        woke = flow.WAKE_FACE                          # standing in the circle until Reachy wakes
        self.clock = woke + flow.FIRST_WORD            # then the head rises
        await self.say(flow.OPENING)
        designation = None
        for attempt in range(2):
            text = await self.listen(flow.DESIGNATION_WAIT)
            if text is None:
                break
            designation = flow.parse_designation(text) or flow.parse_designation(text, partial=True)
            if designation or attempt:
                break
            await self.say(flow.DESIGNATION_RETRY)
        picks = (questions.pick(rng=random.Random(self.seed)) if self.seed is not None
                 else questions.pick(recent_question_ids(FOLDER)))
        plan = styles.make(self.style, picks)
        self.record.set(style=self.style, designation=designation, questions=plan.ids())
        seconds = int(flow.conversation_seconds(woke, self.clock))
        await self.chat.add("system", flow.candidate_brief(designation, seconds, plan.brief()))
        await self.say(f"{flow.unit_confirmation(designation)} {flow.CHALLENGE}")
        deadline = self.clock + flow.conversation_seconds(woke, self.clock)

        # As in the room: after the cutoff the candidate's answer is the last word.
        while True:
            late = self.clock >= deadline
            if late and not flow.expects_answer(self.last):
                break
            text = await self.listen(flow.ANSWER_WINDOW if late else flow.SILENCE, conversation=True)
            if text is None or late:
                break
            if flow.wants_to_end(text):
                await self.say(flow.SUSPENDED, tell=False)
                return self.finish("suspended")
            if text:
                await self.chat.add("user", text)
            else:
                await self.say(flow.NO_RESPONSE)
            hesitation = verdict.hesitation(self.pause, self.record.data["reply_delays"])
            note = plan.note("answer" if text else "silence", deadline - self.clock, hesitation)
            if note:
                await self.chat.add("system", note)
            started = time.monotonic()
            raw = await self.chat.reply(conversation="none")
            delay = self.model_delay if self.model_delay is not None else time.monotonic() - started
            self.record.event("model_reply", text=raw)
            if self.clock + delay >= deadline:
                break                                  # the reply would come after the cutoff: it is dropped
            line = plan.complete(flow.clean_reply(raw))
            await self.say(line, delay=delay, reply=True)
            plan.spoken(line)
        await self.verdict(designation)
        return self.finish("complete")

    async def verdict(self, designation):
        await self.say(flow.CLOSING, tell=False)
        self.clock += flow.VERDICT_PAUSE
        await self.say(flow.ASSESSMENT_COMPLETE, tell=False)
        chosen = await self.find_evidence() if self.evidence else []
        text = verdict.verdict_text(designation, chosen)
        self.record.set(with_evidence=self.evidence, evidence=chosen, verdict=text)
        await self.say(text, tell=False)

    async def find_evidence(self):
        """As in the show: the model's evidence, else DeepSeek's, else local rules."""
        lines = self.record.candidate_lines()
        found, source = [], "local"
        try:
            if isinstance(self.chat, backend.TextSession) and lines:
                reply = await self.chat.reply(conversation="none", instructions=verdict.EVIDENCE_PROMPT)
                found, source = verdict.parse_evidence(reply, lines), "reachy model"
        except Exception as exc:
            print(f"  (Reachy model evidence failed: {exc})")
        if not found and lines and key("OPENROUTER_API_KEY"):
            try:
                found = await verdict.deepseek_evidence(self.record.data["transcript"], timeout=20)
                source = "deepseek"
            except Exception as exc:
                print(f"  (DeepSeek evidence failed: {exc})")
        self.record.set(evidence_source=source)
        return verdict.choose(found, self.record.longest_pause(), lines, self.record.data["reply_delays"])

    def finish(self, status):
        self.record.close(status)
        print(f"\n  [{status} · about {minutes(self.clock)} in the room · "
              f"evidence from {self.record.data.get('evidence_source', '-')} · saved records/rehearsal/{self.record.id}.json]")
        return dict(status=status, total=self.clock, first_answer=self.first_answer, answers=self.answers)


def minutes(seconds):
    """83.4 -> '1:23'; '-' when there is no time to show."""
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}" if seconds is not None else "-"


def table(results):
    print(f"\n  {'visitor':12s} {'style':7s} {'total':>6s} {'first answer':>13s} {'answers':>8s}  status")
    for (name, style), r in results:
        print(f"  {name:12s} {style:7s} {minutes(r['total']):>6s} {minutes(r['first_answer']):>13s} "
              f"{r['answers']:8d}  {r['status']}")


async def main(args):
    persona = backend.instructions()
    session = (lambda: DeepSeekSession(persona)) if args.deepseek else (lambda: backend.TextSession(persona))
    model_delay = MODEL_DELAY if args.deepseek else None
    if not args.visitor:
        if args.style == "all":
            sys.exit("--style all compares the styles on simulated visitors: add --visitor.")
        answers = None
        if args.answers:
            with open(args.answers, encoding="utf-8") as file:
                answers = [line.rstrip("\n") for line in file if not line.startswith("#")]
        async with session() as chat:
            await Rehearsal(chat, Keyboard(answers), model_delay, args.style, evidence=args.evidence).run()
        return
    names = list(visitors.PEOPLE) if args.visitor == "all" else [args.visitor]
    chosen = list(styles.STYLES) if args.style == "all" else [args.style]
    results = []
    for i, (name, style) in enumerate((name, style) for name in names for style in chosen):
        if i and not args.deepseek:
            print(f"\n  (waiting {SPACING} s: the Reachy backend cools down when sessions come too fast)")
            await asyncio.sleep(SPACING)
        print(f"\n===== visitor: {name} · style: {style}")
        async with session() as chat:
            seed = name if len(chosen) > 1 else None        # comparing styles: the same questions for each
            rehearsal = Rehearsal(chat, visitors.Visitor(name), model_delay, style, seed, evidence=args.evidence)
            results.append(((name, style), await rehearsal.run()))
    if len(results) > 1:
        table(results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--answers", help="file with one answer per line (# lines are ignored)")
    parser.add_argument("--visitor", choices=[*visitors.PEOPLE, "all"], help="a simulated visitor answers")
    parser.add_argument("--deepseek", action="store_true", help="use DeepSeek instead of the Reachy backend")
    parser.add_argument("--style", choices=[*styles.STYLES, "all"], default="strict", help="how the conversation is steered")
    parser.add_argument("--evidence", action="store_true", help="the verdict names traits and quotes the candidate")
    try:
        asyncio.run(main(parser.parse_args()))
    except KeyboardInterrupt:
        sys.exit(130)
