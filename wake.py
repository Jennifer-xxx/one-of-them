"""Hearing the escorts' phrase ("Sovereign, a candidate.") while Reachy waits: offline, no API calls.

A small local recognizer (Vosk) transcribes what the microphone hears, on its
own thread so the audio loop never waits. Only the phrase's key words, in
order, in one utterance, wake Reachy (flow.heard_wake_phrase), so chatter does not.

Install once into Reachy Mini Control's app environment (an update of the app may undo it):
    "$HOME/Library/Application Support/com.pollen-robotics.reachy-mini/apps_venv/bin/python" -m pip install vosk
and unzip https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip into models/.
"""
import json
import logging
import queue
import threading
from pathlib import Path

import flow

log = logging.getLogger("one_of_them.wake")

MODEL = Path(__file__).resolve().parent / "models" / "vosk-model-small-en-us-0.15"


def problem():
    """Why the phrase cannot be heard, or None when it can."""
    try:
        import vosk  # noqa: F401
    except ImportError:
        return "vosk is not installed"
    if not (MODEL / "am").is_dir():
        return f"the speech model is missing ({MODEL.name} in models/)"
    return None


class PhraseListener:
    def __init__(self, model_dir=MODEL):
        from vosk import KaldiRecognizer, Model, SetLogLevel
        SetLogLevel(-1)
        self._model, self._Recognizer = Model(str(model_dir)), KaldiRecognizer
        self._audio = queue.Queue(maxsize=300)       # about ten seconds of frames
        self._listening = 0                          # audio from before the last listen() is ignored
        self.heard = threading.Event()
        threading.Thread(target=self._run, daemon=True, name="wake-phrase").start()

    def listen(self):
        """Start afresh: forget anything heard before."""
        self._listening += 1
        self.heard.clear()

    def feed(self, samples, rate):
        """Mono int16 samples from the microphone."""
        try:
            self._audio.put_nowait((self._listening, rate, samples.tobytes()))
        except queue.Full:
            pass

    def _run(self):
        recognizer, current = None, None
        while True:
            listening, rate, data = self._audio.get()
            if listening != self._listening:
                continue                              # stale audio
            if recognizer is None or (listening, rate) != current:
                recognizer, current = self._Recognizer(self._model, rate), (listening, rate)
            if recognizer.AcceptWaveform(data):
                text = json.loads(recognizer.Result()).get("text", "")
                if flow.heard_wake_phrase(text) and listening == self._listening:
                    log.info("Wake phrase heard: %r", text)
                    self.heard.set()
