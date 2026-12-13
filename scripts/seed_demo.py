"""Fill an empty database with demo data. The app also does this at startup.

--refresh checks the demo claims again with live AI and rewrites data/demo_claims.json.
"""

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from claimshield import config, seed  # noqa: E402

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="make new AI calls")
    if parser.parse_args().refresh:
        with tempfile.TemporaryDirectory() as folder:
            config.DB_PATH = Path(folder) / "demo.db"
            seed.record_demo_claims()
    else:
        print("Demo data added." if seed.ensure_seeded() else "The database already has claims.")
