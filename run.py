"""Start the show: Reachy (connected by USB cable) as the Sovereign, one candidate after another.

    ./run.sh run.py                start the show (stop with Ctrl-C)
    ./run.sh run.py --check        check persona, voice and backend without a robot
    ./run.sh run.py --voice Herald use another voice (see voice.py)
    ./run.sh run.py --style loose  how the conversation is steered: strict, loose or free (styles.py)
    ./run.sh run.py --evidence     the verdict names traits and quotes the candidate (off by default)
    ./run.sh run.py --faces        a face seen by the camera wakes Reachy too (off by default: a dark room)

Before starting: Reachy Mini Control open and Ready (USB), with no app running
in it. Reachy wakes for the escorts' phrase or the backstage panel
(http://127.0.0.1:7870), which can also end or cancel a visit, and change the
style, the evidence and the faces.
"""
import argparse
import asyncio
import sys
from pathlib import Path

import backend
import flow
import styles
import voice
import wake
from keys import key

RECORDS = backend.HERE / "records"


def check(voice_name):
    from reachy_mini_conversation_app.profile_store import read_profile_from_directory
    instance = backend.prepare_instance()
    read_profile_from_directory(backend.PROFILE, instance / "user_personalities" / backend.PROFILE)
    print(f"Persona: ok (story year {flow.YEAR}).")
    if not key("ELEVENLABS_API_KEY"):
        sys.exit("ELEVENLABS_API_KEY is missing from .env.")
    missing = [line for line in flow.CACHED_LINES if not voice.is_cached(line, voice_name)]
    print(f"Voice {voice_name}: " + ("all fixed lines cached." if not missing else
                                     f"{len(missing)} fixed lines not cached yet (run: ./run.sh voice.py --prepare)."))
    print("DeepSeek fallback: " + ("ready." if key("OPENROUTER_API_KEY") else "off (no OPENROUTER_API_KEY)."))
    problem = wake.problem()
    print(f'Wake phrase "{flow.WAKE_PHRASE}": ' + (f"off ({problem}; see wake.py)." if problem else "ready."))

    async def ask_backend():
        async with backend.TextSession("Reply with the single word: ready.") as session:
            await session.add("user", "Status?")
            return await session.reply()
    print(f"Reachy backend: replied {asyncio.run(ask_backend())!r}.")
    print("CHECK PASSED. No robot was contacted.")


def preflight():
    """Never fight another app for the robot."""
    import httpx
    try:
        with httpx.Client(trust_env=False, timeout=5) as client:
            status = client.get("http://localhost:8000/api/apps/current-app-status").json()
    except httpx.HTTPError:
        sys.exit("Cannot reach Reachy. Open Reachy Mini Control, connect by USB and wait for Ready.")
    if isinstance(status, dict) and str(status.get("state") or "").lower() in {"running", "starting", "stopping"}:
        sys.exit("Stop the app running in Reachy Mini Control, then start this again.")


def enable_motors(robot):
    """Torque on; a newer daemon may ignore the SDK request, so fall back to its own API."""
    import httpx
    try:
        robot.enable_motors()
    except Exception as exc:
        print(f"SDK motor enable failed ({type(exc).__name__}); trying the daemon.")
    try:
        with httpx.Client(trust_env=False, timeout=5) as client:
            status = client.get("http://localhost:8000/api/motors/status").json()
            if not isinstance(status, dict) or status.get("mode") != "enabled":
                client.post("http://localhost:8000/api/motors/set_mode/enabled").raise_for_status()
    except (httpx.HTTPError, ValueError) as exc:
        print(f"Could not confirm the motors are on ({exc}); enable them in Reachy Mini Control.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="check everything except the robot")
    parser.add_argument("--voice", default=voice.VOICE, help=f"one of {', '.join(voice.VOICES)} or a voice id")
    parser.add_argument("--style", choices=styles.STYLES, default="strict", help="how the conversation is steered")
    parser.add_argument("--evidence", action="store_true", help="the verdict names traits and quotes the candidate")
    parser.add_argument("--faces", action="store_true", help="a face seen by the camera wakes Reachy too")
    parser.add_argument("--records", type=Path, default=RECORDS, help="where conversations are saved")
    args = parser.parse_args()

    backend.load_official_runtime()
    if args.check:
        return check(args.voice)
    import panel
    import sovereign
    sovereign.install(args.records, args.voice, args.style, args.evidence, args.faces)
    instance = backend.prepare_instance()
    preflight()

    from reachy_mini import ReachyMini
    from reachy_mini_conversation_app.main import run
    from reachy_mini_conversation_app.utils import parse_args
    from body import SafeRobot
    argv, sys.argv = sys.argv, [sys.argv[0], "--no-camera"]    # the model never sees the camera
    try:
        app_args, _ = parse_args()
    finally:
        sys.argv = argv
    address = panel.serve(lambda: sovereign.running)
    phrase = wake.problem() is None
    wakes = ["a face"] * args.faces + [f'"{flow.WAKE_PHRASE}"'] * phrase + ["the panel"]
    print(f"The Sovereign wakes for {' or '.join(wakes)}. Voice: {args.voice}. Style: {args.style}. "
          f"Evidence in the verdict: {'on' if args.evidence else 'off'}.")
    if not phrase:
        print(f"Warning: the wake phrase is off ({wake.problem()}; see wake.py).")
    print(f"Backstage panel: {address} (keep it out of the visitors' view). Ctrl-C to stop.")
    with ReachyMini(host="localhost", connection_mode="localhost_only", automatic_body_yaw=False) as robot:
        guarded = SafeRobot(robot)
        enable_motors(guarded)
        run(app_args, robot=guarded, instance_path=str(instance))


if __name__ == "__main__":
    main()
