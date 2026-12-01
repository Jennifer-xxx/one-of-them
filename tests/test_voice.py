"""The voice cache and what happens when ElevenLabs fails (no network: a fake ElevenLabs)."""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import voice

SPEECH = (np.ones(voice.RATE // 2, dtype="<i2") * 2000).tobytes()      # half a second of sound


class FakeElevenLabs:
    """Answers each request with the next status in `statuses`; counts the requests."""

    def __init__(self, *statuses):
        self.statuses, self.requests = list(statuses), 0

    def __call__(self, **_):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None

    async def post(self, *_, **__):
        self.requests += 1
        status = self.statuses.pop(0)
        return SimpleNamespace(status_code=status, content=SPEECH if status == 200 else b"", text="refused")


class Voice(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        voice._down_until, voice._slots = 0.0, None
        patches = [mock.patch.object(voice, "CACHE", Path(tempfile.mkdtemp())),
                   mock.patch.object(voice, "key", lambda name: "test-key"),
                   mock.patch("asyncio.sleep", new=mock.AsyncMock())]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    async def test_a_refusal_is_final_and_only_saved_sentences_are_spoken_for_a_while(self):
        fake = FakeElevenLabs(200, 401)
        with mock.patch("httpx.AsyncClient", fake):
            await voice.sentence("Recorded.")                      # saved while ElevenLabs works
            with self.assertRaises(RuntimeError):
                await voice.sentence("You said 'my sister'.")      # out of credits: refused once, not retried
            self.assertEqual(fake.requests, 2)
            self.assertFalse(voice.available())
            with self.assertRaises(RuntimeError):
                await voice.sentence("Machines do not have sisters.")
            self.assertEqual(fake.requests, 2)                     # not asked again for now
            self.assertGreater((await voice.sentence("Recorded.")).size, 0)   # saved sentences still play

    async def test_a_passing_failure_is_retried(self):
        fake = FakeElevenLabs(500, 200)
        with mock.patch("httpx.AsyncClient", fake):
            self.assertGreater((await voice.sentence("Answer.")).size, 0)
        self.assertEqual(fake.requests, 2)
        self.assertTrue(voice.available())
        self.assertTrue(voice.is_cached("Answer."))


if __name__ == "__main__":
    unittest.main()
