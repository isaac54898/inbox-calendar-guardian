#!/usr/bin/env bash
# Full demo: normal run, Kill Switch working, status. No install needed.
set -e
cd "$(dirname "$0")"

echo "== 1. Normal run (6 demo emails) =="
python3 run.py run

echo
echo "== 2. Kill Switch: activate, run (must stop), resume =="
python3 run.py kill --reason "demo: kill switch check"
python3 run.py run
python3 run.py resume

echo
echo "== 3. Run again after resume =="
python3 run.py run

echo
echo "== 4. Status + traces =="
python3 run.py status
ls traces/
