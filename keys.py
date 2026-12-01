"""API keys from the environment or this folder's .env file (never logged)."""
import os
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent / ".env"


def key(name):
    """Return the key's value, or None if it is not set."""
    value = os.environ.get(name)
    if not value and ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip().removeprefix("export ").strip()
            if line.startswith(name + "="):
                value = line.split("=", 1)[1].split(" #")[0].strip().strip('"').strip("'")
    return value or None
