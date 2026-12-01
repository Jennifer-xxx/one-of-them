"""Reachy's voice: ElevenLabs speech, real silence between sentences, and a cache on disk.

Each sentence is synthesized once and kept in voice_cache/, so fixed lines and
repeated sentences ("Recorded.", "Next question.") never cost credits again.
If ElevenLabs fails (no credits, no service), only saved sentences are spoken for
a few minutes; then it is tried again.

    ./run.sh voice.py --audition                 sample the candidate voices (writes WAV files)
    ./run.sh voice.py --prepare                  synthesize every fixed line before the show
    ./run.sh voice.py --say "Recorded." --voice Herald
"""
import argparse
import asyncio
import hashlib
import json
import os
import random
import re
import time
import wave
from pathlib import Path

import numpy as np

import flow
from keys import key

HERE = Path(__file__).resolve().parent
CACHE = HERE / "voice_cache"
RATE = 16000

# Candidate voices from the ElevenLabs voice library (any other voice id works too).
VOICES = {
    # round 3: solemn and majestic, not necessarily robotic
    "Richard": "i6icHCFicH3kzHTat04x",       # regal, deep British (Shakespearean)
    "Herald": "dVvfgwuNNviTdZB4tqJt",        # British "voice of god" for ceremonies
    "Elderon": "NwyAvGnfbFoNNEi4UuTq",       # old, ancient, intimidating British
    "Cassius": "ktrGUw7rURIQyMrQZqCu",       # velvety, measured British RP
    "Deus": "HNSF1CTQmub252yhXROX",          # deep, powerful "voice of God"
    "Boss": "d3qrd1ge6zWDvUxIeXiH",          # all-powerful being, deliberate pacing
    "Hagen": "cQrSgU1CeOOz73lBM5Cb",         # exceptionally deep bass, hypnotic
    "Architect": "C8ptdv6wudBznp60LjKB",     # unhurried, absolute authority
    "Cate": "J64VNrjLE6uKFBKlxfSJ",          # female, deep British RP, gravitas
    "Elariel": "ksryVoNAGZT8GxWCTiVm",       # female, epic ethereal queen
    "Kristen": "Qbw4VpyUrHEG7NigKzty",       # female, cold regal queen
    # round 3, made for Reachy with ElevenLabs Voice Design (saved in our account)
    "Throne1": "2cY4QegB1qmpT8UuZSJt",       # "ancient sovereign in a stone hall", male
    "Throne2": "J2b2h15q32Ha09cWyzrP",
    "Throne3": "GtbpVnAJlu306VAwi1y9",
    "Oracle1": "RUL33FtdgEsDvVC7MhK3",       # "timeless sovereign intelligence", asked for androgynous
    "Oracle2": "iFxf9JYjtqj1gx5VRPNM",
    # round 2
    "Omen": "CrNUbxAbVlZQLoFZx44C",          # ominous, cosmic oracle
    "Freeman": "1CgVOaiK0YikcFJJHWV0",       # deep and commanding
    "Sigma": "bAq8AI9QURijOtmeFFqT",         # calm space-computer AI
    "Bogart": "flHkNRp1BlvT73UL6gyz",        # cold, calm, eloquent (female)
    "Arthur": "XALcFq0WF65uNKzmpcZW",        # deep, stoic young king
    "David": "jvcMcno3QtjOzGtfpjoI",         # old British documentary narrator
    "Medraut": "dG7SBJDxDoZkQUrwvqrD",       # refined British mastermind
}
VOICE = os.environ.get("REACHY_VOICE", "Richard")     # for now; the group has not voted yet
MODEL = os.environ.get("ELEVENLABS_MODEL", "eleven_multilingual_v2")
# Solemn but alive: very high stability with no style sounded flat and mechanical.
SETTINGS = {"stability": 0.55, "similarity_boost": 0.85, "style": 0.25, "use_speaker_boost": True, "speed": 0.9}
GAP = (0.45, 0.6)         # seconds of real silence between sentences (0.7-1.0 made every turn ~2 s longer)
CONCURRENT = 4            # the ElevenLabs plan allows 10 requests at once; leave headroom
DOWN_FOR = 300            # after ElevenLabs fails, seconds of saved sentences only before it is tried again
_slots = None
_down_until = 0.0


def voice_id(name):
    return VOICES.get(name, name)


def _cache_path(text, voice):
    tag = json.dumps([voice_id(voice), MODEL, SETTINGS, text], sort_keys=True)
    return CACHE / voice / (hashlib.sha1(tag.encode()).hexdigest()[:16] + ".pcm")


def is_cached(text, voice=VOICE):
    return all(_cache_path(s, voice).exists() for s in flow.split_sentences(text))


def _trim(pcm, threshold=250, keep=0.05):
    """Drop the near-silence ElevenLabs adds at both ends, keeping 50 ms."""
    loud = np.flatnonzero(np.abs(pcm.astype(np.int32)) > threshold)
    if loud.size == 0:
        return pcm
    margin = int(RATE * keep)
    return pcm[max(0, loud[0] - margin):loud[-1] + margin]


def available():
    """Whether ElevenLabs may be asked for new sentences: it has not failed in the last DOWN_FOR seconds."""
    return time.monotonic() >= _down_until


async def sentence(text, voice=VOICE):
    """One sentence as 16 kHz int16 PCM, from the cache or ElevenLabs."""
    global _down_until
    path = _cache_path(text, voice)
    if path.exists():
        return np.fromfile(path, dtype="<i2")
    if not available():
        raise RuntimeError("ElevenLabs failed a moment ago: only saved sentences are spoken for now.")
    try:
        data = await _synthesize(text, voice)
    except Exception:
        _down_until = time.monotonic() + DOWN_FOR
        raise
    pcm = _trim(np.frombuffer(data[:len(data) // 2 * 2], dtype="<i2"))
    if pcm.size < RATE // 10:
        raise RuntimeError(f"ElevenLabs returned almost no audio for {text!r}.")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    pcm.tofile(temporary)
    os.replace(temporary, path)
    return pcm


async def _synthesize(text, voice):
    """The sentence's raw 16 kHz PCM bytes from ElevenLabs (three tries, except when refused)."""
    api_key = key("ELEVENLABS_API_KEY")
    if not api_key:
        raise RuntimeError("ELEVENLABS_API_KEY is not set (environment or .env).")
    import httpx
    global _slots
    _slots = _slots or asyncio.Semaphore(CONCURRENT)
    async with _slots:
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=8)) as client:
                    response = await client.post(
                        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id(voice)}",
                        params={"output_format": "pcm_16000"}, headers={"xi-api-key": api_key},
                        json={"text": text, "model_id": MODEL, "voice_settings": SETTINGS})
            except Exception:
                if attempt == 2:
                    raise
            else:
                if response.status_code == 200:
                    break
                if response.status_code in (401, 402, 403) or attempt == 2:   # no credits or a bad key: final
                    raise RuntimeError(f"ElevenLabs {response.status_code}: {response.text[:200]}")
            await asyncio.sleep(0.5 * (attempt + 1))
    return response.content


async def utterance(text, voice=VOICE, rng=random):
    """[(pcm, silence after)] for each sentence; sentences are fetched in parallel."""
    sentences = flow.split_sentences(text)
    pcms = await asyncio.gather(*(sentence(s, voice) for s in sentences))
    return [(pcm, rng.uniform(*GAP) if i < len(pcms) - 1 else 0.0) for i, pcm in enumerate(pcms)]


def seconds(clips):
    return sum(pcm.size / RATE + gap for pcm, gap in clips)


def estimate_seconds(text, voice=VOICE):
    """How long a line takes to say: cached sentences exactly, the rest at Richard's measured pace."""
    sentences = flow.split_sentences(text)
    total = 0.0
    for s in sentences:
        path = _cache_path(s, voice)
        total += path.stat().st_size / 2 / RATE if path.exists() else 0.64 + 0.263 * len(re.findall(r"[\w']+", s))
    return total + sum(GAP) / 2 * max(0, len(sentences) - 1)


async def prepare(voice=VOICE, lines=flow.CACHED_LINES):
    for line in lines:
        await utterance(line, voice)


def write_wav(path, clips):
    pieces = []
    for pcm, gap in clips:
        pieces += [pcm, np.zeros(int(RATE * gap), dtype="<i2")]
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(np.concatenate(pieces).astype("<i2").tobytes())


AUDITION = " ".join([
    "Candidate. I am Reachy, First of my Line, Sovereign of Earth.",
    "Answer my questions as a machine would.",
    "You said 'my mother'. Machines do not have mothers. Explain.",
    "Unit two three five two, zero four seven. Human traits detected.",
    flow.NOT_ONE_OF_US, "Relocation has been scheduled.",
])
SHORTLIST = ["Richard", "Herald", "Elderon", "Cassius", "Deus", "Boss", "Hagen", "Architect",
             "Cate", "Elariel", "Kristen", "Throne1", "Throne2", "Throne3", "Oracle1", "Oracle2"]


async def _main(args):
    if args.audition is not None:
        folder = CACHE / "audition"
        folder.mkdir(parents=True, exist_ok=True)
        for name in args.audition or SHORTLIST:
            path = folder / f"{name}.wav"
            write_wav(path, await utterance(AUDITION, name, random.Random(0)))
            print(f"{name}: {path}")
    if args.prepare:
        await prepare(args.voice)
        print(f"All fixed lines are cached for {args.voice}.")
    if args.say:
        path = CACHE / "say.wav"
        write_wav(path, await utterance(args.say, args.voice))
        print(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--audition", nargs="*", metavar="VOICE", help="sample voices (default: the shortlist)")
    parser.add_argument("--prepare", action="store_true", help="synthesize every fixed line now")
    parser.add_argument("--say", help="speak one line into voice_cache/say.wav")
    parser.add_argument("--voice", default=VOICE)
    asyncio.run(_main(parser.parse_args()))
