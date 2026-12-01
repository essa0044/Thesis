#!/usr/bin/env python3
"""Region grounding as in "VLN on the Fly" (IMAV 2026): the model does not draw a box, it names one of nine
regions of a 3 x 3 grid (the grid is only described in the prompt, not drawn), with a confidence, or says
the target is not visible. Same samples and loaders as bench_grounding.py.

    python scripts/bench_grid.py --data ..\\data --out ..\\results\\vlm\\grid --models qwen3-vl:4b-instruct \\
        --tasks refdrone:test grefcoco:val --n 1000

Scores, per task:
  region_acc        target present: the chosen cell contains the centre of a ground-truth box
  region_overlap    target present: the chosen cell overlaps a ground-truth box (lenient)
  miss_rate         target present: the model said "not visible"
  no_target_correct target absent (gRefCOCO / RefDrone no-target expressions): it said "not visible"
  acc_conf>=t / coverage_conf>=t   region_acc among answers with confidence >= t, and the share of
                    present-target samples that reach t (the consensus/threshold gate of the paper)
  box_cell_acc      for comparison, if --box-cache is given: the cell of the centre of the box the same
                    model drew in the full-image step of bench_zoom.py (same samples, same uids)
"""
import _path  # noqa: F401
import argparse
import base64
import io
import json
import os
import re
import sys
import time
import urllib.error

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_grounding as bg  # noqa: E402
import bench_zoom as bz  # noqa: E402
from neurodrone.vlm import encode_jpeg  # noqa: E402

REGIONS = ["top-left", "top-center", "top-right", "middle-left", "center", "middle-right",
           "bottom-left", "bottom-center", "bottom-right"]
PROMPT = ('Find "{e}" in this image. Think of the image as a 3x3 grid of nine regions: top-left, top-center, '
          'top-right, middle-left, center, middle-right, bottom-left, bottom-center, bottom-right. '
          'Answer with ONLY a JSON object: {{"region": "<region name>", "confidence": <number from 0 to 1>}} '
          'for the region that contains the centre of the described object, or {{"region": "not visible"}} '
          'if no object matching the description is in the image.')
THRESHOLDS = (0.5, 0.7, 0.9)


def _norm(t: str) -> str:
    t = t.lower().replace("_", "-").replace("centre", "center")
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\bupper\b", "top", t)
    t = re.sub(r"\blower\b", "bottom", t)
    t = re.sub(r"\b(top|middle|bottom) (left|center|right)\b", r"\1-\2", t)
    t = t.replace("middle-center", "center").replace("center-center", "center")
    t = re.sub(r"\b(left|right)-(top|bottom)\b", r"\2-\1", t)
    t = re.sub(r"\bcenter-(left|right)\b", r"middle-\1", t)
    t = re.sub(r"\b(left|right)-(middle|center)\b", r"middle-\1", t)
    t = re.sub(r"\b(top|bottom)-middle\b", r"\1-center", t)
    return t


def parse(text: str):
    """-> (valid, region index or None for not visible, confidence or None)."""
    t = re.sub(r"<think>.*?(?:</think>|$)", " ", text or "", flags=re.S)
    m = re.search(r'"region"\s*:\s*"([^"]*)"', t, flags=re.I)
    cand = _norm(m.group(1) if m else t)
    conf = None
    mc = re.search(r'"confidence"\s*:\s*"?([0-9]*\.?[0-9]+)', t, flags=re.I)
    if mc:
        conf = float(mc.group(1))
        if conf > 1.0:  # a percentage
            conf = conf / 100.0
    if re.search(r"not visible|not found|not in the image|none|absent", cand):
        return True, None, conf
    for i, r in sorted(enumerate(REGIONS), key=lambda x: -len(x[1])):  # longest first: "top-center" before "center"
        if re.search(r"(?<![a-z-])" + re.escape(r) + r"(?![a-z-])", cand):
            return True, i, conf
    return False, None, conf


def cell_of(x: float, y: float) -> int:
    return min(2, int(y * 3)) * 3 + min(2, int(x * 3))


def cell_box(i: int):
    r, c = divmod(i, 3)
    return (c / 3, r / 3, (c + 1) / 3, (r + 1) / 3)


def overlaps(a, b) -> bool:
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


class GridClient(bg.Client):
    def ask_grid(self, jpeg: bytes, expr: str) -> dict:
        b64 = base64.b64encode(jpeg).decode()
        text = PROMPT.format(e=expr.replace('"', "'"))
        t0 = time.monotonic()
        if self.api == "native":
            body = {"model": self.model, "messages": [{"role": "user", "content": text, "images": [b64]}], "stream": False,
                    "options": {"temperature": 0, "num_predict": self.max_tokens}}
            if self.think_flag:
                body["think"] = False
            try:
                data = self._post(body)
            except urllib.error.HTTPError as e:  # a model without the think flag: once more without it
                msg = e.read().decode(errors="replace") if hasattr(e, "read") else ""
                if e.code == 400 and "think" in msg.lower() and self.think_flag:
                    self.think_flag = False
                    body.pop("think", None)
                    t0 = time.monotonic()
                    data = self._post(body)
                else:
                    raise urllib.error.HTTPError(e.url, e.code, f"{e.reason} {msg[:300]}", e.headers, None) from None
            m = data.get("message") or {}
            return dict(text=m.get("content") or "", latency_s=time.monotonic() - t0, prompt_tokens=data.get("prompt_eval_count"),
                        completion_tokens=data.get("eval_count"))
        body = {"model": self.model, "temperature": 0, "max_tokens": self.max_tokens, "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}, {"type": "text", "text": text}]}]}
        data = self._post(body)
        return dict(text=data["choices"][0]["message"].get("content") or "", latency_s=time.monotonic() - t0)


def box_cells(cache_path: str, coords_hint=None):
    """uid -> cell of the full-image box answer stored by bench_zoom (None: not found / invalid)."""
    out = {}
    if not cache_path or not os.path.exists(cache_path):
        return out
    rows = [json.loads(line) for line in open(cache_path, encoding="utf-8") if line.strip()]
    for r in rows:
        if r.get("step") != "full" or r.get("error"):
            continue
        out[r["uid"]] = r
    return out


def summarise(rows, box_rows=None, coords="norm1000"):
    pres = [r for r in rows if r["boxes"]]
    absent = [r for r in rows if not r["boxes"]]
    valid = [r for r in rows if r["valid"]]
    s = dict(n=len(rows), n_present=len(pres), n_absent=len(absent), valid_rate=len(valid) / max(1, len(rows)))

    def hit(r):
        if r["cell"] is None:
            return False
        return any(cell_of((g[0] + g[2]) / 2, (g[1] + g[3]) / 2) == r["cell"] for g in r["boxes"])

    def ovl(r):
        return r["cell"] is not None and any(overlaps(cell_box(r["cell"]), g) for g in r["boxes"])
    if pres:
        s["region_acc"] = float(np.mean([hit(r) for r in pres]))
        s["region_overlap"] = float(np.mean([ovl(r) for r in pres]))
        s["miss_rate"] = float(np.mean([r["valid"] and r["cell"] is None for r in pres]))
        s["has_confidence"] = float(np.mean([r["conf"] is not None for r in pres if r["cell"] is not None])) if any(r["cell"] is not None for r in pres) else None
        for t in THRESHOLDS:
            ok = [r for r in pres if r["cell"] is not None and (r["conf"] or 0) >= t]
            s[f"coverage_conf>={t}"] = len(ok) / len(pres)
            s[f"acc_conf>={t}"] = float(np.mean([hit(r) for r in ok])) if ok else None
    if absent:
        s["no_target_correct"] = float(np.mean([r["valid"] and r["cell"] is None for r in absent]))
        for t in THRESHOLDS:  # with a confidence gate, a low-confidence false find counts as "not visible"
            s[f"no_target_correct_conf>={t}"] = float(np.mean([r["valid"] and (r["cell"] is None or (r["conf"] or 0) < t) for r in absent]))
    lat = [r["latency_s"] for r in rows if np.isfinite(r["latency_s"])]
    s["latency_s_median"] = float(np.median(lat)) if lat else None
    s["latency_s_p95"] = float(np.percentile(lat, 95)) if lat else None
    if box_rows:
        hits, n = 0, 0
        for r in pres:
            b = box_rows.get(r["uid"])
            if b is None:
                continue
            v, f, box = bz.parsed(b["text"], tuple(b["sent"]), coords)
            n += 1
            if v and f and box is not None:
                c = cell_of((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
                hits += any(cell_of((g[0] + g[2]) / 2, (g[1] + g[3]) / 2) == c for g in r["boxes"])
        s["box_cell_acc"] = hits / n if n else None
        s["box_cell_n"] = n
        lat_b = [box_rows[r["uid"]]["latency_s"] for r in rows if r["uid"] in box_rows and np.isfinite(box_rows[r["uid"]]["latency_s"])]
        s["box_latency_s_median"] = float(np.median(lat_b)) if lat_b else None
    return s


def run(client, model, task, samples, get_img, a):
    tag = f"{model.replace(':', '_').replace('/', '_')}__{task.replace(':', '_')}__{a.max_side}"
    cache = bz.Cache(os.path.join(a.out, tag + ".jsonl"))
    rows = []
    from PIL import Image
    for i, s in enumerate(samples):
        def ask(s=s):
            img = np.asarray(Image.open(io.BytesIO(get_img(s["image_key"]))).convert("RGB"))
            jpeg, sent = encode_jpeg(img, max_side=a.max_side, quality=90)
            return dict(client.ask_grid(jpeg, s["expr"]), sent=list(sent))
        r = cache.get(s["uid"], "grid", ask)
        if r.get("error"):
            continue
        v, cell, conf = parse(r["text"])
        if i >= a.calib:  # same scored samples as bench_grounding / bench_zoom (the first --calib are skipped)
            rows.append(dict(uid=s["uid"], boxes=s["boxes"], valid=v, cell=cell, conf=conf, latency_s=r["latency_s"]))
        if (i + 1) % 50 == 0:
            print(f"  {model} {task}: {i + 1}/{len(samples)}", flush=True)
    box_rows = None
    coords = "norm1000"
    if a.box_cache:
        p = os.path.join(a.box_cache, f"{model.replace(':', '_').replace('/', '_')}__{task.replace(':', '_')}__native.jsonl")
        box_rows = box_cells(p)
        sf = os.path.join(a.box_cache, "summary.json")
        if os.path.exists(sf):  # the coordinate convention bench_zoom chose for this model and task
            for x in json.load(open(sf)):
                if x.get("model") == model and x.get("task") == task and x.get("strategy") == "full":
                    coords = x.get("coords", coords)
    summ = summarise(rows, box_rows, coords)
    summ.update(model=model, task=task, max_side=a.max_side, errors=sum(1 for s in samples if cache.d.get((s["uid"], "grid")) is None))
    return summ


def main(argv=None, client_factory=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--tasks", nargs="+", default=["refdrone:test", "grefcoco:val"])
    ap.add_argument("--n", type=int, default=1000)
    ap.add_argument("--calib", type=int, default=50, help="skipped at the start so the scored samples match bench_zoom")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--max-side", type=int, default=1024)
    ap.add_argument("--api", choices=["openai", "native"], default="native")
    ap.add_argument("--base-url", default="http://127.0.0.1:11434/v1")
    ap.add_argument("--max-tokens", type=int, default=64)
    ap.add_argument("--box-cache", default=None, help="bench_zoom output folder, for box_cell_acc")
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    sumfile = os.path.join(a.out, "summary.json")
    summaries = json.load(open(sumfile)) if os.path.exists(sumfile) else []
    for task in a.tasks:
        ds, split = task.split(":")
        samples, get_img = bg.LOADERS[ds](a.data, split, a.n + a.calib, a.seed)
        print(f"{task}: {len(samples)} samples", flush=True)
        for model in a.models:
            client = (client_factory or (lambda m: GridClient(a.base_url, m, a.max_tokens, api=a.api)))(model)
            s = run(client, model, task, samples, get_img, a)
            summaries = [x for x in summaries if not (x["model"] == model and x["task"] == task and x["max_side"] == a.max_side)]
            summaries.append(s)
            json.dump(summaries, open(sumfile, "w"), indent=1)
            f = lambda k: None if s.get(k) is None else round(s[k], 3)  # noqa: E731
            print(f"== {model:22s} {task:14s} grid  region={f('region_acc')} overlap={f('region_overlap')} miss={f('miss_rate')} "
                  f"no-target-ok={f('no_target_correct')} acc@conf0.7={f('acc_conf>=0.7')} cov@0.7={f('coverage_conf>=0.7')} "
                  f"box-cell={f('box_cell_acc')} lat={f('latency_s_median')}s (box {f('box_latency_s_median')}s)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
