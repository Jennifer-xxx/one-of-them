# You Are One of Them · Reachy, Sovereign of Earth

CS334 final project. The candidate stands before Reachy and must prove they are a machine.
Reachy asks a few easy questions, listens for the human in the answers, and always finds it.
Then it names the evidence, quoting the candidate's own words, and escorts take the banished
candidate away to the VR. A visit takes about two and a quarter minutes, and no operator is needed.

## What you need

- **A Mac.** The launcher uses the Python that Reachy Mini Control installs on macOS.
- **Reachy Mini Control**, with its **Conversation App 1.1.1** installed from inside it. Together they
  provide everything this project imports: `reachy_mini`, speech recognition, the language model
  (Pollen's hosted Hugging Face realtime backend), `numpy` and `httpx`. There is nothing to
  `pip install` for the show itself.
- **Reachy Mini**, connected by USB.
- **An ElevenLabs API key** for Reachy's voice. The voice is **Richard** from the ElevenLabs voice
  library: add it to *My Voices* in the account that owns the key.
- Optional:
  - an **OpenRouter key**, for the DeepSeek fallback and the simulated visitors in rehearsals;
  - **Vosk**, an offline recognizer, so the escorts' phrase can wake Reachy (see step 6).

## Set up on a new computer

1. Install Reachy Mini Control, then install the Conversation App from it. `--check` will tell
   you if the installed version is not 1.1.1.
2. Get the code:
   ```bash
   git clone https://github.com/Jennifer-xxx/one-of-them.git
   ```
   ```bash
   cd one-of-them
   ```
3. Put the keys in `.env`, which git ignores. Never commit it.
   ```bash
   cp .env.example .env
   ```
   Then fill in `ELEVENLABS_API_KEY`, and `OPENROUTER_API_KEY` if you have one.
4. Check everything except the robot. It loads the persona and keys, asks the backend for one
   reply, and contacts no robot:
   ```bash
   ./run.sh run.py --check
   ```
5. Synthesize the fixed lines once: 22 sentences, about 600 ElevenLabs credits. They are kept in
   `voice_cache/` and never cost credits again.
   ```bash
   ./run.sh voice.py --prepare
   ```
6. Optional, the wake phrase. Install Vosk into Reachy Mini Control's Python (repeat this after a
   Control update):
   ```bash
   "$HOME/Library/Application Support/com.pollen-robotics.reachy-mini/apps_venv/bin/python" -m pip install vosk
   ```
   Then unzip [vosk-model-small-en-us-0.15](https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip)
   (40 MB) into `models/`. Without it, Reachy still wakes for a face or from the panel.
7. Run the tests. They use a fake robot, a fake backend and a fake ElevenLabs:
   ```bash
   ./run.sh -m unittest discover -s tests
   ```

**Not in the repository:**
- `.env` holds the keys.
- `voice_cache/` is rebuilt by step 5 and by the show itself.
- `models/` is filled by step 6.
- `records/` holds the candidates' conversations, which are private.
- `.instance/` is written at every start.

The backend needs no key of ours. If it ever asks for a Hugging Face login, put `HF_TOKEN=` in
`.env`, or log in with Reachy Mini Control's own `hf`:

```bash
"$HOME/Library/Application Support/com.pollen-robotics.reachy-mini/apps_venv/bin/hf" auth login
```

## Run the show

Reachy Mini Control open, the robot connected by USB and **Ready**, no app running in it.

```bash
./run.sh run.py
```

Stop it with Ctrl-C. Other options:
- `--style loose` or `--style free` changes how the conversation is steered (see below).
- `--voice Herald` uses another voice from `voice.py`.

`run.sh` runs any script of this project with Reachy Mini Control's Python. Every candidate is
saved in `records/`.

### Backstage panel

While the show runs, **http://127.0.0.1:7870** on the show Mac. Keep it out of view; it only
answers on this Mac.

- **Start a visit**: someone is in the circle and Reachy has not woken.
- **End now**: Reachy finishes the line it is saying and goes straight to the verdict.
- **Cancel**: Reachy falls silent at once, even mid-line or during the verdict, and is ready for the
  next candidate with no verdict (a false start, or something went wrong). It also works after End now.
- **Style for the next visit**: strict, loose or free. A conversation under way keeps its own.

It shows the phase, the style, the unit, the time and the conversation so far, and a warning while
ElevenLabs is failing.

### Rehearse without the robot

The rehearsal uses the show's model, persona, questions and verdict, and speaks nothing, so it
costs no ElevenLabs credits. Its clock counts what takes time in the room:
- Reachy's real voice lengths;
- the candidate thinking and speaking;
- the delays of hearing, the model and the voice.

So it shows how long a visit takes. Runs are saved in `records/rehearsal/`.

```bash
./run.sh rehearse.py                       # you are the candidate, at the keyboard
./run.sh rehearse.py --answers answers.txt # one answer per line; an empty line is silence
./run.sh rehearse.py --visitor shy         # a simulated visitor answers (see visitors.py)
./run.sh rehearse.py --visitor all --deepseek               # every simulated visitor, then a timing table
./run.sh rehearse.py --visitor all --style all --deepseek   # each visitor in every style, same questions
./run.sh voice.py --audition               # voice samples in voice_cache/audition/
./run.sh voice.py --say "Recorded."        # one line into voice_cache/say.wav
```

The Reachy backend puts the computer on a cooldown of about 5 minutes when sessions open too fast.
So `--visitor all` waits between sessions; with `--deepseek` it does not need to.

## A visit

1. **Dormant.** The head is lowered.
2. **Wake.** Any one of these wakes Reachy:
   - a face in the circle for 1.5 s, once the last candidate has gone;
   - an escort's line **"Sovereign, a candidate."**;
   - Start on the panel.

   Other talk never wakes it. If nobody answers the unit number and no face is seen, it was a
   false start: Reachy goes back to waiting without a verdict.
3. **Opening** (about 20 s): who Reachy is, why humans were removed from Earth, and what is at
   stake. The posters and the video in the queue tell the rest.
4. **Unit number.** The number on the ticket, read back as "Unit zero four seven. Recorded."
5. **"Prove to me that you are a machine."** Then a conversation of about a minute.
6. **Soft cutoff** (98 s after waking). After it, the candidate's answer is the last word; Reachy
   asks nothing new.
7. **Verdict.** "Unit zero four seven. Human traits detected. Memory. You said: '…'. You are not one of us."
8. **Reset.** Reachy turns toward the exit while the escorts take the candidate out, then goes dormant.

**Turn-taking.** Reachy never talks over anyone:
- It answers only once the candidate has really finished, after about two seconds of quiet.
- A reply written during a pause is dropped if they go on, then written again from everything they said.
- Any sound, even "um", counts as an answer.

**Bearing** (`bearing.py`). Reachy is never still, and never fidgets. Its movements are a few degrees
at most, and they sit on top of face tracking, so its eyes stay on the candidate.
- **Dormant:** it breathes slowly and deeply.
- **Speaking:** its head rises with the line and follows the voice's stress. Each statement settles,
  the last one with a nod. After a question it tilts its head and holds it while the candidate thinks.
- **Listening:** it leans in while the candidate speaks, and nods slightly when a real answer ends
  (not after a cough).
- **Verdict:** no sway, only the nods.

### Conversation styles

How much the code steers the model is a choice, `--style` (in `styles.py`):

| Style | What the model is told | Questions |
|---|---|---|
| `strict` (default) | Before each reply, the next question; one follow-up when there is time | One each of A, B, C from the bank, then the trap |
| `loose` | Follow what the candidate says, with their three bank questions to use when they fit. A note only when needed: once, if they were slow to begin; near the end, the deep question if it has not come | The model's own and the bank's; the deep one comes in nearly every visit |
| `free` | Only the brief at the start (persona, unit, time) and when the candidate is silent | The model's own |

**What holds in every style:**
- The persona forbids three things during the conversation: naming a trait or the result,
  answering the candidate's questions, and disputing the facts of the assessment.
- The model's words are spoken as they are, with two exceptions:
  - the verdict itself ("you are human", "you will be banished") is cut;
  - a reply with nothing speakable left gets a question added (in strict and loose, so does a bare "Answer.").
- Records keep every raw reply, so leaks can be checked after a playtest.

## How it uses the backend

Speech recognition and the language model are Pollen's hosted Hugging Face realtime backend, the
default for Reachy. API calls are kept to a minimum:

- **One session per candidate.** It opens on waking and closes after the verdict. Nothing is connected
  while Reachy is dormant.
- **Text-only replies, only when the code asks.** The backend never answers on its own. The voice is ElevenLabs.
- **Replies out of band.** A reply joins the conversation only once it is spoken, so a dropped one never
  confuses the model. After the cutoff the model is not asked again.
- **Evidence from the same session.** One extra reply, kept out of the conversation.
- **Fallbacks.** If that reply fails, DeepSeek is asked once. If DeepSeek also fails, local rules decide.
  A verdict is always given. In the verdict, a pause counts as hesitation only when it is longer than
  Reachy itself takes to reply.
- **Voice cache.** Each sentence is synthesized once. Only new sentences use ElevenLabs credits.

**If ElevenLabs fails** (no credits, no service), Reachy keeps its voice by saying only saved sentences.
It does not ask ElevenLabs again for 5 minutes (`DOWN_FOR` in `voice.py`). Meanwhile:
- A line keeps its saved sentences: "Unit eight seven nine. Recorded. Prove to me…" becomes "Recorded. Prove to me…".
- Instead of the model's reply, Reachy asks a bank question it has saved and not yet asked in this visit,
  taking A, B and C in turn. When none is left, it moves to the verdict.
- The verdict calls the candidate "Candidate" and names only traits it has said before ("Attachment."),
  or else "Effort.".

Bank questions and trait names are saved as trials speak them, so every trial makes this fallback richer.

To switch to another ElevenLabs account:
1. Add Richard to its *My Voices*.
2. Make a key with text-to-speech access.
3. Replace `ELEVENLABS_API_KEY` in `.env` and restart the show.

The cache does not depend on the account.

## Tuning

**Timing and the fixed lines,** at the top of `flow.py`:
- `WAKE_PHRASE` and `WAKE_WORDS`: the escorts' line, and the words of it that must be heard, in order.
- `WAKE_FACE` (1.5 s): how long a face must be seen to wake Reachy.
- `WRAP_UP_AT` (98 s after waking): the soft cutoff. A visit then takes about 2:15.
- `END_OF_TURN`: how long the candidate must be quiet before Reachy speaks.
- `SILENCE` (8 s): how long Reachy waits for any sound before "No response. Recorded."
- `ANSWER_WINDOW` and `MAX_OVERRUN`: the end after the cutoff.
- `FOLLOW_UPS` (1): follow-ups per question in strict.
- `EXCHANGE` (16 s): how long one exchange takes, which decides when there is still time for a follow-up.
- In `styles.py`, `DIG` (3): how long loose stays on one thread before it is nudged on.

**The verdict,** in `verdict.py`:
- `TRAITS`: the human traits Reachy can name, each with its meaning and the word cues used when no model answers.
- `MACHINE_DELAY` (3 s): stands in for Reachy's reply time until it has replied.

**Movement,** at the top of `bearing.py`:
- the size of each movement, in millimeters and degrees;
- `LAG`: when the nods fall, relative to the voice;
- `LIMITS`: the most any movement may add.

**Questions** are in `questions.py`. Each needs a `follow_up` hint for the model.

After changing anything, run the tests and one rehearsal.

## Where things are

| File | What it holds |
|---|---|
| `flow.py` | Story settings, timing, every fixed line, unit numbers, reply cleanup |
| `questions.py` | The question bank (A machine words · B everyday · C memory · D traps) |
| `persona/profile.md` | Who Reachy is and how it speaks (the model's instructions) |
| `styles.py` | How the conversation is steered: strict, loose, free |
| `verdict.py` | Evidence (model quote, longest pause, keywords, fallback) and the verdict text |
| `sovereign.py` | The assessment loop inside the official Conversation App |
| `voice.py` | ElevenLabs voice, pauses between sentences, the sentence cache |
| `body.py` | Head and antenna gestures, face detection, the safe robot wrapper |
| `bearing.py` | Breathing, speaking and listening movements, on top of face tracking |
| `wake.py` | Hearing "Sovereign, a candidate." offline while Reachy waits |
| `panel.py`, `panel.html` | The backstage panel: start, end now, cancel, style |
| `record.py` | One JSONL log and one JSON summary per candidate in `records/` |
| `backend.py` | Loads the official Conversation App 1.1.1 and installs the persona |
| `keys.py` | Reads API keys from the environment or `.env` |
| `run.py`, `run.sh` | Start the show; run any script with Reachy Mini Control's Python |
| `rehearse.py`, `visitors.py` | Rehearsal without the robot; simulated visitors (DeepSeek plays them, slowly) |
| `tests/` | Unit tests with a fake robot, backend and voice |

## Show-day checklist

- [ ] `./run.sh run.py --check` passes and says all fixed lines are cached.
- [ ] Voice chosen: set `VOICE` in `voice.py` (Richard for now), or pass `--voice Herald`. Then `./run.sh voice.py --prepare`.
- [ ] Tickets print the unit number large ("UNIT 047"). In `flow.py`, `YEAR` matches the posters.
- [ ] `body.py`: `EXIT_YAW` turns toward the exit door (check the sign on the robot).
- [ ] Light on the candidate's circle, so the face can be detected in the dark room.
- [ ] `--check` says the wake phrase is ready. An escort tries "Sovereign, a candidate." from where they will stand.
- [ ] Staff walk past and talk nearby while Reachy waits: it must not wake (if it does, raise `WAKE_FACE`).
- [ ] Staff stand behind Reachy or out of its camera's view. Escorts let one person into the circle at a time.
- [ ] The backstage panel opens at http://127.0.0.1:7870.
- [ ] One full run with a teammate: wake, ticket, conversation, verdict, reset.
- [ ] From where the candidate stands, the bearing reads as alive but grave. Tune the sizes at the top of
  `bearing.py` (`LAG` if the nods come late or early).
- [ ] Watch the terminal during the show.
