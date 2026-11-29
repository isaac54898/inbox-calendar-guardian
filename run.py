#!/usr/bin/env python3
"""Entry point — no install needed.

    python run.py run            # one unattended pass over the demo inbox
    python run.py kill           # activate the Kill Switch
    python run.py resume         # clear the Kill Switch
    python run.py status         # kill-switch state + last run
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from guardian.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
