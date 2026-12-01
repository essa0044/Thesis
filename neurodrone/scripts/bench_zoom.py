#!/usr/bin/env python3
"""Two-step grounding strategies on top of bench_grounding.py (same samples, prompts, client, scoring).

    python scripts/bench_zoom.py --data ..\\data --out ..\\results\\vlm\\zoom --api native \\
        --models qwen3-vl:4b-instruct --tasks refdrone:test grefcoco:val --n 1000

Every sample is first asked on the full image (the baseline, step 1). Then, per strategy:
  zoom     if step 1 found the target: ask again on a crop around that box (3x the box, at least 35 %
           of the image side, enlarged to the full input size) and map the new box back; if the crop
           answer is "not found" or unreadable, keep the step-1 box. Aim: tighter boxes on small objects.
  confirm  if step 1 found the target: show only that box (+30 % margin) and ask yes/no whether it is
           the described object; "no" turns the answer into "not found". Aim: fewer false finds on
           expressions whose target is absent (RefDrone / gRefCOCO no-target samples).
  tiles    if step 1 said "not found": ask on four overlapping quarter tiles (60 % of each side); the
           first tile that finds it gives the answer. Aim: recover small targets the model missed;
           the price shows up as false finds on no-target samples.
  tiles_confirm  as tiles, but a box found only in a tile must pass the yes/no check of confirm (the
           step-1 answer is kept as it is). Aim: keep the recovered targets, drop the tile false finds.
The latency of a strategy is the sum of its requests. The coordinate convention is chosen per model on
the calibration samples of step 1 and used for every step.
"""
import _path  # noqa: F401
import argparse
import io
import json
import os
import re
import sys
import time
import urllib.request

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_grounding as bg  # noqa: E402
from neurodrone.vlm import encode_jpeg  # noqa: E402

STRATEGIES = ("zoom", "confirm", "tiles", "tiles_confirm")
CONFIRM_PROMPT = ('Does this image show "{e}"? It must match every detail of the description. '
                  'Answer with ONLY one word: yes or no.')


def crop_box(img, box, scale=3.0, min_frac=0.35):
    """Square-ish region around a normalised box: scale x its size, at least min_frac of each image side."""
    H, W = img.shape[:2]
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    w = min(1.0, max(min_frac, scale * (box[2] - box[0])))
    h = min(1.0, max(min_frac, scale * (box[3] - box[1])))
    x0 = min(max(0.0, cx - w / 2), 1.0 - w)
    y0 = min(max(0.0, cy - h / 2), 1.0 - h)
    return (x0, y0, x0 + w, y0 + h)


def margin_box(box, m=0.3):
    w, h = box[2] - box[0], box[3] - box[1]
    return (max(0.0, box[0] - m * w), max(0.0, box[1] - m * h), min(1.0, box[2] + m * w), min(1.0, box[3] + m * h))


def tiles(f=0.6):
    return [(x, y, x + f, y + f) for y in (0.0, 1.0 - f) for x in (0.0, 1.0 - f)]


def cut(img, reg, max_side):
    """Pixels of region reg (normalised) of img, enlarged so the longest side is max_side (the model then
    sees the region at its full input resolution), JPEG-encoded. Returns (jpeg, sent_size)."""
    H, W = img.shape[:2]
    x0, y0, x1, y1 = int(round(reg[0] * W)), int(round(reg[1] * H)), int(round(reg[2] * W)), int(round(reg[3] * H))
    sub = img[y0:max(y1, y0 + 2), x0:max(x1, x0 + 2)]
    h, w = sub.shape[:2]
    s = max_side / max(h, w)
    if s > 1:
        from PIL import Image
        sub = np.asarray(Image.fromarray(sub).resize((max(2, round(w * s)), max(2, round(h * s))), Image.BICUBIC))
    return encode_jpeg(sub, max_side=max_side, quality=90)


def to_full(box, reg):
    w, h = reg[2] - reg[0], reg[3] - reg[1]
    return [reg[0] + box[0] * w, reg[1] + box[1] * h, reg[0] + box[2] * w, reg[1] + box[3] * h]


def sc_box(found, box, gt, valid=True):
    """bench_grounding.score-style result for a final (normalised) box."""
    if not valid:
        return dict(valid=False, found=None, iou=0.0, centre_in=False, x_err=None, box=None)
    if not found or box is None:
        return dict(valid=True, found=False, iou=0.0, centre_in=False, x_err=None, box=None)
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return dict(valid=True, found=True, iou=max((bg.iou(box, g) for g in gt), default=0.0),
                centre_in=any(g[0] <= cx <= g[2] and g[1] <= cy <= g[3] for g in gt),
                x_err=min((abs(cx - (g[0] + g[2]) / 2) for g in gt), default=None), box=box, cx=cx, cy=cy)


def parsed(text, sent, coords):
    """(valid, found, box) of an answer, box normalised to the image that was sent."""
    s = bg.score(text, sent, coords, [])
    if not s["valid"]:
        return False, None, None
    if not s["found"]:
        return True, False, None
    if s["box"] is None:  # a bare point: a small box around it
        return True, True, [s["cx"] - 0.02, s["cy"] - 0.02, s["cx"] + 0.02, s["cy"] + 0.02]
    return True, True, s["box"]


def yes_no(text):
    m = re.search(r"\b(yes|no)\b", re.sub(r"<think>.*?(?:</think>|$)", " ", text or "", flags=re.S).lower())
    return None if m is None else m.group(1) == "yes"


class Cache:
    """Answers stored as JSON lines keyed by (uid, step); errors are asked again on the next run."""

    def __init__(self, path):
        self.path, self.d = path, {}
        if os.path.exists(path):
            for line in open(path, encoding="utf-8"):
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not r.get("error"):
                    self.d[(r["uid"], r["step"])] = r
        self.f = open(path, "a", encoding="utf-8")

    def get(self, uid, step, fn):
        k = (uid, step)
        if k not in self.d:
            try:
                res = fn()
            except Exception as e:  # noqa: BLE001  recorded, retried next run
                res = dict(text="", latency_s=float("nan"), error=repr(e)[:400])
            r = dict(res, uid=uid, step=step)
            self.f.write(json.dumps(r) + "\n")
            self.f.flush()
            if r.get("error"):
                return r
            self.d[k] = r
        return self.d[k]


def run_model_task(client, model, task, samples, get_img, a):
    tag = f"{model.replace(':', '_').replace('/', '_')}__{task.replace(':', '_')}__{a.api}"
    cache = Cache(os.path.join(a.out, tag + ".jsonl"))
    imgs = {}

    def img_of(s):
        if s["image_key"] not in imgs:
            from PIL import Image
            imgs.clear()  # one image at a time in memory (samples are grouped by image in most loaders)
            imgs[s["image_key"]] = np.asarray(Image.open(io.BytesIO(get_img(s["image_key"]))).convert("RGB"))
        return imgs[s["image_key"]]

    # step 1: the full image
    first = {}
    for i, s in enumerate(samples):
        def ask_full(s=s):
            jpeg, sent = encode_jpeg(img_of(s), max_side=a.max_side, quality=90)
            return dict(client.ask(jpeg, s["expr"], a.prompt), sent=list(sent))
        first[s["uid"]] = cache.get(s["uid"], "full", ask_full)
        if (i + 1) % 50 == 0:
            print(f"  {model} {task}: step 1 {i + 1}/{len(samples)}", flush=True)
    ok = [s for s in samples if not first[s["uid"]].get("error")]
    calib = [s for s in ok[: a.calib] if s["boxes"]]
    coords, best = "norm1000", -1.0
    for c in bg.COORD_CANDIDATES:
        m = float(np.mean([bg.score(first[s["uid"]]["text"], tuple(first[s["uid"]]["sent"]), c, s["boxes"])["iou"] for s in calib])) if calib else 0.0
        if m > best:
            coords, best = c, m
    scored = [s for s in ok[a.calib:]]
    rows = {k: [] for k in ("full",) + tuple(a.strategies)}
    for i, s in enumerate(scored):
        r1 = first[s["uid"]]
        v1, f1, b1 = parsed(r1["text"], tuple(r1["sent"]), coords)
        base = dict(s, latency_s=r1["latency_s"], prompt_tokens=r1.get("prompt_tokens"))
        rows["full"].append(dict(base, sc=sc_box(f1, b1, s["boxes"], v1)))
        if "zoom" in a.strategies:
            lat, f, b, v = r1["latency_s"], f1, b1, v1
            if f1:
                reg = crop_box(img_of(s), b1)

                def ask_zoom(s=s, reg=reg):
                    jpeg, sent = cut(img_of(s), reg, a.max_side)
                    return dict(client.ask(jpeg, s["expr"], a.prompt), sent=list(sent), reg=list(reg))
                r2 = cache.get(s["uid"], "zoom", ask_zoom)
                if not r2.get("error"):
                    lat += r2["latency_s"]
                    v2, f2, b2 = parsed(r2["text"], tuple(r2["sent"]), coords)
                    if v2 and f2:
                        b = to_full(b2, r2["reg"])
            rows["zoom"].append(dict(base, latency_s=lat, sc=sc_box(f, b, s["boxes"], v)))
        if "confirm" in a.strategies:
            lat, f = r1["latency_s"], f1
            if f1:
                reg = margin_box(b1)

                def ask_confirm(s=s, reg=reg):
                    jpeg, sent = cut(img_of(s), reg, min(a.max_side, 512))
                    return dict(client.ask_text(jpeg, CONFIRM_PROMPT.format(e=s["expr"].replace('"', "'"))), sent=list(sent))
                r2 = cache.get(s["uid"], "confirm", ask_confirm)
                if not r2.get("error"):
                    lat += r2["latency_s"]
                    if yes_no(r2["text"]) is False:
                        f = False
            rows["confirm"].append(dict(base, latency_s=lat, sc=sc_box(f, b1 if f else None, s["boxes"], v1)))
        if "tiles" in a.strategies or "tiles_confirm" in a.strategies:
            lat, f, b = r1["latency_s"], f1, b1
            if v1 and f1 is False:
                for ti, reg in enumerate(tiles()):
                    def ask_tile(s=s, reg=reg):
                        jpeg, sent = cut(img_of(s), reg, a.max_side)
                        return dict(client.ask(jpeg, s["expr"], a.prompt), sent=list(sent), reg=list(reg))
                    r2 = cache.get(s["uid"], f"tile{ti}", ask_tile)
                    if r2.get("error"):
                        continue
                    lat += r2["latency_s"]
                    v2, f2, b2 = parsed(r2["text"], tuple(r2["sent"]), coords)
                    if v2 and f2:
                        f, b = True, to_full(b2, r2["reg"])
                        break
            if "tiles" in a.strategies:
                rows["tiles"].append(dict(base, latency_s=lat, sc=sc_box(f, b, s["boxes"], v1)))
            if "tiles_confirm" in a.strategies:
                lat2, f2_, b2_ = lat, f, b
                if f and not f1:  # found only in a tile: check it
                    reg = margin_box(b)

                    def ask_tconf(s=s, reg=reg):
                        jpeg, sent = cut(img_of(s), reg, min(a.max_side, 512))
                        return dict(client.ask_text(jpeg, CONFIRM_PROMPT.format(e=s["expr"].replace('"', "'"))), sent=list(sent))
                    r3 = cache.get(s["uid"], "tile_confirm", ask_tconf)
                    if not r3.get("error"):
                        lat2 += r3["latency_s"]
                        if yes_no(r3["text"]) is False:
                            f2_, b2_ = False, None
                rows["tiles_confirm"].append(dict(base, latency_s=lat2, sc=sc_box(f2_, b2_, s["boxes"], v1)))
        if (i + 1) % 50 == 0:
            print(f"  {model} {task}: step 2 {i + 1}/{len(scored)}", flush=True)
    out = []
    for strat, rs in rows.items():
        summ = bg.summarise(rs, coords)
        summ.update(model=model, task=task, strategy=strat, api=a.api, prompt=a.prompt, max_side=a.max_side,
                    calib_mean_iou=best, errors=sum(1 for s in samples if first[s["uid"]].get("error")))
        out.append(summ)
    return out


class ZoomClient(bg.Client):
    def ask_text(self, jpeg, text):
        """A free-form question about an image (the yes/no check), same API settings as ask()."""
        import base64
        b64 = base64.b64encode(jpeg).decode()
        t0 = time.monotonic()
        if self.api == "native":
            body = {"model": self.model, "messages": [{"role": "user", "content": text, "images": [b64]}], "stream": False,
                    "options": {"temperature": 0, "num_predict": 16}}
            if self.think_flag:
                body["think"] = False
            data = self._post(body)
            return dict(text=(data.get("message") or {}).get("content") or "", latency_s=time.monotonic() - t0)
        body = {"model": self.model, "temperature": 0, "max_tokens": 16, "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}, {"type": "text", "text": text}]}]}
        data = self._post(body)
        return dict(text=data["choices"][0]["message"].get("content") or "", latency_s=time.monotonic() - t0)


def main(argv=None, client_factory=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--tasks", nargs="+", default=["refdrone:test", "grefcoco:val", "refcoco:testA"])
    ap.add_argument("--strategies", nargs="+", default=list(STRATEGIES), choices=STRATEGIES)
    ap.add_argument("--n", type=int, default=1000)
    ap.add_argument("--calib", type=int, default=50)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--max-side", type=int, default=1024)
    ap.add_argument("--prompt", choices=["drone", "strict"], default="drone")
    ap.add_argument("--api", choices=["openai", "native"], default="native")
    ap.add_argument("--base-url", default="http://127.0.0.1:11434/v1")
    ap.add_argument("--max-tokens", type=int, default=256)
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    sumfile = os.path.join(a.out, "summary.json")
    summaries = json.load(open(sumfile)) if os.path.exists(sumfile) else []
    for task in a.tasks:
        ds, split = task.split(":")
        samples, get_img = bg.LOADERS[ds](a.data, split, a.n + a.calib, a.seed)
        print(f"{task}: {len(samples)} samples", flush=True)
        for model in a.models:
            client = (client_factory or (lambda m: ZoomClient(a.base_url, m, a.max_tokens, api=a.api)))(model)
            for s in run_model_task(client, model, task, samples, get_img, a):
                summaries = [x for x in summaries if not all(x.get(k) == s[k] for k in ("model", "task", "strategy", "api", "prompt"))]
                summaries.append(s)
                print(f"== {model:22s} {task:14s} {s['strategy']:8s} acc@0.5={s.get('acc_iou50') and round(s['acc_iou50'], 3)} "
                      f"centre-in={s.get('centre_in_box') and round(s['centre_in_box'], 3)} "
                      f"no-target-ok={s.get('no_target_correct') and round(s['no_target_correct'], 3)} "
                      f"lat={s.get('latency_s_median', float('nan')):.2f}s", flush=True)
            json.dump(summaries, open(sumfile, "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
