# You Are One of Them

*Stanford CS334 installation, December 2026*

In 2452, machines rule Earth. A visitor enters with a numbered ticket and must
convince Reachy Mini, the Sovereign of Earth, that they are a machine. The
questions start with how the visitor was built and turn toward daily life and
memory. Every visitor is declared human and escorted to Banishment Bay,
where they can explore memories left by other people.

This repository contains the assessment, voice, movement, and operator panel
for the Reachy station. The [Banishment Bay VR experience](https://oneofthem.vercel.app/)
is a separate part of the installation. Select **Desktop rehearsal** to see it
without a headset.

## What you need

- A Reachy Mini connected by USB to a Mac running
  [Reachy Mini Control](https://huggingface.co/docs/reachy_mini/platforms/reachy_mini_lite/get_started).
  The installation was tested on Apple Silicon with Python 3.12.
- [Reachy Mini Conversation App 1.1.1](https://github.com/pollen-robotics/reachy_mini_conversation_app/releases/tag/v1.1.1).
  The assessment uses the app's audio loop and Hugging Face realtime backend.
  The launcher requires exactly 1.1.1.
- Internet access and an [ElevenLabs API key](https://elevenlabs.io/docs/api-reference/authentication)
  with permission to synthesize speech. Use the default Richard voice if your
  account has access to it, or supply a voice ID from your account.
- Optional [OpenRouter API key](https://openrouter.ai/docs/api_reference/authentication)
  for simulated visitors, DeepSeek rehearsals, and fallback verdict evidence.

## Set up and run

1. Install the Conversation App from the **Applications** tab in Reachy Mini
   Control. Clone this repository and check the app version.

   ```sh
   git clone https://github.com/Jennifer-xxx/one-of-them.git
   cd one-of-them
   ./run.sh -c 'from importlib.metadata import version; print(version("reachy_mini_conversation_app"))'
   ```

   If the app store installed a newer version, stop any running app in Reachy
   Mini Control and install the 1.1.1 release into its app environment. Run the
   version check again afterward.

   ```sh
   app_python="$HOME/Library/Application Support/com.pollen-robotics.reachy-mini/apps_venv/bin/python"
   "$app_python" -m pip install "git+https://github.com/pollen-robotics/reachy_mini_conversation_app.git@v1.1.1"
   ```

   If that environment has no `pip`, use
   [uv](https://docs.astral.sh/uv/pip/environments/) with
   `uv pip install --python "$app_python" <package>` in its place. Updating
   the Conversation App through Reachy Mini Control may replace the pinned version.

2. Create a local credential file.

   ```sh
   cp -n .env.example .env
   chmod 600 .env
   ```

   Fill in `ELEVENLABS_API_KEY` in `.env`. `OPENROUTER_API_KEY` is optional.
   Both can also be set as environment variables. Then check the setup and
   prepare the voice.

   ```sh
   ./run.sh run.py --check
   ./run.sh voice.py --prepare
   ```

   The check contacts the Hugging Face backend without starting the robot.
   Preparing the voice makes ElevenLabs requests and caches the fixed lines.
   If the backend asks you to sign in, use the Hugging Face CLI or the
   `HF_TOKEN` environment variable. For a custom voice, pass the same
   `--voice VOICE_ID` to the check, the preparation command, and the show.

3. Connect Reachy by USB. Leave Reachy Mini Control open in the **Ready** state
   and stop any app running in it. Start the assessment from this repository.

   ```sh
   ./run.sh run.py
   ```

   On the show Mac, open the [operator panel](http://127.0.0.1:7870) and
   choose **Start a visit**. The panel also has **End now** to proceed to the
   verdict and **Cancel** to return to waiting. Stop the show with Ctrl+C.

### Use the spoken cue

The panel works without any extra software. For hands-free starts, install
Vosk into the same app environment and extract the
[small English model](https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip)
so that `models/vosk-model-small-en-us-0.15/am/` exists.

```sh
app_python="$HOME/Library/Application Support/com.pollen-robotics.reachy-mini/apps_venv/bin/python"
"$app_python" -m pip install "vosk==0.3.44"
```

Once the show is running, the escort can say “Sovereign, a candidate.” The
`--faces` flag also lets the camera wake Reachy on seeing a face. That option
is off by default and works best in a well-lit room.

## How the assessment works

A visit takes a little over two minutes. Reachy reads back the unit number,
asks the visitor to prove they are a machine, then asks about everyday life
and memory. The default `strict` style draws its main questions from
[`questions.py`](questions.py) and leaves room for a short follow-up.
`--style loose` and `--style free` give the language model more control
over the conversation.

After about 105 seconds, Reachy lets the visitor finish speaking and moves
to a scripted verdict. The robot turns toward the exit as the escort takes
the visitor to VR. Optional `--evidence` adds observations based on the
conversation. The verdict is fixed for the installation, and evidence is
off by default.

- [`flow.py`](flow.py) defines the timing, wake phrase, and fixed lines.
- [`questions.py`](questions.py) and [`persona/profile.md`](persona/profile.md)
  contain the question bank and the Sovereign's instructions.
- [`sovereign.py`](sovereign.py) coordinates the assessment.
  [`voice.py`](voice.py) handles speech. [`body.py`](body.py) and
  [`bearing.py`](bearing.py) handle movement.
- [`panel.py`](panel.py) serves the operator controls on localhost.

## Rehearsal and tests

Run a text rehearsal with the live language model. It uses the same question
plan, runs without the robot, and plays no audio.

```sh
./run.sh rehearse.py
./run.sh rehearse.py --answers answers.txt
```

For the second command, put one candidate response on each line.
Use `./run.sh rehearse.py --help` for simulated visitors and the optional
DeepSeek backend. Rehearsals are saved under `records/rehearsal/`.

Run the test suite in the Conversation App's Python environment. The tests
use stand-ins for the hardware and hosted services.

```sh
./run.sh -m unittest discover -s tests
```

## Visitor data

During the assessment, the Conversation App sends microphone audio to its
hosted Hugging Face backend. Lines spoken by Reachy are sent to ElevenLabs
for synthesis. If verdict evidence is enabled and falls back to OpenRouter,
the transcript is sent there. Face detection and the Vosk wake phrase run
locally.

By default, the show saves a transcript, timing, and verdict for each
visitor under `records/`. Use `--records /path/to/records` to choose a
different directory. The spoken-line cache can contain lines that repeat
words a visitor said. Treat the records and cache as private and tell
visitors what the station collects before they start. The VR station does
not receive these files.

## Credits

**Yufei Liu** designed and programmed the Reachy encounter and made the
assessment tickets and poster numbers. **Cecilia Chen** built Banishment
Bay and made the timeline posters and news broadcast. **Xi Liu** worked
on the written materials, room design, and visitor route. We wrote the
story and set up the installation together.
