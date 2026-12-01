"""How the conversation is steered. Three styles, to compare (run.py / rehearse.py --style):

  strict  Before each reply a private note names the next question: one each of A, B
          and C, a follow-up only when there is time for it, then the trap.
  loose   Like free, the model follows what the candidate says. It also holds their
          three questions from the bank, to use when they fit, and must reach the
          deepest before the end. A note comes only when there is something to say:
          once, that they were slow to begin; when time is short, the deep question.
  free    Persona only: the model asks its own questions. It is told only what
          happened (the candidate said nothing), never what to ask.

Every style has the same parts: ids() the bank questions it holds (for the record),
brief() once at the start, note() before each reply (None: no note), complete() for a
reply with nothing to answer, spoken() after Reachy has said a reply. The model's words are never changed, unless nothing
speakable is left or (strict, loose) it ended on a bare "Answer.".
"""
import re

import flow
import questions
from flow import EXCHANGE, FOLLOW_UPS, HEARD_SILENCE, HEARD_SOUND, NOTE

DIG = 3                  # loose: replies on one thread before it is nudged to move on
STYLES = ("strict", "loose", "free")


def make(style, picks):
    return {"strict": Strict, "loose": Loose, "free": Free}[style](picks)


class Strict:
    """Which of this candidate's questions comes next, named in a note before each reply.

    Every candidate gets one question of each kind; a follow-up only when there is
    still time to ask the rest before the cutoff (the challenge gets none). The trap
    comes last, if there is time.
    """

    def __init__(self, picks):
        self.picks = picks
        self.items = list(picks["questions"])    # not asked yet
        self.trap = picks["trap"]                 # after the questions, if there is time
        self.current = None                       # the question on the floor (None: the challenge)
        self.follow_ups = 0

    def ids(self):
        return questions.ids(self.picks)

    def brief(self):
        return "Before each of your replies, a private note tells you which question comes next. Follow it, in your own words."

    def note(self, heard="answer", seconds_left=None, hesitation=None):
        """The private note before a reply. heard: "answer", "silence" or "sound" ("um")."""
        left = float("inf") if seconds_left is None else seconds_left
        ask = self._ask_next()
        if heard == "silence":
            return NOTE + f"{HEARD_SILENCE} Do not comment on it; {ask or 'ask one short, simple question'}"
        if heard == "sound":
            return NOTE + f"{HEARD_SOUND} Ask your last question again, in simpler words."
        idea = f"idea: {self.current['follow_up']}, if it fits what they said" if self.current else "pick up a word they used"
        follow_up = f"a short follow-up that turns their answer toward something personal and concrete ({idea})"
        note = NOTE + "React to their answer in one or two short sentences, then end with one question: "
        if not ask:
            return note + follow_up + "."
        if self.current and self.follow_ups < FOLLOW_UPS and left >= EXCHANGE * len(self.items):
            return note + f"{follow_up}, or {ask}"
        return note + ask

    def complete(self, reply):
        """Only a reply with nothing to answer gets the next question: nothing speakable was
        left, or a bare "Answer.". Whatever else the model asks, in its own words, stays as it is.
        """
        if reply and not _BARE_ANSWER.search(reply):
            return reply
        statement = _BARE_ANSWER.sub("", reply).strip()
        if self.items:
            ask = f"Next question. {self.items[0]['text']}"
        else:
            ask = self.trap["text"] if self.trap else "Why?"
        return f"{statement} {ask}".strip()

    def spoken(self, reply):
        """Reachy said this reply: did it move on to the next question?"""
        said = flow.plain(reply)
        if _uses(self.trap, reply):
            self.current, self.follow_ups = self.trap, 0
            self.items, self.trap = [], None
        elif self.items and ("next question" in said or flow.plain(self.items[0]["text"]) in said):
            self.current, self.follow_ups = self.items.pop(0), 0
        else:
            self.follow_ups += 1                  # it stayed on the question: a follow-up

    def _ask_next(self):
        if self.items:
            return f'say "Next question." and ask: "{self.items[0]["text"]}"'
        if self.trap:
            return f'say, word for word: "{self.trap["text"]}"'
        return None


class Loose:
    """A conversation that follows the candidate, with the bank's questions to draw on.

    The deep (last) question must be reached before the end: when time is short and
    it has not come yet, a note reminds the model to bring it, in its own words. Once
    per candidate, a note also says they took longer than Reachy to begin answering
    (a fact it may state, never a verdict). No countdown: the model would read it out.
    """

    def __init__(self, picks):
        self.picks = picks
        self.questions = list(picks["questions"])
        self.deep = self.questions[-1]
        self.trap = picks["trap"]
        self.asked = []
        self.follow_ups = 0
        self.told_pause = False

    def ids(self):
        return questions.ids(self.picks)

    def brief(self):
        others = ", ".join(f'"{q["text"]}"' for q in self.questions[:-1])
        return ("Talk with them as a sharp interviewer would: follow what they actually say and pick up "
                "their own words. Stay on a thread while it reveals something; move on when they answer like a "
                f"machine. Questions from the assessment you may use when they fit, in your own words: {others}. "
                f'Before the end you must ask the deepest one: "{self.deep["text"]}" '
                f'If they stay perfectly machine-like, you may use this: "{self.trap["text"]}" '
                "A private note tells you when time is short.")

    def note(self, heard="answer", seconds_left=None, hesitation=None):
        left = float("inf") if seconds_left is None else seconds_left
        short = self.deep not in self.asked and left < 3 * EXCHANGE
        if heard == "sound":
            return NOTE + f"{HEARD_SOUND} Ask your last question again, in simpler words."
        parts = [HEARD_SILENCE + " Do not comment on it."] if heard == "silence" else []
        if hesitation and heard == "answer" and not self.told_pause:
            self.told_pause = True
            parts.append(f"They took {flow.number_words(hesitation)} seconds before they began to answer "
                         "(you may say so once, as a plain fact, never as a verdict).")
        if heard == "silence":
            parts.append(self._ask_next(short))
        elif short:
            parts.append(f'Time is short: react to what they said, then bring in your deepest question, in your '
                         f'own words and linked to their answer if you can: "{self.deep["text"]}"')
        elif self.follow_ups >= DIG:
            parts.append("You have stayed on this thread a while; move on when it fits.")
        return NOTE + " ".join(parts) if parts else None

    def complete(self, reply):
        if reply and not _BARE_ANSWER.search(reply):
            return reply
        statement = _BARE_ANSWER.sub("", reply).strip()
        left = [q for q in self.questions if q not in self.asked]
        ask = f"Next question. {(self.deep if self.deep in left else left[0])['text']}" if left else "Why?"
        return f"{statement} {ask}".strip()

    def _ask_next(self, deep_now=False):
        """After a silence: one concrete question, so the model is never left to improvise.
        The deep one comes last, or now if time is short."""
        left = [q for q in self.questions if q not in self.asked]
        others = [q for q in left if q is not self.deep]
        if left:
            question = self.deep if deep_now or not others else others[0]
            return f'Say "Next question." and ask: "{question["text"]}"'
        return "Ask one short, simple question."

    def spoken(self, reply):
        asked = [q for q in self.questions + [self.trap] if q not in self.asked and _uses(q, reply)]
        if asked:
            self.asked += asked
            self.follow_ups = 0
        else:
            self.follow_ups += 1


class Free:
    """Persona only: the model asks its own questions; the notes only report silence."""

    def __init__(self, picks=None):
        pass

    def ids(self):
        return []

    def brief(self):
        return "You choose your own questions."

    def note(self, heard="answer", seconds_left=None, hesitation=None):
        return {"silence": NOTE + HEARD_SILENCE, "sound": NOTE + HEARD_SOUND}.get(heard)

    def complete(self, reply):
        return reply or flow.CHALLENGE           # nothing speakable was left

    def spoken(self, reply):
        pass


_BARE_ANSWER = re.compile(r"(?:^|\s+)Answer\.$")     # asks for nothing in particular


def _uses(question, reply):
    """Reachy asked this question (its first sentence is in the reply)."""
    return bool(question) and flow.plain(flow.split_sentences(question["text"])[0]) in flow.plain(reply)
