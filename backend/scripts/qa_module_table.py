import collections
import json
from pathlib import Path

docs = Path("../docs")
api = json.loads((docs / "qa_results.json").read_text(encoding="utf-8"))
ui = json.loads((docs / "qa_ui_checks.json").read_text(encoding="utf-8"))["checks"]

counts = collections.defaultdict(collections.Counter)
for row in api + ui:
    counts[row["module"]].update([row["status"]])

print("| Module | PASS | FAIL | BLOCKED | NOT TESTED | Total |")
print("| --- | ---: | ---: | ---: | ---: | ---: |")
for module, c in sorted(counts.items()):
    print(
        f"| {module} | {c['PASS']} | {c['FAIL']} | {c['BLOCKED']} | "
        f"{c['NOT TESTED']} | {sum(c.values())} |"
    )
