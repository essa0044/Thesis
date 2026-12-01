"""Print the first raw answers of a bench_grounding .jsonl (to check the box format of a new model)."""
import glob
import json
import sys

files = glob.glob(sys.argv[1])
rows = [json.loads(l) for l in open(files[0], encoding="utf-8")] if files else []
if not rows:
    print("    (no answers file)", sys.argv[1])
for r in rows[: int(sys.argv[2]) if len(sys.argv) > 2 else 3]:
    print("    answer:", repr(r.get("text", ""))[:200], "| error:", (r.get("error") or "")[:200], "| thinking chars:", r.get("thinking_chars"))
