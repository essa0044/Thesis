"""bench_grounding.py on tiny fake datasets in the real file formats, against a fake OpenAI-compatible
server that answers like Qwen (0-1000 boxes). Checks loading, calibration of the coordinate scale,
scoring, the no-target logic, resuming, and the summary."""
import base64
import io
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import numpy as np
import pytest

pa = pytest.importorskip("pyarrow")
import pyarrow.parquet as pq  # noqa: E402
from PIL import Image  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "bench_grounding.py")
TRUTH = {}  # expression -> normalised box (or None) the fake model should answer


def _jpeg(w, h, seed):
    rng = np.random.default_rng(seed)
    b = io.BytesIO()
    Image.fromarray(rng.integers(0, 255, (h, w, 3), dtype=np.uint8)).save(b, format="JPEG")
    return b.getvalue()


def make_data(root, n=12):
    os.makedirs(os.path.join(root, "refcoco"))
    rows = []
    for i in range(n):
        W, H = 640, 480
        x, y, w, h = 50 + 10 * i, 60, 100, 80
        expr = f"object number {i}"
        TRUTH[expr] = [x / W, y / H, (x + w) / W, (y + h) / H]
        rows.append({"question_id": str(i), "image": {"bytes": _jpeg(W, H, i), "path": None}, "question": "q",
                     "answer": [expr], "segmentation": [0.0], "bbox": [float(x), float(y), float(w), float(h)],
                     "iscrowd": 0, "file_name": f"COCO_train2014_{i:012d}.jpg"})
    pq.write_table(pa.Table.from_pylist(rows), os.path.join(root, "refcoco", "testA-00000-of-00001.parquet"))
    pq.write_table(pa.Table.from_pylist(rows), os.path.join(root, "refcoco", "val-00000-of-00001.parquet"))
    # gRefCOCO: refs + instances, images = the RefCOCO files above
    os.makedirs(os.path.join(root, "grefcoco"))
    refs, anns, imgs = [], [], []
    for i in range(n):
        imgs.append({"id": i, "file_name": f"COCO_train2014_{i:012d}.jpg", "width": 640, "height": 480})
        anns.append({"id": 1000 + i, "image_id": i, "bbox": [50.0 + 10 * i, 60.0, 100.0, 80.0]})
        refs.append({"ann_id": [1000 + i] if i % 2 else [1000 + i, 1000 + (i + 1) % n], "no_target": False, "split": "val", "ref_id": 2 * i, "image_id": i,
                     "file_name": imgs[-1]["file_name"], "sentences": [{"sent": f"object number {i}"}]})
        expr = f"a purple elephant {i}"
        TRUTH[expr] = None
        refs.append({"ann_id": [-1], "no_target": True, "split": "val", "ref_id": 2 * i + 1, "image_id": i,
                     "file_name": imgs[-1]["file_name"], "sentences": [{"sent": expr}]})
    json.dump(refs, open(os.path.join(root, "grefcoco", "grefs(unc).json"), "w"))
    json.dump({"images": imgs, "annotations": anns}, open(os.path.join(root, "grefcoco", "instances.json"), "w"))
    # RefDrone: MDETR json + base64 tsv
    os.makedirs(os.path.join(root, "refdrone"))
    images, annotations, lines = [], [], ["index\tquestion\theight\twidth\tanswer\timage"]
    for i in range(n):
        W, H = 960, 540
        cap = f"the red car {i}" if i % 3 else f"the flying whale {i}"
        images.append({"file_name": f"img{i}.jpg", "height": H, "width": W, "id": i, "caption": cap})
        if i % 3:
            x, y, w, h = 400.0 + i, 200.0, 30.0, 20.0
            annotations.append({"area": w * h, "iscrowd": 0, "image_id": i, "category_id": 4, "id": i, "empty": 0,
                                "bbox": [x, y, w, h], "tokens_positive": [[0, 3]]})
            TRUTH[cap] = [x / W, y / H, (x + w) / W, (y + h) / H]
        else:
            TRUTH[cap] = None
        lines.append(f"{i}\t{cap}\t{H}\t{W}\t0 0 0 0\t{base64.b64encode(_jpeg(W, H, 100 + i)).decode()}")
    json.dump({"images": images, "annotations": annotations}, open(os.path.join(root, "refdrone", "RefDrone_test_mdetr.json"), "w"))
    open(os.path.join(root, "refdrone", "refdrone_test_base64.tsv"), "w").write("\n".join(lines) + "\n")


class Fake(BaseHTTPRequestHandler):
    calls = 0

    think_seen = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Fake.calls += 1
        native = self.path.endswith("/api/chat")
        if native:
            Fake.think_seen.append(body.get("think", "absent"))
            if "nothink" in body["model"] and "think" in body:
                out = b'{"error": "registry.ollama.ai/library/x does not support thinking"}'
                self.send_response(400)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)
                return
            text = body["messages"][-1]["content"]
            assert body["messages"][-1]["images"]
        else:
            text = body["messages"][-1]["content"][-1]["text"]
        expr = max((e for e in TRUTH if e in text), key=len)  # longest match: "object 1" is inside "object 10"
        box = TRUTH[expr]
        if box is None:
            ans = '{"found": false}'
        elif "yx" in body["model"]:  # Gemini-style answer: box_2d = [y1, x1, y2, x2] in 0-1000, after some reasoning
            b = [round(v * 1000) for v in box]
            ans = "<think>the box is [1, 2, 3, 4]</think>" + json.dumps({"box_2d": [b[1], b[0], b[3], b[2]]})
        else:
            ans = json.dumps({"found": True, "box": [round(v * 1000) for v in box]})
        if native:
            out = json.dumps({"message": {"role": "assistant", "content": ans}, "prompt_eval_count": 900, "eval_count": 20}).encode()
        else:
            out = json.dumps({"choices": [{"message": {"content": ans}}], "usage": {"prompt_tokens": 900, "completion_tokens": 20}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


@pytest.fixture()
def server():
    srv = HTTPServer(("127.0.0.1", 0), Fake)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/v1"
    srv.shutdown()


def run(data, out, url, *extra):
    return subprocess.run([sys.executable, SCRIPT, "--data", data, "--out", out, "--base-url", url,
                           "--models", "fake:1b", "--n", "8", "--calib", "4", *extra],
                          capture_output=True, text=True, timeout=300)


def test_perfect_fake_model_scores_perfectly_on_all_three_datasets(tmp_path, server):
    data, out = str(tmp_path / "data"), str(tmp_path / "out")
    make_data(data)
    r = run(data, out, server, "--tasks", "refcoco:testA", "grefcoco:val", "refdrone:test")
    assert r.returncode == 0, r.stdout + r.stderr
    summ = {s["task"]: s for s in json.load(open(os.path.join(out, "summary.json")))}
    assert summ["refcoco:testA"]["acc_iou50"] == 1.0 and summ["refcoco:testA"]["coords"] == "norm1000"
    assert summ["refcoco:testA"]["n"] == 8  # calibration samples are not scored
    g = summ["grefcoco:val"]
    assert g["n_no_target"] > 0 and g["no_target_correct"] == 1.0 and g["acc_iou50"] == 1.0
    d = summ["refdrone:test"]
    assert d["n_target"] > 0 and d["acc_iou50"] == 1.0 and d["no_target_correct"] == 1.0
    assert "small (<1% of image)" in d["by_size"]
    assert os.path.exists(os.path.join(out, "samples__refcoco_testA__seed0.json"))


def test_rerun_resumes_without_asking_the_model_again(tmp_path, server):
    data, out = str(tmp_path / "data"), str(tmp_path / "out")
    make_data(data)
    assert run(data, out, server, "--tasks", "refcoco:testA").returncode == 0
    before = Fake.calls
    assert run(data, out, server, "--tasks", "refcoco:testA").returncode == 0
    assert Fake.calls == before


def test_same_seed_gives_the_same_samples(tmp_path, server):
    data = str(tmp_path / "data")
    make_data(data)
    for o in ("a", "b"):
        assert run(data, str(tmp_path / o), server, "--tasks", "refcoco:testA").returncode == 0
    a = json.load(open(tmp_path / "a" / "samples__refcoco_testA__seed0.json"))
    b = json.load(open(tmp_path / "b" / "samples__refcoco_testA__seed0.json"))
    assert a == b


def test_failed_requests_are_retried_on_the_next_run(tmp_path, server):
    data, out = str(tmp_path / "data"), str(tmp_path / "out")
    make_data(data, n=14)
    r = run(data, out, "http://127.0.0.1:9/v1", "--tasks", "refcoco:testA")  # nothing listens there
    assert r.returncode == 0 and "GIVING UP" in r.stdout
    s = json.load(open(os.path.join(out, "summary.json")))[0]
    assert s["errors"] >= 10
    r = run(data, out, server, "--tasks", "refcoco:testA")
    assert r.returncode == 0, r.stdout + r.stderr
    s = json.load(open(os.path.join(out, "summary.json")))[0]
    assert s["errors"] == 0 and s["acc_iou50"] == 1.0 and s["n"] == 8


def test_full_mode_scores_every_expression_and_every_drone_image(tmp_path, server):
    data, out = str(tmp_path / "data"), str(tmp_path / "out")
    make_data(data, n=20)
    p = os.path.join(data, "refcoco", "testA-00000-of-00001.parquet")
    rows = pq.read_table(p).to_pylist()
    for r in rows:  # a second expression for every object, as in the real RefCOCO
        e2 = r["answer"][0] + " again"
        TRUTH[e2] = TRUTH[r["answer"][0]]
        r["answer"] = [r["answer"][0], e2]
    pq.write_table(pa.Table.from_pylist(rows), p)
    r = run(data, out, server, "--tasks", "refcoco:testA", "refdrone:test", "--full")
    assert r.returncode == 0, r.stdout + r.stderr
    summ = {s["task"]: s for s in json.load(open(os.path.join(out, "summary.json")))}
    assert summ["refcoco:testA"]["n"] == 2 * 20 - 4 and summ["refcoco:testA"]["acc_iou50"] == 1.0
    assert summ["refdrone:test"]["n"] == 20 - 4  # every image (single target or none), minus calibration
    uids = [s["uid"] for s in json.load(open(os.path.join(out, "samples__refcoco_testA__seed0.json")))]
    assert len(uids) == len(set(uids)) == 40


def _summ(out):
    return json.load(open(os.path.join(out, "summary.json")))


def test_native_api_turns_thinking_off_and_reads_yx_boxes(tmp_path, server):
    data, out = str(tmp_path / "d"), str(tmp_path / "o")
    make_data(data)
    Fake.think_seen.clear()
    r = subprocess.run([sys.executable, SCRIPT, "--data", data, "--out", out, "--base-url", server, "--api", "native",
                        "--models", "gemmafake:yx", "--n", "8", "--calib", "4", "--tasks", "refcoco:testA"],
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    s = _summ(out)[0]
    assert s["coords"] == "norm1000_yx" and s["acc_iou50"] == 1.0 and s["api"] == "native"
    assert set(Fake.think_seen) == {False}


def test_native_api_drops_the_think_flag_if_the_model_refuses_it(tmp_path, server):
    data, out = str(tmp_path / "d"), str(tmp_path / "o")
    make_data(data)
    Fake.think_seen.clear()
    r = subprocess.run([sys.executable, SCRIPT, "--data", data, "--out", out, "--base-url", server, "--api", "native",
                        "--models", "nothink:1b", "--n", "8", "--calib", "4", "--tasks", "refcoco:testA", "--prompt", "strict"],
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    s = _summ(out)[0]
    assert s["acc_iou50"] == 1.0 and s["errors"] == 0
    assert Fake.think_seen[0] is False and set(Fake.think_seen[1:]) == {"absent"}


def test_yx_models_that_sometimes_answer_0_1_in_xy_order():
    sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
    import bench_grounding as bg
    gt = [[0.18, 0.06, 0.26, 0.11]]
    assert bg.score('{"box": [60, 180, 110, 260]}', (1024, 576), "norm1000_yx", gt)["iou"] > 0.99   # Gemma's own format
    assert bg.score('{"found": true, "box": [0.18, 0.06, 0.26, 0.11]}', (1024, 576), "norm1000_yx", gt)["iou"] > 0.99


def test_think_flag_is_sent_and_kept_apart(tmp_path, server):
    data, out = str(tmp_path / "d"), str(tmp_path / "o")
    make_data(data)
    for extra in ([], ["--think"]):
        Fake.think_seen.clear()
        r = subprocess.run([sys.executable, SCRIPT, "--data", data, "--out", out, "--base-url", server, "--api", "native",
                            "--models", "fake:1b", "--n", "8", "--calib", "4", "--tasks", "refcoco:testA", *extra],
                           capture_output=True, text=True, timeout=300)
        assert r.returncode == 0, r.stderr
        assert set(Fake.think_seen) == {bool(extra)}
    s = _summ(out)
    assert sorted(x["think"] for x in s) == [False, True]
