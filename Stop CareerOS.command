#!/bin/zsh
# Stops the local server. Everything you saved stays in ./profile.
pids=$(lsof -ti tcp:8000 -sTCP:LISTEN 2>/dev/null)
if [ -n "$pids" ]; then kill $pids && echo "CareerOS stopped."; else echo "CareerOS was not running."; fi
