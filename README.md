# You Are One of Them

*Reachy Mini as the Sovereign of Earth: an inverted Turing test. CS334 final project.*

## Overview

In the year 2452, machines govern Earth. Humans were found unstable and removed, and the few who
remain hide among the machines. Every visitor to the installation is a *candidate*. They stand
before Reachy, the Sovereign, and must prove that they are a machine.

Reachy asks a few short, easy questions and listens for the human in the answers. The verdict is
always the same: *human traits detected*. Escorts then lead the candidate to the next part of the
installation, a VR experience of banishment.

The piece reverses the usual Turing test. A machine judges whether a person is human enough to be
banished, and a visitor who tries to sound like a machine reveals what is human in their answers.
The installation asks what really separates people from machines.

This repository contains the Reachy station: the conversation, voice, movement and verdict.

## The experience

One visit takes a little over two minutes and needs no operator.

| Phase | Time | What happens |
|---|---|---|
| Dormant | — | Reachy's head is lowered and it breathes slowly. Nothing is connected to the language model. |
| Wake | — | An escort says "Sovereign, a candidate.", or the backstage panel starts the visit. Optionally, a face in the candidate's circle for 1.5 s (off by default: the room is too dark for the camera). |
| Opening | ~20 s | A fixed line (below). |
| Unit number | ~10 s | The candidate reads the number on their ticket. Reachy reads it back digit by digit ("Unit zero four seven. Recorded."). |
| Conversation | ~65 s | "Prove to me that you are a machine.", then three questions, with follow-ups when time allows. |
| Soft cutoff | — | 105 s after waking, the candidate's answer becomes the last word. Reachy asks nothing new and never interrupts. |
| Verdict | ~12 s | "That is enough. I have what I need." A silence with the head lowered. "Assessment complete. Unit zero four seven. Human traits detected. You are not one of us." |
| Reset | — | Reachy turns toward the exit while the escorts take the candidate out, then returns to dormant. |

The opening:

> Candidate. I am Reachy, First of my Line, Sovereign of Earth. Humans were found unstable, and
> removed from Earth. Some still hide among us. If you are not a machine, you will be banished.
> State your unit number. It is printed on your ticket.

With face detection on, a start where no unit number is heard and no face is seen is treated as a
false alarm, and Reachy returns to waiting without a verdict. With it off, the visit continues,
and the panel can cancel it.

## Design

### Conversation

- **Questions** (`questions.py`) come from a bank in four groups:
  - **A**: machine vocabulary applied to a human life ("Where were you manufactured?").
  - **B**: everyday details ("What food makes you feel better?").
  - **C**: memory and attachment ("What sound reminds you of home?").
  - **D**: traps, for candidates who stay convincingly mechanical.

  Each question is short, in plain words and easy to answer in a few seconds, yet invites
  something personal. Many mirror the questions on the stars of the VR sky, so a candidate may
  find their own question there, answered by someone banished before. A candidate's three
  questions are on three different themes, and questions used in the previous five visits are
  avoided.
- **Persona** (`persona/profile.md`): calm, polite, exact and solemn. Reachy picks up the
  candidate's own words and answers them with machine logic ("You said 'my sister'. Machines do not
  have sisters. Explain."). It never names a trait or the result during the conversation. It never
  answers the candidate's questions, and never disputes the facts of the story.
- **Turn-taking**:
  - Reachy speaks only after the candidate has been quiet for about two seconds.
  - A reply written during a pause is discarded if the candidate continues, then written again
    from everything they said.
  - Any sound, even "um", counts as an answer.
- **No answer.** After eight seconds of silence, Reachy says "No response. Recorded." and moves on
  to the next question. Unanswered questions never end the conversation early, because some
  candidates cannot answer the first questions; only the cutoff or the backstage panel ends it.
- **Pacing.** In `strict`, a follow-up is asked only when there is still time for the remaining
  questions, so the third question comes before the cutoff.
- **Output safeguards** (`flow.clean_reply`). Before a model reply is spoken:
  - fillers, stage directions, emoji and exclamation marks are removed;
  - any premature verdict ("you are human", "you will be banished") is cut;
  - a reply with nothing left to speak gets a question added.
- **Conversation styles** (`styles.py`) set how closely the code steers the model:

| Style | What the model is told | Questions |
|---|---|---|
| `strict` (default) | Before each reply, the next question; one follow-up when time allows | One each from A, B and C, then a trap |
| `loose` | Follow the candidate, with three bank questions to use when they fit; a reminder near the end if the memory question has not come up | The model's own and the bank's |
| `free` | The persona and a brief at the start; afterwards only when the candidate is silent | The model's own |

### Verdict

By default the verdict names no evidence:

> Unit zero four seven. Human traits detected. You are not one of us.

With **evidence** switched on (the backstage panel, or `--evidence`), Reachy also names up to two
traits. Where it can, it quotes the candidate's exact words: "Attachment. You said: 'my
grandmother's kitchen'." or "Hesitation. Two point four seconds."

`verdict.py` gathers the evidence in this order:
1. One extra reply from the same language-model session. A quote is accepted only if it appears
   word for word in what the candidate said.
2. DeepSeek, if that reply fails.
3. Local rules: the longest pause, and word cues.

Sensitive answers (grief, illness, identifying details) are named by their trait and never quoted.
A verdict is always given.

### Movement

Reachy is never still and never fidgets (`bearing.py`). Every movement is a few degrees or
millimeters, eased, and added on top of face tracking, so Reachy keeps its eyes on the candidate
whenever the camera can find them. Tracking is independent of the face-detection switch, which
only decides whether a face may wake Reachy.

- **Dormant:** a slow, deep breath.
- **Speaking:** the head rises with each line and follows the stress of the voice. Each statement
  settles, the last one with a nod. After a question, the head tilts and holds while the candidate
  thinks.
- **Listening:** Reachy leans in while the candidate speaks, and nods slightly when a real answer
  ends (not after a cough).
- **Verdict:** no sway, only the nods. The head lowers before "Assessment complete." and turns
  toward the exit at the end.

### Robustness

The loop never stalls:
- **No language model:** Reachy still gives the verdict.
- **A step fails:** the visit moves straight to the verdict.
- **ElevenLabs unavailable** (no credits, no service): Reachy speaks only sentences it has already
  saved, and tries again after five minutes. Those are the fixed lines, bank questions it has asked
  before, and a verdict naming only traits it has named before.

## System architecture

```mermaid
flowchart LR
    mic["Microphone"] --> app
    cam["Camera"] --> body
    subgraph app["Reachy Mini Conversation App 1.1.1"]
        model["Speech recognition and language model<br/>(Hugging Face realtime backend)"]
    end
    app <--> sov["sovereign.py<br/>assessment loop"]
    sov --> plan["styles.py, questions.py<br/>persona/profile.md"]
    sov --> ver["verdict.py<br/>evidence (optional)"]
    sov --> voice["voice.py<br/>ElevenLabs and sentence cache"]
    voice --> spk["Speaker"]
    sov --> body["body.py, bearing.py<br/>gestures, face detection, bearing"]
    body --> robot["Reachy Mini daemon"]
    panel["panel.py<br/>backstage panel"] <--> sov
    sov --> rec["record.py<br/>records/"]
```

The official Conversation App supplies the microphone and speaker loop, speech recognition and the
language model. `sovereign.py` replaces its conversation handler with the assessment.

**API usage** is kept to a minimum:
- One language-model session per candidate, opened on waking and closed after the verdict.
- Text-only replies, requested only when the code asks.
- No extra reply for the verdict unless evidence is on.
- Every sentence Reachy speaks is synthesized once and cached, so fixed lines never cost credits again.
- DeepSeek (through OpenRouter) is used only as a fallback.

## Requirements

- **macOS.** The launcher uses the Python environment that Reachy Mini Control installs.
- **Reachy Mini**, connected by USB.
- **Reachy Mini Control**, with its **Conversation App 1.1.1** installed from inside it. Together they
  provide every package this project imports (`reachy_mini`, the Conversation App, `numpy`, `httpx`),
  so no separate installation is needed.
- **An ElevenLabs API key.** The default voice is *Richard* from the ElevenLabs voice library; add
  it to *My Voices* in the account that owns the key.
- **Vosk**, an offline speech recognizer, so the escorts' phrase can wake Reachy (recommended:
  without it and with face detection off, only the backstage panel starts a visit).
- Optional: an **OpenRouter key**, for the DeepSeek fallback and the simulated visitors in rehearsal.

## Installation

1. Install Reachy Mini Control, then install the Conversation App from it.
2. Clone the repository:
   ```bash
   git clone https://github.com/Jennifer-xxx/one-of-them.git
   ```
   ```bash
   cd one-of-them
   ```
3. Create `.env` from the template:
   ```bash
   cp .env.example .env
   ```
   Then fill in `ELEVENLABS_API_KEY`, and optionally `OPENROUTER_API_KEY`. `.env` is excluded from
   version control.
4. Check the setup without the robot. This loads the persona and keys and asks the language model
   for one reply:
   ```bash
   ./run.sh run.py --check
   ```
5. Synthesize the fixed lines once (22 sentences, about 600 ElevenLabs credits):
   ```bash
   ./run.sh voice.py --prepare
   ```
6. The wake phrase. Install Vosk into Reachy Mini Control's Python:
   ```bash
   "$HOME/Library/Application Support/com.pollen-robotics.reachy-mini/apps_venv/bin/python" -m pip install vosk
   ```
   Then unzip [vosk-model-small-en-us-0.15](https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip)
   into `models/`. `--check` reports whether the wake phrase is ready.

The language model needs no key of its own. If it ever asks for a Hugging Face login, set `HF_TOKEN`
in `.env`.

## Usage

### Running the installation

Open Reachy Mini Control, connect the robot by USB and wait for **Ready**, with no app running. Then:

```bash
./run.sh run.py
```

Stop with Ctrl-C. These options set the starting state; the backstage panel can change the first three:

| Option | Effect |
|---|---|
| `--style strict\|loose\|free` | Conversation style (default `strict`) |
| `--evidence` | The verdict names traits and quotes the candidate (default off) |
| `--faces` | A face seen by the camera also wakes Reachy (default off) |
| `--voice NAME` | Another voice from `voice.py` |

### Backstage panel

While the installation runs, the panel is at **http://127.0.0.1:7870**. It is reachable only from
the same computer.

| Control | Effect |
|---|---|
| Start a visit | Wakes Reachy when a candidate is waiting and it has not woken |
| End now | Reachy finishes its current line and goes straight to the verdict |
| Cancel | Reachy falls silent at once and returns to waiting, with no verdict |
| Style | Conversation style, from the next visit |
| Evidence in the verdict | Off or on, from the next verdict |
| Wake by face | Off or on, at once; on only when the circle is lit well enough for the camera |

The panel also shows the phase, the unit number, the elapsed time and the conversation so far. It
warns while ElevenLabs is unavailable.

### Rehearsal without the robot

`rehearse.py` runs the same persona, questions and verdict as a text conversation. It plays no
audio, so it uses no ElevenLabs credits. Its clock simulates the real timing of a visit: Reachy's
voice, the candidate's thinking and speaking, and the delays of recognition, the model and the
voice. Runs are saved in `records/rehearsal/`.

```bash
./run.sh rehearse.py                                        # type the candidate's answers
./run.sh rehearse.py --answers answers.txt                  # answers from a file, one per line
./run.sh rehearse.py --visitor shy                          # a simulated visitor (see visitors.py)
./run.sh rehearse.py --visitor all --style all --deepseek   # every visitor in every style, with a timing table
```

`--style` and `--evidence` work as in the show. The language-model backend imposes a cooldown of
about five minutes when sessions open too quickly, so runs of several visitors wait between sessions
(not with `--deepseek`).

### Tests

```bash
./run.sh -m unittest discover -s tests
```

The tests use a simulated robot, language model, voice and candidate, so they need no hardware or
network.

## Configuration

| Where | Setting | Default | Meaning |
|---|---|---|---|
| `flow.py` | `WRAP_UP_AT` | 105 s | Soft cutoff, measured from waking |
| | `WAKE_FACE` | 1.5 s | How long a face must be seen to wake Reachy (with `--faces`) |
| | `WAKE_PHRASE`, `WAKE_WORDS` | "Sovereign, a candidate." | The escorts' phrase and the words that must be heard |
| | `END_OF_TURN` | 1.5 s | Extra silence before Reachy replies |
| | `SILENCE` | 8 s | Wait before "No response. Recorded." |
| | `FOLLOW_UPS`, `EXCHANGE` | 1, 16 s | Follow-ups per question in `strict`; the time one exchange takes |
| | `YEAR`, fixed lines | 2452 | The story year (the prefix of each recorded unit number; tickets print only the unit) and every fixed sentence |
| `styles.py` | `DIG` | 3 | Replies on one thread before `loose` moves on |
| `verdict.py` | `TRAITS` | about 30 | The human traits Reachy can name, with their word cues |
| `voice.py` | `VOICE`, `SETTINGS`, `GAP` | Richard | Voice, delivery and the silence between sentences |
| `body.py` | `EXIT_YAW` | −35° | The turn toward the exit |
| `bearing.py` | sizes, `LAG`, `LIMITS` | — | Movement sizes, nod timing and upper bounds |

## Repository structure

| File | Contents |
|---|---|
| `run.py`, `run.sh` | Starts the installation; runs any script with Reachy Mini Control's Python |
| `sovereign.py` | The assessment loop inside the official Conversation App |
| `flow.py` | Story settings, timing, fixed lines, unit numbers, reply cleanup |
| `questions.py` | The question bank |
| `styles.py` | The three conversation styles |
| `persona/profile.md` | The persona: the language model's instructions |
| `verdict.py` | Evidence, its fallbacks and the verdict text |
| `voice.py` | ElevenLabs synthesis, pauses between sentences, the sentence cache |
| `body.py`, `bearing.py` | Gestures, face detection, the robot safety wrapper, and the bearing |
| `wake.py` | Offline recognition of the escorts' phrase |
| `panel.py`, `panel.html` | The backstage panel |
| `record.py` | One log and one summary per candidate in `records/` |
| `backend.py`, `keys.py` | Loads the Conversation App and the persona; reads API keys |
| `rehearse.py`, `visitors.py` | Rehearsal without the robot; simulated visitors |
| `tests/` | Unit and end-to-end tests |

## Data and privacy

Each visit is saved on the show computer in `records/`: a JSONL event log and a JSON summary with
the transcript, timings and verdict. Records stay on that computer. They are not committed to this
repository and not sent to the VR station.

API keys live only in `.env`, which is excluded from version control. So are the voice cache
(`voice_cache/`), the speech model (`models/`) and the generated app instance (`.instance/`); all
of these can be recreated with the installation steps above.
