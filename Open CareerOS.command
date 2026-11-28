#!/bin/zsh
# Double-click to open ResumeIQ, CareerOS and UniStudio. Your profiles and
# progress are saved in ./profile on this drive and reopen where you left off.
cd "$(dirname "$0")"
if ! lsof -ti tcp:8000 -sTCP:LISTEN >/dev/null 2>&1; then
  mkdir -p output
  nohup .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 > output/server.log 2>&1 &
  for i in {1..30}; do curl -s -o /dev/null http://127.0.0.1:8000/ && break; sleep 0.5; done
fi
open "http://127.0.0.1:8000/career"
