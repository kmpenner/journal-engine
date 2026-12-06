"""Print the submission id whose meta.yml has issue_number == argv[1], or exit 1."""
import sys
from pathlib import Path
import yaml
n = int(sys.argv[1])
for m in Path("submissions").glob("*/meta.yml"):
    d = yaml.safe_load(m.read_text()) or {}
    if d.get("issue_number") == n:
        print(d["id"]); sys.exit(0)
sys.exit(1)
