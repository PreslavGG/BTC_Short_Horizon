#!/bin/zsh
# Supervisor: keeps the collector alive; keeps the Mac awake while it runs.
cd "$(dirname "$0")"
while true; do
  caffeinate -i uv run python -m collector --no-display
  rc=$?
  echo "$(date) collector exited rc=$rc" >> supervisor.log
  [ $rc -eq 0 ] && break   # clean exit (Ctrl-C / SIGTERM) -> stop
  sleep 3
done
