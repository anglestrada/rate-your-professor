#!/usr/bin/env bash
# Starts the Flask pages on Artemis in a tmux session called "flask".
# php/app.php forwards to it, so they show up at .../ryp/app.php/
#   ./run_flask.sh          start (or say it's already running)
#   ./run_flask.sh stop     stop it
#   ./run_flask.sh restart  restart after a git pull
set -e
cd "$(dirname "$0")"
PORT="${FLASK_PORT:-5134}"
SESSION=flask

running() { tmux has-session -t "$SESSION" 2>/dev/null; }

case "${1:-start}" in
  stop)
    running && tmux kill-session -t "$SESSION" && echo "Stopped." || echo "Not running."
    exit 0 ;;
  restart)
    running && tmux kill-session -t "$SESSION" ;;
  start) ;;
  *) echo "usage: $0 [start|stop|restart]"; exit 1 ;;
esac

if running; then
  echo "Already running. Use '$0 restart' to restart, or 'tmux attach -t $SESSION' to see it."
  exit 0
fi

if [ ! -f .env ]; then
  echo "Missing .env. Copy .env.example to .env and fill it in first."
  exit 1
fi

# Check before starting so another user's server cannot pass our health check.
if ! python3 - "$PORT" <<'PY'
import socket
import sys

try:
    port = int(sys.argv[1])
    if not 1 <= port <= 65535:
        raise ValueError
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", port))
except (OSError, ValueError):
    sys.exit(1)
PY
then
  echo "Port $PORT is unavailable. Choose a free FLASK_PORT and match it in php/config.php."
  exit 1
fi

if [ ! -x .venv/bin/flask ]; then
  echo "Setting up .venv (first run only)..."
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi

tmux new-session -d -s "$SESSION" \
  ".venv/bin/flask --app flask_app/app.py run --host 127.0.0.1 --port $PORT"
sleep 2
if running && curl --fail --silent --show-error --max-time 5 -o /dev/null \
    "http://127.0.0.1:$PORT/static/style.css" && running; then
  echo "Flask is running on port $PORT."
else
  echo "Flask didn't start. Run 'tmux attach -t $SESSION' to see the error."
  exit 1
fi
