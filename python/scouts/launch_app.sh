#!/bin/bash
# Launch the Scouts backend and frontend. Press Ctrl+C to stop both.

cd "$(dirname "$0")" || exit 1

if [ -z "$OPENAI_API_KEY" ]; then
    echo "Error: the OPENAI_API_KEY environment variable is not set"
    echo "Set it with: export OPENAI_API_KEY='your-api-key-here'"
    exit 1
fi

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

echo "Scouts is starting at http://localhost:5173 (press Ctrl+C to stop)"

# If either one exits, stop the other
while kill -0 "$backend" 2>/dev/null && kill -0 "$frontend" 2>/dev/null; do
    sleep 1
done
echo "Scouts stopped unexpectedly"
exit 1
