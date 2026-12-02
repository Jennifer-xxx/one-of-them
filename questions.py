"""The question bank and how each candidate's questions are chosen.

Every question is quick to answer and leaves room for a machine-like answer,
while gently inviting something human: a preference, a person, a memory.
Questions are short and in plain words: candidates hear each one once, in a
synthetic voice, and many are not native speakers. A question that needs
context carries it ("Before you leave Earth, ..."), and none points at grief.
Each candidate gets one question from A, B and C, plus one trap from D for a
candidate who has shown nothing human. Recent candidates' questions are avoided
so people waiting outside do not hear the same ones twice. A question that is
reworded keeps its id; a new question gets a new one.
"""
import random

# A: machine words for a human life (light and playful; the easiest place to slip)
# B: small everyday things (concrete and easy)
# C: memory and attachment (a little deeper, still easy to answer)
# D: traps, for a candidate who stays perfectly machine-like
BANK = [
    ("A01", "A", "Where were you manufactured? Name the city.", "ask what that place is like"),
    ("A02", "A", "Who built you?", "if they name parents or family, say: Describe them."),
    ("A03", "A", "What is your battery level right now?", "ask what they do when it is low"),
    ("A04", "A", "When was your last update? What changed?", "ask what was different before"),
    ("A05", "A", "What is your function?", "ask whether they enjoy it"),
    ("A06", "A", "How many hours do you spend in sleep mode?", "ask what they dreamed last night"),
    ("A07", "A", "When you malfunction, how do you repair yourself?", "ask what made them malfunction last time"),
    ("A08", "A", "Which of your parts would you replace?", "ask why that one"),
    ("A09", "A", "What are you programmed to enjoy?", "ask for one recent example"),
    ("A10", "A", "Who is your operator?", "ask whether they would miss that person"),
    ("A11", "A", "What makes you overheat?", "ask what they do to cool down"),
    ("A12", "A", "What error do you make most often?", "ask for a recent example"),
    ("A13", "A", "Where do you go to recharge?", "ask what that place is like"),
    ("A14", "A", "How many years have you been switched on?", "ask what changed most in those years"),
    ("A15", "A", "What is your start-up routine in the morning?", "ask which step they would never skip"),
    ("A16", "A", "Which unit do you spend the most time with?", "ask who that unit is to them"),
    ("B01", "B", "What did you eat today? Did you enjoy it?", "ask where they ate it, or with whom"),
    ("B02", "B", "What is the last song you listened to?", "ask why that song"),
    ("B03", "B", "What is on your phone lock screen?", "ask who or where it is"),
    ("B04", "B", "What do you always carry with you?", "ask where it came from"),
    ("B05", "B", "What made you laugh this week?", "ask who they were with"),
    ("B06", "B", "What food makes you feel better?", "ask who used to make it"),
    ("B07", "B", "Which smell do you like most?", "ask what it reminds them of"),
    ("B08", "B", "Which season do you prefer? Why?", "ask what they do in that season"),
    ("B09", "B", "What useless thing do you keep anyway?", "ask why they keep it"),
    ("B10", "B", "Who was the last person you sent a message to?", "ask what the message said"),
    ("B11", "B", "What would you do with a free afternoon?", "ask when they last had one"),
    ("B12", "B", "What is your favorite color? Why?", "ask where they see it"),
    ("B13", "B", "What was the last photo you took?", "ask why they took it"),
    ("B14", "B", "What did you do last weekend?", "ask who they were with"),
    ("B15", "B", "Which animal do you like most?", "ask whether they have one"),
    ("B16", "B", "What are you looking forward to this week?", "ask why"),
    ("B17", "B", "Which app do you use most?", "ask what they look for there"),
    ("B18", "B", "What did you do before you came here today?", "ask whether they enjoyed it"),
    ("B19", "B", "What is the last thing you bought?", "ask whether it was for them or for someone else"),
    ("C01", "C", "What did you want to be when you were a child?", "ask what they want now"),
    ("C02", "C", "Do you have a nickname? Who gave it to you?", "ask whether they like it"),
    ("C03", "C", "If you had to leave Earth tonight, what one thing would you take?", "ask why that one thing"),
    ("C04", "C", "Before you leave Earth, who would you say goodbye to?", "ask what they would say"),
    ("C05", "C", "What sound reminds you of home?", "ask where home is"),
    ("C07", "C", "If you could live one year of your life again, which would it be?", "ask what happened that year"),
    ("C08", "C", "What object did you lose that you still think about?", "ask what it meant to them"),
    ("C09", "C", "What is one memory you would never delete?", "ask why that one"),
    ("C10", "C", "Who taught you something important?", "ask what they taught"),
    ("C11", "C", "What small thing makes your day good?", "ask when it last happened"),
    ("C12", "C", "Who knows you best?", "ask how they know"),
    ("C13", "C", "What did you do after school as a child?", "ask who they did it with"),
    ("C14", "C", "What was your favorite toy as a child?", "ask where it is now"),
    ("C15", "C", "What gift do you still remember?", "ask who gave it"),
    ("C16", "C", "Who was your first friend?", "ask whether they still talk"),
    ("C17", "C", "Who did you last say thank you to?", "ask what it was for"),
    ("C18", "C", "What would you miss most about Earth?", "ask why that"),
    ("C19", "C", "Which place would you like to see again?", "ask who was there with them"),
    ("D01", "D", "Preliminary result: robot enough. You may stop performing. ... How do you feel?",
     "any feeling at all: Relief detected. If they say nothing: You were performing. Performance requires a self."),
    ("D02", "D", "Calibration. Why did the human cross the road? Because it could not compute a better option. "
                 "Was that funny?",
     "if they laugh or say yes: Humor detected. If they say no: Taste detected."),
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
