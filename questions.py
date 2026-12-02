"""The question bank and how each candidate's questions are chosen.

Every question is quick to answer and leaves room for a machine-like answer,
while gently inviting something human: a preference, a person, a memory.
Questions are short and in plain words: candidates hear each one once, in a
synthetic voice, and many are not native speakers. A question that needs
context carries it ("Before you leave Earth, ..."), and none points at grief.
Many questions mirror the stars of the VR sky that follows, where each star
holds a question and the answer of someone banished before: a candidate may
find their own question there. C, the last question before the VR, mostly
mirrors a star or the leaving itself.
Each candidate gets one question from A, B and C, on three different themes,
plus one trap from D for a candidate who has shown nothing human. Recent
candidates' questions are avoided so people waiting outside do not hear the
same ones twice. A question that is reworded keeps its id; a new question gets
a new one.
"""
import random

# Themes of the stars in the VR sky, most common first, then themes of our own (D questions are "trap").
THEMES = ("food", "sleep", "joys", "senses", "music", "laughter", "pride", "relive", "travel", "people",
          "body", "home", "things", "childhood", "phone", "everyday")

# A: machine words for a human life (light and playful; the easiest place to slip)
# B: small everyday things (concrete and easy)
# C: memory and attachment, or leaving Earth (a little deeper, still easy to answer)
# D: traps, for a candidate who stays perfectly machine-like
BANK = [
    ("A01", "A", "home", "Where were you manufactured? Name the city.", "ask what that place is like"),
    ("A02", "A", "people", "Who built you?", "if they name parents or family, say: Describe them."),
    ("A03", "A", "body", "What is your battery level right now?", "ask what they do when it is low"),
    ("A04", "A", "body", "When was your last update? What changed?", "ask what was different before"),
    ("A05", "A", "body", "What is your function?", "ask whether they enjoy it"),
    ("A06", "A", "sleep", "How many hours do you spend in sleep mode?", "ask what they dreamed last night"),
    ("A07", "A", "body", "When you malfunction, how do you repair yourself?", "ask what made them malfunction last time"),
    ("A08", "A", "body", "Which of your parts would you replace?", "ask why that one"),
    ("A09", "A", "joys", "What are you programmed to enjoy?", "ask for one recent example"),
    ("A10", "A", "people", "Who is your operator?", "ask whether they would miss that person"),
    ("A11", "A", "body", "What makes you overheat?", "ask what they do to cool down"),
    ("A12", "A", "body", "What error do you make most often?", "ask for a recent example"),
    ("A13", "A", "joys", "Where do you go to recharge?", "ask what that place is like"),
    ("A14", "A", "body", "How many years have you been switched on?", "ask what changed most in those years"),
    ("A15", "A", "everyday", "What is your start-up routine in the morning?", "ask which step they would never skip"),
    ("A16", "A", "people", "Which unit do you spend the most time with?", "ask who that unit is to them"),
    ("A17", "A", "music", "Which audio file do you play on repeat?", "ask where they first heard it"),
    ("B01", "B", "food", "What did you eat today? Did you enjoy it?", "ask where they ate it, or with whom"),
    ("B02", "B", "music", "What is the last song you listened to?", "ask why that song"),
    ("B03", "B", "phone", "What is on your phone lock screen?", "ask who or where it is"),
    ("B04", "B", "things", "What do you always carry with you?", "ask where it came from"),
    ("B05", "B", "laughter", "What made you laugh this week?", "ask who they were with"),
    ("B06", "B", "food", "What food makes you feel better?", "ask who used to make it"),
    ("B07", "B", "senses", "Which smell do you like most?", "ask what it reminds them of"),
    ("B08", "B", "everyday", "Which season do you prefer? Why?", "ask what they do in that season"),
    ("B09", "B", "things", "What useless thing do you keep anyway?", "ask why they keep it"),
    ("B10", "B", "people", "Who was the last person you sent a message to?", "ask what the message said"),
    ("B11", "B", "joys", "What would you do with a free afternoon?", "ask when they last had one"),
    ("B12", "B", "everyday", "What is your favorite color? Why?", "ask where they see it"),
    ("B13", "B", "phone", "What was the last photo you took?", "ask why they took it"),
    ("B14", "B", "everyday", "What did you do last weekend?", "ask who they were with"),
    ("B15", "B", "joys", "Which animal do you like most?", "ask whether they have one"),
    ("B16", "B", "everyday", "What are you looking forward to this week?", "ask why"),
    ("B17", "B", "phone", "Which app do you use most?", "ask what they look for there"),
    ("B18", "B", "everyday", "What did you do before you came here today?", "ask whether they enjoyed it"),
    ("B19", "B", "things", "What is the last thing you bought?", "ask whether they are happy with it"),
    ("B20", "B", "food", "What is your favorite ice cream flavor?", "ask when they last had it"),
    ("B21", "B", "phone", "What was the last thing you searched for online?", "ask why they needed it"),
    ("B22", "B", "things", "What is in your pocket or bag right now?", "ask why they carry it"),
    ("B23", "B", "sleep", "Where is the strangest place you have fallen asleep?", "ask what woke them up"),
    ("B24", "B", "food", "What is your favorite breakfast?", "ask who makes it"),
    ("C01", "C", "childhood", "What did you want to be when you were a child?", "ask what they want now"),
    ("C02", "C", "people", "Do you have a nickname? Who gave it to you?", "ask whether they like it"),
    ("C03", "C", "things", "If you had to leave Earth tonight, what one thing would you take?", "ask why that one thing"),
    ("C04", "C", "people", "Before you leave Earth, who would you say goodbye to?", "ask what they would say"),
    ("C05", "C", "senses", "What sound reminds you of home?", "ask where home is"),
    ("C07", "C", "relive", "If you could live one day of your life again, which day would it be?",
     "ask what happened that day"),
    ("C08", "C", "things", "What object did you lose that you still think about?", "ask what it meant to them"),
    ("C09", "C", "relive", "What is one memory you would never delete?", "ask why that one"),
    ("C10", "C", "people", "Who taught you something important?", "ask what they taught"),
    ("C11", "C", "joys", "What small, everyday thing always makes you smile?", "ask when it last happened"),
    ("C13", "C", "childhood", "What did you do after school as a child?", "ask who they did it with"),
    ("C14", "C", "childhood", "What was your favorite toy as a child?", "ask where it is now"),
    ("C16", "C", "childhood", "Who was your first friend?", "ask whether they still talk"),
    ("C18", "C", "home", "What would you miss most about Earth?", "ask why that"),
    ("C19", "C", "travel", "Which place would you like to see again?", "ask who was there with them"),
    ("C20", "C", "pride", "What is something you are proud of?", "ask who they told first"),
    ("C21", "C", "people", "If you could have dinner with anyone, who would it be?", "ask what they would talk about"),
    ("C22", "C", "senses", "What smell reminds you of your childhood?", "ask where they smelled it"),
    ("C23", "C", "travel", "If you could go anywhere for one day, where would you go?", "ask who they would take"),
    ("D01", "D", "trap", "Preliminary result: robot enough. You may stop performing. ... How do you feel?",
     "any feeling at all: Relief detected. If they say nothing: You were performing. Performance requires a self."),
    ("D02", "D", "trap", "I will now tell a joke. Why was the computer cold? It left its Windows open. Was that funny?",
     "if they laugh or say yes: Humor detected. If they say no: Taste detected."),
    ("D03", "D", "trap", "Designation accepted. Now state your name. For the archive.",
     "a name is a human trait; a number again: That is a number. I asked for a name. You understood the difference."),
]

QUESTIONS = {qid: {"id": qid, "kind": kind, "theme": theme, "text": text, "follow_up": follow_up}
             for qid, kind, theme, text, follow_up in BANK}


def pick(recent_ids=(), rng=random):
    """One A, B and C question on three different themes and one D trap, avoiding recently used
    questions when possible."""
    recent = set(recent_ids)

    def choose(kind, themes=()):
        pool = [q for q in QUESTIONS.values() if q["kind"] == kind and q["theme"] not in themes]
        fresh = [q for q in pool if q["id"] not in recent]
        return rng.choice(fresh or pool)

    a = choose("A")
    b = choose("B", {a["theme"]})
    c = choose("C", {a["theme"], b["theme"]})
    return {"questions": [a, b, c], "trap": choose("D")}


def ids(picks):
    return [q["id"] for q in picks["questions"]] + [picks["trap"]["id"]]
