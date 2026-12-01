"""The official Reachy Mini Conversation App, used as a library.

It provides speech recognition, the language model (Pollen's hosted Hugging
Face realtime backend), the microphone/speaker loop and head movement. This
module loads it, installs the Sovereign persona into a private app instance,
and opens text-only sessions for the typed rehearsal.
"""
import importlib.metadata
import json
import site
from pathlib import Path
from types import SimpleNamespace

import flow

HERE = Path(__file__).resolve().parent
APP_VERSION = "1.1.1"
PROFILE = "sovereign"
INSTANCE = HERE / ".instance"


def load_official_runtime():
    """Make the Conversation App importable (it lives in Reachy Mini Control's apps_venv)."""
    try:
        import reachy_mini_conversation_app  # noqa: F401
    except ImportError:
        root = Path.home() / "Library/Application Support/com.pollen-robotics.reachy-mini/apps_venv/lib"
        candidates = sorted(root.glob("python*/site-packages"))
        if not candidates:
            raise RuntimeError("Install the Conversation App in Reachy Mini Control first.")
        site.addsitedir(str(candidates[-1]))
    version = importlib.metadata.version("reachy_mini_conversation_app")
    if version != APP_VERSION:
        raise RuntimeError(f"Checked against Conversation App {APP_VERSION}; installed: {version}.")


def profile_text():
    return (HERE / "persona/profile.md").read_text(encoding="utf-8").replace("{YEAR}", flow.YEAR)


def instructions():
    """The persona without its front matter: what the model is told."""
    return profile_text().split("+++", 2)[2].strip()


def prepare_instance():
    """A private app instance holding only the Sovereign persona; the stock app is untouched."""
    folder = INSTANCE / "user_personalities" / PROFILE
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "profile.md").write_text(profile_text(), encoding="utf-8")
    settings = {
        "startup_settings.json": {"profile": f"user_personalities/{PROFILE}", "voice": "Aiden"},
        "settings.json": {"version": 1, "memory_enabled": False, "camera_enabled": False, "language": "en"},
    }
    for name, payload in settings.items():
        (INSTANCE / name).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return INSTANCE


def _no_robot():
    def status(wait=False):
        raise ConnectionError("no robot")
    return SimpleNamespace(reachy_mini=SimpleNamespace(client=SimpleNamespace(get_status=status)),
                           movement_manager=SimpleNamespace(set_speaking=lambda *_: None,
                                                            set_listening=lambda *_: None))


def message_item(role, text):
    """A line for the backend's conversation: what Reachy said (assistant), or anything else."""
    kind = "output_text" if role == "assistant" else "input_text"
    return {"type": "message", "role": role, "content": [{"type": kind, "text": text}]}


class TextSession:
    """A text-only conversation with the Reachy backend (used by run.py --check and the rehearsal)."""

    def __init__(self, instructions_text):
        self.instructions = instructions_text
        self.connection = None
        self._manager = None

    async def __aenter__(self):
        load_official_runtime()
        from reachy_mini_conversation_app.huggingface_realtime import HuggingFaceRealtimeHandler
        handler = HuggingFaceRealtimeHandler(_no_robot())
        client = await handler._build_realtime_client()
        query = handler._realtime_connect_query
        self._manager = client.realtime.connect(**({"extra_query": query} if query else {}))
        self.connection = await self._manager.__aenter__()
        await self.connection.session.update(session={
            "type": "realtime", "instructions": self.instructions, "output_modalities": ["text"],
            "tools": [], "tool_choice": "none"})
        return self

    async def __aexit__(self, *exc):
        await self._manager.__aexit__(*exc)

    async def add(self, role, text):
        await self.connection.conversation.item.create(item=message_item(role, text))

    async def reply(self, **response):
        await self.connection.response.create(response={"output_modalities": ["text"], **response})
        text = ""
        while True:
            event = await self.connection.recv()
            if event.type == "response.output_text.done":
                text = event.text
            elif event.type == "error":
                raise RuntimeError(f"Backend error: {getattr(event.error, 'message', event.error)}")
            elif event.type == "response.done":
                return text
