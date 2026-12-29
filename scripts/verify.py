"""Run offline contract, differential, and CLI tests using this Python."""
import os
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parent.parent
env = dict(os.environ, PYTHONPATH=str(root / "src"), PYTHONDONTWRITEBYTECODE="1")
raise SystemExit(subprocess.call([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
                                 cwd=root, env=env))
