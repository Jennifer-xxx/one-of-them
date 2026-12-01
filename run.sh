#!/bin/sh
# Run any project script with Reachy Mini Control's app environment.
#   ./run.sh run.py            start the show
#   ./run.sh run.py --check    check without a robot
#   ./run.sh rehearse.py       typed rehearsal
#   ./run.sh voice.py --audition
PY="$HOME/Library/Application Support/com.pollen-robotics.reachy-mini/apps_venv/bin/python"
[ -x "$PY" ] || { echo "Install Reachy Mini Control and its Conversation App first."; exit 1; }
cd "$(dirname "$0")" && exec "$PY" "$@"
