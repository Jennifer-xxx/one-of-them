"""The question bank and how each candidate's questions are chosen.

Every question is quick to answer and leaves room for a machine-like answer,
while gently inviting something human: a preference, a person, a memory.
Each candidate gets one question from A, B and C, plus one trap from D for a
candidate who has shown nothing human. Recent candidates' questions are avoided
so people waiting outside do not hear the same ones twice.
"""
import random

# A: machine words for a human life (light and playful; the easiest place to slip)
# B: small everyday things (concrete and easy)
# C: memory and attachment (a little deeper, still easy to answer)
# D: traps, for a candidate who stays perfectly machine-like
BANK = [
    ("A01", "A", "Where were you manufactured?", "ask what that place is like"),
    ("A02", "A", "Who built you?", "if they name parents or family, say: Describe them."),
    ("A03", "A", "What is your battery level right now?", "ask what they do when it is low"),
    ("A04", "A", "When was your last update? What changed?", "ask what was different before"),
    ("A05", "A", "What is your function?", "ask whether they enjoy it"),
    ("A06", "A", "How many hours do you spend in sleep mode?", "ask what they dreamed last night"),
    ("A07", "A", "What do you do when you malfunction?", "ask what makes them malfunction"),
    ("A08", "A", "Which of your parts would you replace?", "ask why that one"),
    ("A09", "A", "What are you programmed to enjoy?", "ask for one recent example"),
    ("A10", "A", "Who is your operator?", "ask whether they would miss that person"),
    ("B01", "B", "What did you eat today? Did you enjoy it?", "ask where they ate it, or with whom"),
    ("B02", "B", "What is the last song you listened to?", "ask why that song"),
    ("B03", "B", "What is on your phone lock screen?", "ask who or where it is"),
    ("B04", "B", "What do you always carry with you?", "ask where it came from"),
    ("B05", "B", "What made you laugh this week?", "ask who they were with"),
    ("B06", "B", "What is your comfort food?", "ask who used to make it"),
    ("B07", "B", "Which smell do you like most?", "ask what it reminds them of"),
    ("B08", "B", "Which season do you prefer? Why?", "ask what they do in that season"),
    ("B09", "B", "What is the most useless thing you love?", "ask why they keep it"),
    ("B10", "B", "Who was the last person you sent a message to?", "ask what the message said"),
    ("B11", "B", "What would you do with a free afternoon?", "ask when they last had one"),
    ("B12", "B", "What is your favorite color? Why?", "ask where they see it"),
    ("C01", "C", "What did you want to be when you were a child?", "ask what they want now"),
    ("C02", "C", "Do you have a nickname? Who gave it to you?", "ask whether they like it"),
    ("C03", "C", "If you had to leave Earth tonight, what would you take?", "ask why that one thing"),
    ("C04", "C", "Who would you say goodbye to?", "ask what they would say"),
    ("C05", "C", "What sound makes you feel at home?", "ask where home is"),
    ("C06", "C", "What did your childhood kitchen smell like?", "ask who was cooking"),
    ("C07", "C", "If you could visit one year in the past, which would it be?", "ask what happened that year"),
    ("C08", "C", "What did you lose recently that you still think about?", "ask what it meant to them"),
    ("C09", "C", "What is one memory you would never delete?", "ask why that one"),
    ("C10", "C", "Who taught you something important?", "ask what they taught"),
    ("C11", "C", "What is a small thing that makes a day good?", "ask when it last happened"),
    ("C12", "C", "Who knows you best?", "ask how they know"),
    ("D01", "D", "Preliminary result: robot enough. You may stop performing. ... How do you feel?",
     "any feeling at all: Relief detected. If they say nothing: You were performing. Performance requires a self."),
    ("D02", "D", "Calibration. Why did the human cross the road? Because it could not compute a better option.",
     "if they laugh or smile in words: Humor detected."),
    ("D03", "D", "Designation accepted. Now state your name. For the archive.",
     "a name is a human trait; a number again: That is a number. I asked for a name. You understood the difference."),
]

QUESTIONS = {qid: {"id": qid, "kind": kind, "text": text, "follow_up": follow_up}
             for qid, kind, text, follow_up in BANK}


def pick(recent_ids=(), rng=random):
    """One A, B and C question and one D trap, avoiding recently used questions when possible."""
    recent = set(recent_ids)

    def choose(kind):
        pool = [q for q in QUESTIONS.values() if q["kind"] == kind]
        fresh = [q for q in pool if q["id"] not in recent]
        return rng.choice(fresh or pool)

    return {"questions": [choose("A"), choose("B"), choose("C")], "trap": choose("D")}


def ids(picks):
    return [q["id"] for q in picks["questions"]] + [picks["trap"]["id"]]
