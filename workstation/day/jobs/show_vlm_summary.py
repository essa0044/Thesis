"""Print one line per model/task from a bench_grounding summary.json."""
import json
import sys

for x in json.load(open(sys.argv[1])):
    f = lambda k: (None if x.get(k) is None else round(x[k], 3) if isinstance(x[k], float) else x[k])  # noqa: E731
    print(f"{x['model']:24s} {x['task']:14s} api={x.get('api', 'openai'):6s} n={x.get('n')} acc@0.5={f('acc_iou50')} "
          f"centre-in={f('centre_in_box')} no-target-ok={f('no_target_correct')} lat={f('latency_s_median')}s "
          f"coords={x.get('coords')} valid={f('valid_rate')} thinking={x.get('thinking_answers')} errors={x.get('errors')}")
