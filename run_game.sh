#!/bin/bash
# run_game.sh — launch the V5 RPG in your browser.
# Starts the local game server (LLM calls go to the llama.cpp server)
# and opens the game page. Close the terminal window to quit.
cd "$(dirname "$0")"
PORT="${1:-8765}"
echo "V5 RPG — http://localhost:$PORT"
python3 web_server.py "$PORT" &
SERVER_PID=$!
trap "kill $SERVER_PID 2>/dev/null" EXIT
# Open the browser once the server answers
for i in $(seq 1 30); do
    if curl -s -o /dev/null http://localhost:$PORT/state; then
        (xdg-open http://localhost:$PORT || open http://localhost:$PORT) >/dev/null 2>&1
        break
    fi
    sleep 0.5
done
wait $SERVER_PID
