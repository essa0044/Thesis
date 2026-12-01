"""bench_zoom.py with an in-process fake model that really looks at the image: it finds the white
rectangle (the target), answers sloppily when the target is small in the image it was sent, misses it
when it is tiny, and boxes the white rectangle even when asked for something else."""
import io
import json
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import bench_grounding as bg  # noqa: E402
import bench_zoom as bz  # noqa: E402

W, H = 800, 600


def _img(box):
    a = np.zeros((H, W, 3), np.uint8)
    x1, y1, x2, y2 = (int(box[0] * W), int(box[1] * H), int(box[2] * W), int(box[3] * H))
    a[y1:y2, x1:x2] = 255
    b = io.BytesIO()
    Image.fromarray(a).save(b, format="PNG")
    return b.getvalue()


def _loader(root, split, n, seed, **kw):
    rng = np.random.default_rng(seed)
    samples, store = [], {}
    for i in range(n):
        side = [0.03, 0.08, 0.2][i % 3]  # tiny / small / large
        x, y = rng.uniform(0.05, 0.9 - side), rng.uniform(0.05, 0.9 - side)
        box = [x, y, x + side, y + side]
        absent = i % 4 == 3
        store[f"im{i}"] = _img(box)
        samples.append(dict(uid=f"fake:{i}", task="fake:test", image_key=f"im{i}", expr="a red ball" if absent else "the white box",
                            boxes=[] if absent else [box], img_w=W, img_h=H, area_frac=side * side))
    return samples, store.__getitem__


class FakeClient:
    api = "native"

    def _white(self, jpeg):
        a = np.asarray(Image.open(io.BytesIO(jpeg)).convert("L"))
        ys, xs = np.nonzero(a > 200)
        if not len(xs):
            return None, 0.0
        h, w = a.shape
        b = [xs.min() / w, ys.min() / h, (xs.max() + 1) / w, (ys.max() + 1) / h]
        return b, (b[2] - b[0]) * (b[3] - b[1])

    def ask(self, jpeg, expr, prompt):
        b, area = self._white(jpeg)
        if b is None or area < 0.002:  # too small to see
            return dict(text='{"found": false}', latency_s=0.1)
        if area < 0.02:  # small: a sloppy box twice the size
            cx, cy, w, h = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, b[2] - b[0], b[3] - b[1]
            b = [cx - w, cy - h, cx + w, cy + h]
        return dict(text=json.dumps({"found": True, "box": [round(1000 * max(0, min(1, v))) for v in b]}), latency_s=0.1)

    def ask_text(self, jpeg, text):
        return dict(text="Yes." if "white box" in text else "no", latency_s=0.05)


def test_each_strategy_fixes_what_it_is_meant_to_fix(tmp_path, monkeypatch):
    monkeypatch.setitem(bg.LOADERS, "fake", _loader)
    out = tmp_path / "o"
    rc = bz.main(["--data", "x", "--out", str(out), "--models", "fake:1b", "--tasks", "fake:test", "--n", "120", "--calib", "12"],
                 client_factory=lambda m: FakeClient())
    assert rc == 0
    s = {x["strategy"]: x for x in json.load(open(out / "summary.json"))}
    assert s["full"]["coords"] == "norm1000"
    assert s["zoom"]["acc_iou50"] > s["full"]["acc_iou50"] + 0.2          # sloppy small boxes made tight
    assert s["full"]["no_target_correct"] < 0.5 and s["confirm"]["no_target_correct"] == 1.0
    assert s["tiles"]["no_target_correct"] < s["full"]["no_target_correct"]  # the price of searching tiles
    assert s["confirm"]["acc_iou50"] == s["full"]["acc_iou50"]             # true finds kept
    assert s["tiles"]["said_not_found_on_target"] < s["full"]["said_not_found_on_target"]
    assert s["zoom"]["latency_s_median"] > s["full"]["latency_s_median"]
    # tiles + check: the recovered tiny targets stay, the tile false finds on absent targets go
    assert s["tiles_confirm"]["said_not_found_on_target"] == s["tiles"]["said_not_found_on_target"]
    assert s["tiles_confirm"]["no_target_correct"] >= s["full"]["no_target_correct"]


def test_rerun_asks_nothing_again(tmp_path, monkeypatch):
    monkeypatch.setitem(bg.LOADERS, "fake", _loader)
    calls = []

    class Counting(FakeClient):
        def ask(self, *a):
            calls.append(1)
            return super().ask(*a)
    args = ["--data", "x", "--out", str(tmp_path / "o"), "--models", "fake:1b", "--tasks", "fake:test", "--n", "30", "--calib", "6"]
    bz.main(args, client_factory=lambda m: Counting())
    n1 = len(calls)
    bz.main(args, client_factory=lambda m: Counting())
    assert n1 > 36 and len(calls) == n1


def test_crop_geometry():
    reg = bz.crop_box(np.zeros((100, 100, 3)), [0.9, 0.9, 0.95, 0.95])
    assert abs((reg[2] - reg[0]) - 0.35) < 1e-9 and reg[2] <= 1.0 and reg[0] < 0.9
    assert bz.to_full([0, 0, 1, 1], (0.2, 0.3, 0.6, 0.7)) == [0.2, 0.3, 0.6, 0.7]
    assert bz.yes_no("<think>no</think> Yes.") is True and bz.yes_no("No, it is a cat") is False and bz.yes_no("??") is None
