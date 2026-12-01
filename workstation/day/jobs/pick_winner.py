"""Best new model for the follow-up tests, from results\\vlm\\new_models: the highest RefDrone balanced score
(mean of acc@0.5 on samples with a target and "not found" rate on samples without one, so a model that
says "found" to everything does not win), among models whose median latency is at most 1.5x that of
qwen3-vl:4b-instruct (the current drone model)."""
import json
import sys

REF = "qwen3-vl:4b-instruct"
try:
    s = [x for x in json.load(open(sys.argv[1])) if x["task"] == "refdrone:test" and x.get("acc_iou50") is not None]
except (OSError, ValueError):
    s = []
ref = next((x for x in s if x["model"] == REF), None)
lim = 1.5 * ref["latency_s_median"] if ref else 3.0


def bal(x):
    return (x["acc_iou50"] + (x.get("no_target_correct") or 0.0)) / 2


cand = [x for x in s if x["model"] != REF and x.get("latency_s_median", 99) <= lim]
for x in sorted(s, key=bal, reverse=True):
    print(f"  {x['model']:24s} balanced {bal(x):.3f}  acc {x['acc_iou50']:.3f}  no-target {x.get('no_target_correct')}  lat {x.get('latency_s_median'):.2f}", file=sys.stderr)
best = max(cand, key=bal, default=None)
print(best["model"] if best else "qwen3.5:4b")
