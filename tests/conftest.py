import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import os
# Tests run against a fixture journal, never a live one.
os.environ.setdefault("JOURNAL_ROOT", str(ROOT / "tests" / "fixtures" / "journal"))
