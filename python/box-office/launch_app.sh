#!/bin/bash
# Launch the Box Office backend and frontend. Press Ctrl+C to stop both.
# The backend needs Postgres: set DBOS_DATABASE_URL, or it uses
# postgresql+psycopg://postgres:dbos@localhost:5432/box_office

cd "$(dirname "$0")" || exit 1

echo "Installing dependencies..."
uv sync --quiet || exit 1
(cd frontend && npm install --no-audit --no-fund --silent) || exit 1

stop() {
    trap - INT TERM EXIT
    kill "$backend" "$frontend" 2>/dev/null
    wait 2>/dev/null
}
trap 'stop; exit 0' INT TERM
trap stop EXIT

uv run python main.py &
backend=$!
(cd frontend && exec node_modules/.bin/vite) &
frontend=$!

echo "The Box Office is starting at http://localhost:5173 (press Ctrl+C to stop)"

# If either one exits, stop the other
while kill -0 "$backend" 2>/dev/null && kill -0 "$frontend" 2>/dev/null; do
    sleep 1
done
echo "The Box Office stopped unexpectedly"
exit 1
