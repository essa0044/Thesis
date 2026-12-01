"""bench_grid.py: region parsing, cell geometry, and an end-to-end run with a fake model that looks at the image."""
import io
import json
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import bench_grounding as bg  # noqa: E402
import bench_grid as bgr  # noqa: E402
from test_bench_zoom import _loader  # noqa: E402


def test_parse_variants():
    assert bgr.parse('{"region": "top-left", "confidence": 0.8}') == (True, 0, 0.8)
    assert bgr.parse('{"region": "center", "confidence": 0.95}')[1] == 4
    assert bgr.parse('{"region": "top-center", "confidence": 0.9}')[1] == 1  # not "center"
    assert bgr.parse('{"region": "Middle Right", "confidence": 90}') == (True, 5, 0.9)
    assert bgr.parse('{"region": "lower left"}')[1] == 6
    assert bgr.parse('{"region": "centre"}')[1] == 4
    assert bgr.parse('{"region": "not visible"}') == (True, None, None)
    assert bgr.parse("<think>hmm</think> bottom-right")[1] == 8
    assert bgr.parse("I cannot tell")[0] is False


def test_cells():
    assert bgr.cell_of(0.1, 0.1) == 0 and bgr.cell_of(0.5, 0.5) == 4 and bgr.cell_of(0.99, 0.99) == 8 and bgr.cell_of(1.0, 0.5) == 5
    assert bgr.cell_box(5) == (2 / 3, 1 / 3, 1.0, 2 / 3)


class FakeGrid:
    """Names the cell of the white rectangle's centre; for absent targets ('a red ball') it still names the white
    box but with low confidence; tiny targets are 'not visible'."""
    api = "native"

    def ask_grid(self, jpeg, expr):
        a = np.asarray(Image.open(io.BytesIO(jpeg)).convert("L"))
        ys, xs = np.nonzero(a > 200)
        h, w = a.shape
        if not len(xs) or len(xs) / (h * w) < 0.002:
            return dict(text='{"region": "not visible"}', latency_s=0.05)
        c = bgr.cell_of(xs.mean() / w, ys.mean() / h)
        conf = 0.3 if "red ball" in expr else 0.9
        return dict(text=json.dumps({"region": bgr.REGIONS[c], "confidence": conf}), latency_s=0.05)


def test_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setitem(bg.LOADERS, "fake", _loader)
    out = tmp_path / "g"
    rc = bgr.main(["--data", "x", "--out", str(out), "--models", "fake:1b", "--tasks", "fake:test", "--n", "120", "--calib", "12"],
                  client_factory=lambda m: FakeGrid())
    assert rc == 0
    s = json.load(open(out / "summary.json"))[0]
    assert s["n"] == 120 and s["valid_rate"] == 1.0
    assert s["region_acc"] > 0.6  # tiny targets are missed, the rest hit
    assert s["miss_rate"] > 0.2
    assert s["no_target_correct"] < s["no_target_correct_conf>=0.7"] == 1.0  # the confidence gate drops the false finds
    assert s["acc_conf>=0.7"] == 1.0
