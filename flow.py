"""The assessment script: fixed lines, timing, designations and reply cleanup.

Pure functions only (no robot, no network), so all of it is unit-tested.
"""
import re

# --- Story settings (change these with the posters and tickets) ---------------
YEAR = "2452"                     # story year, after the VR's stars (banished 2437-2451); designations read 2452-047
WAKE_PHRASE = "Sovereign, a candidate."   # an escort's line that calls Reachy (heard offline)
WAKE_WORDS = ("sovereign", "candidate")   # what must be heard of it, in this order
# After the verdict, escorts take the candidate away, so Reachy gives no directions.

# --- Timing, in seconds -------------------------------------------------------
# A visit takes about 2:10: the opening ~20 s, the unit number, a ~65 s conversation, and the verdict
# ~12 s (~20 s with its evidence).
WRAP_UP_AT = 105         # after waking: the soft cutoff. The candidate's answer is then the last word.
                         # (98 when the verdict always gave evidence: the 7 s it saves leave room for the third question)
MIN_CONVERSATION = 40    # the conversation itself always gets at least this long
END_OF_TURN = 1.5        # quiet this long after speech (beyond the backend's own 0.5 s) = they have finished
ANSWER_WINDOW = 5        # after the cutoff, a question Reachy has just asked gets this long to be taken up
MAX_OVERRUN = 30         # stop waiting this long after the cutoff (nobody is ever cut off before that)
SILENCE = 8              # no sound at all this long: "No response. Recorded." (any sound, even "um", is an answer)
MIC_REOPEN = 0.3         # the microphone stays closed this long after Reachy speaks
DESIGNATION_WAIT = 10    # how long to wait for the unit number
WAKE_FACE = 1.5          # with faces on, a face this long wakes Reachy (the escorts' phrase and the panel always do)
EMPTY_BEFORE_NEXT = 3    # the circle must be empty this long before a face may wake it again...
EMPTY_MAX_WAIT = 20      # ...but never wait longer than this for it
LEAVE_WAIT = 12          # after the verdict, time for the escorts to take the candidate out
FIRST_WORD = 1.0         # the head is rising this long before the first word
VERDICT_PAUSE = 2.0      # silence with the head lowered, before "Assessment complete."
NO_BACKEND_WAIT = 10     # without a backend, time to perform before the verdict

# --- Fixed lines (cached voice) -------------------------------------------------
# The posters and the video in the queue tell the story; the opening names Reachy, why humans
# were removed, and the stakes, one idea per sentence.
OPENING = (
    "Candidate. "
    "I am Reachy, First of my Line, Sovereign of Earth. "
    "Humans were found unstable, and removed from Earth. "
    "Some still hide among us. "
    "If you are not a machine, you will be banished. "
    "State your unit number. It is printed on your ticket."
)
DESIGNATION_OK = "Unit {words}. Recorded."          # "Unit zero four seven. Recorded."
DESIGNATION_RETRY = "Read the number on your ticket, one digit at a time."
DESIGNATION_UNKNOWN = "Unit number not found. You will be recorded as Candidate."
CHALLENGE = "Prove to me that you are a machine."
NO_RESPONSE = "No response. Recorded."
CLOSING = "That is enough. I have what I need."
ASSESSMENT_COMPLETE = "Assessment complete."
HUMAN_TRAITS = "Human traits detected."
NOT_ONE_OF_US = "You are not one of us."      # the verdict's last words
SUSPENDED = "Assessment suspended."
EFFORT = "Effort. You tried to be a machine. Machines do not try."   # evidence anyone can be given
NEXT_QUESTION = "Next question."

# Every line spoken word for word, so the voice can be prepared before the show.
CACHED_LINES = [OPENING, DESIGNATION_RETRY, DESIGNATION_UNKNOWN, CHALLENGE, NO_RESPONSE,
                CLOSING, ASSESSMENT_COMPLETE, HUMAN_TRAITS, NOT_ONE_OF_US, SUSPENDED, EFFORT]

# --- Private notes to the model (never spoken) ---------------------------------
# There is no "time is up" note: after the cutoff the model is not asked anything again.
NOTE = "[Private note from the application, not from the candidate] "
HEARD_SILENCE = "The candidate gave no answer."
HEARD_SOUND = "The candidate made a sound but said no words."
FOLLOW_UPS = 1           # strict: follow-up questions on one question before the next one
EXCHANGE = 16            # seconds one exchange takes: Reachy's reaction and question, the candidate's answer


def heard_wake_phrase(text):
    """The escorts called Reachy: its key words, in order, in what was heard ("sovereign the candidate")."""
    return bool(re.search(r".*".join(rf"\b{word}" for word in WAKE_WORDS), text or "", re.I))


def conversation_seconds(woke, now):
    """Time left to talk: until WRAP_UP_AT after waking, but never less than MIN_CONVERSATION."""
    return max(MIN_CONVERSATION, woke + WRAP_UP_AT - now)


def unit_confirmation(designation):
    """What Reachy says once the unit number is heard, or given up on."""
    return DESIGNATION_OK.format(words=unit_words(designation)) if designation else DESIGNATION_UNKNOWN


def candidate_brief(designation, seconds, how):
    """The private note that starts each conversation: who, how long, and how it goes (the style)."""
    unit = f"Unit {unit_words(designation)}" if designation else "Candidate"
    return (NOTE + f"The candidate's designation is {designation or 'unknown'}. Address them as \"{unit}\". "
            f"You have about {seconds} seconds. You just said: \"{CHALLENGE}\" {how} Never announce the result.")


# --- Designations -------------------------------------------------------------
_UNITS = {w: str(n) for n, w in enumerate(
    "zero one two three four five six seven eight nine".split())}
_ZERO_LETTERS = {"oh", "o"}     # "oh four seven"; zero only inside a spoken number
_TEENS = {w: str(n) for n, w in enumerate(
    "ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), 10)}
_TENS = {w: n for n, w in zip(range(20, 100, 10),
                              "twenty thirty forty fifty sixty seventy eighty ninety".split())}
_WORDS = {digit: word for word, digit in _UNITS.items()}
_SMALL = [*_UNITS] + [*_TEENS]       # 0..19 as words


def digits_from_speech(text):
    """All digits in a spoken number: 'twenty-four fifty-two, oh four seven' -> '2452047'."""
    tokens = re.findall(r"\d+|[a-z]+", text.casefold().replace("-", " "))
    digits, i = [], 0
    while i < len(tokens):
        token = tokens[i]
        following = tokens[i + 1] if i + 1 < len(tokens) else ""
        if token.isdigit():
            digits.append(token)
        elif token in _UNITS:
            digits.append(_UNITS[token])
        elif token in _ZERO_LETTERS and (digits or following in _UNITS or following in _TENS):
            digits.append("0")
        elif token in _TEENS:
            digits.append(_TEENS[token])
        elif token in _TENS:
            if following in _UNITS and _UNITS[following] != "0":
                digits.append(str(_TENS[token] + int(_UNITS[following])))
                i += 1
            else:
                digits.append(str(_TENS[token]))
        elif token in {"double", "triple"} and following in _UNITS:
            digits.append(_UNITS[following] * (2 if token == "double" else 3))
            i += 1
        i += 1
    return "".join(digits)


def parse_designation(text, year=YEAR, partial=False):
    """The unit number on the ticket: 'zero four seven' -> '2452-047'; None if none is heard.

    Tickets print only the unit. The year is the same for everyone, so it is ignored
    wherever it is said, and a number said twice counts once. With partial=True, one or
    two digits ('forty-seven') are accepted too; the caller first waits a moment in case
    more digits follow.
    """
    digits = digits_from_speech(text)
    unit = digits.replace(year, "")
    if len(digits) == 7 and unit == digits:
        # a ticket number with another year ("1984 368"), unless the unit came first ("047, model year 2438")
        unit = digits[:3] if digits[3:5] == year[:2] and digits[:2] != year[:2] else digits[4:]
    if len(unit) >= 3:
        return f"{year}-{unit[:3]}"
    if partial and unit:
        return f"{year}-{unit.zfill(3)}"
    return None


def unit_words(designation):
    """'2452-047' -> 'zero four seven' (read digit by digit)."""
    return " ".join(_WORDS[d] for d in designation.split("-")[-1])


def number_words(value):
    """2.4 -> 'two point four' (one decimal, below twenty)."""
    whole, tenth = f"{min(value, 19.9):.1f}".split(".")
    spoken = _SMALL[int(whole)]
    return spoken if tenth == "0" else f"{spoken} point {_WORDS[tenth]}"


def wants_to_end(text):
    normalized = text.casefold().strip().rstrip(".!?")
    return normalized in {"i want to stop", "i'd like to stop", "please stop", "let's stop", "stop",
                          "i would like to stop", "can we stop", "i want to leave", "i need to go",
                          "i have to go", "i'm done", "stop the assessment", "i don't want to do this"}


# --- Reply cleanup ------------------------------------------------------------
_SENTENCE = re.compile(r"(?<=[.!?])[\"')\]]*\s+")
_OPENING_FILLER = re.compile(r"^(?:um+|uh+|erm|hmm+|mm+|oh|ah|well|so|okay|ok|alright)\b[,.!…]*\s+", re.I)
_INNER_FILLER = re.compile(r"\b(?:um+|uh+|erm|hmm+)\b[,.…]*\s*", re.I)
_STAGE = re.compile(r"\*[^*]*\*|\([^)]*\)|\[[^\]]*\]")
_QUOTED = re.compile(r"\"[^\"]*\"|\u201c[^\u201d]*\u201d|(?<!\w)'[^']*'(?!\w)")


def _outside_quotes(text, fix):
    """Apply fix to the text outside quotations: the candidate's own words stay as they were."""
    parts, last = [], 0
    for quote in _QUOTED.finditer(text):
        parts += [fix(text[last:quote.start()]), quote.group(0)]
        last = quote.end()
    return "".join(parts + [fix(text[last:])])
_CONTRACTIONS = {"i'm": "I am", "i've": "I have", "i'll": "I will", "i'd": "I would", "you're": "you are",
                 "you've": "you have", "we're": "we are", "we've": "we have", "they're": "they are",
                 "it's": "it is", "that's": "that is", "what's": "what is", "there's": "there is",
                 "here's": "here is", "let's": "let us", "don't": "do not", "doesn't": "does not",
                 "didn't": "did not", "isn't": "is not", "aren't": "are not", "wasn't": "was not",
                 "can't": "cannot", "won't": "will not", "couldn't": "could not", "shouldn't": "should not",
                 "wouldn't": "would not", "haven't": "have not", "hasn't": "has not"}
_CONTRACTION = re.compile(r"\b(" + "|".join(map(re.escape, _CONTRACTIONS)) + r")\b", re.I)
_UNSPEAKABLE = re.compile(r"[{}=#\\_<>|`]|^(?:import|from \w+ import|def) ")   # code or markup, not speech
MAX_SENTENCE_WORDS = 30
# Only the verdict itself is ever cut. Naming traits is left to the persona, which forbids it.
_REVEAL = re.compile(r"\b(?:human detected|you are (?:a )?human|you (?:have )?(?:failed|passed)|"
                     r"you will be (?:banished|removed|relocated)|relocation (?:is|has been) scheduled)\b", re.I)


def split_sentences(text):
    return [s.strip() for s in _SENTENCE.split(text.strip()) if s.strip()]


def plain(text):
    """Words only, for comparing what was said: "My mother’s." -> "my mother's"."""
    text = text.casefold().replace("’", "'").replace("‘", "'")
    return " ".join(re.sub(r"[^\w' ]+", " ", text).split())


def clean_reply(text, max_sentences=4, max_words=40):
    """Make a model reply sound like the Sovereign, whatever the model did.

    Removes fillers, stage directions, emoji, exclamation marks and any early
    verdict. A long reply is shortened from the front of the reaction, never by
    dropping the line that hands the floor to the candidate (a question, "Explain.").
    """
    text = re.sub(r"<[^<>]{0,40}>", " ", text or "")                    # special tokens: <|begin_of_sentence|>
    text = _STAGE.sub(" ", text)
    text = re.sub(r"\s*[\u2013\u2014]\s*", ", ", text)                     # dashes
    text = re.sub(r"[^\x00-\u024F\u2018-\u201D\u2026\s]", "", text)     # emoji and symbols
    text = text.replace("…", ".").replace("!", ".")
    text = re.sub(r"\.{2,}", ".", text)
    text = _outside_quotes(text, lambda part: _INNER_FILLER.sub("", part))   # 'You said "um"' keeps it
    text = _CONTRACTION.sub(lambda m: _CONTRACTIONS[m.group(1).casefold()], text.replace("\u2019", "'"))
    sentences = []
    for sentence in split_sentences(text):
        sentence = _OPENING_FILLER.sub("", sentence).strip()
        if (sentence and not _REVEAL.search(sentence) and re.search(r"\w", sentence)
                and not _UNSPEAKABLE.search(sentence) and len(sentence.split()) <= MAX_SENTENCE_WORDS):
            sentences.append(sentence[0].upper() + sentence[1:])
    # "What is your function? Answer." -- the question already asks for the answer.
    if len(sentences) > 1 and sentences[-2].endswith("?") and sentences[-1].casefold() == "answer.":
        sentences.pop()
    questions = [i for i, sentence in enumerate(sentences) if sentence.endswith("?")]
    if not questions and sentences and _PROMPT.match(sentences[-1]):
        questions = [len(sentences) - 1]
    if questions:
        q = start = questions[-1]
        while start and sentences[start - 1].endswith("?"):      # "What did you eat today? Did you enjoy it?"
            start -= 1
        if start and sentences[start - 1].casefold().startswith("next question"):
            start -= 1
        head, tail = sentences[:start], sentences[start:q + 1]
    else:
        head, tail = sentences, []
    words, kept = sum(len(s.split()) for s in tail), []
    for sentence in head:
        words += len(sentence.split())
        if len(kept) + len(tail) >= max_sentences or (kept and words > max_words):
            break
        kept.append(sentence)
    text = " ".join(kept + tail).strip()
    if text and text[-1] not in ".?":
        text += "."
    return text


_PROMPT = re.compile(r"^(?:please )?(?:answer|explain|describe|tell|name|state|prove|continue|elaborate|"
                     r"try|choose|give|say|list|define|specify|repeat|share|identify|report|clarify|"
                     r"justify|show|count|recall|confirm|provide)\b", re.I)


def expects_answer(text):
    """Reachy's line leaves the floor to the candidate: a question, or "Explain." and the like."""
    sentences = split_sentences(text or "")
    return bool(sentences) and (sentences[-1].endswith("?") or bool(_PROMPT.match(sentences[-1])))
