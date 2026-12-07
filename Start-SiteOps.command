#!/bin/bash
cd "$(dirname "$0")" || exit 1
if [ -x .venv/bin/python ]; then
  .venv/bin/python start.py "$@"
  result=$?
elif command -v python3 >/dev/null 2>&1; then
  python3 start.py "$@"
  result=$?
else
  echo "Install Python 3.10 or newer from https://www.python.org/downloads/ and try again."
  result=1
fi
if [ "$result" -ne 0 ]; then
  read -r -p "Press Enter to close…"
fi
exit "$result"
