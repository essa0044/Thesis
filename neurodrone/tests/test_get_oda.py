import hashlib
import http.server
import os
import sys
import threading
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import get_oda  # noqa: E402


def _zip(path):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("ODA_DATASET/dataset/3/3.bag", b"bag3" * 1000)
        z.writestr("ODA_DATASET/dataset/3/dvs.csv", b"x" * 5000)
        z.writestr("ODA_DATASET/dataset/12/12.bag", b"bag12" * 1000)
        z.writestr("ODA_DATASET/dataset/12/12.avi", b"v" * 5000)
        z.writestr("ODA_DATASET/dataset/trial_overview.csv", b"id;poles\n")
        z.writestr("ODA_DATASET/calibration/dvs/calib.mat", b"m")


def _server(data, cut_first_at=None):
    """HTTP server with Range support; the first response is cut short after `cut_first_at` bytes."""
    calls = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            rng = self.headers.get("Range")
            start = int(rng.split("=")[1].split("-")[0]) if rng else 0
            calls.append(start)
            body = data[start:]
            self.send_response(206 if rng else 200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if cut_first_at and len(calls) == 1:
                self.wfile.write(body[:cut_first_at])
                self.wfile.flush()
                self.connection.close()
                return
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, calls


def test_member_selection():
    assert get_oda.wanted("A/dataset/345/345.bag") == "345/345.bag"
    assert get_oda.wanted("dataset/345/dvs.csv") is None
    assert get_oda.wanted("x/dataset/trial_overview.csv") == "trial_overview.csv"
    assert get_oda.wanted("x/calibration/dvs/calib.mat") == "calibration/dvs/calib.mat"
    assert get_oda.wanted("x/3/4.bag") is None


def _plenty_of_disk(monkeypatch):
    """get_oda keeps 25 GB of head-room for the real 25 GB extract; tmp_path can be on a small disk (the Jetson's SD
    card has ~7 GB), so the check is told there is plenty."""
    import collections
    import shutil
    du = collections.namedtuple("du", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda p: du(10**13, 0, 10**13))


def test_resumed_download_md5_and_extract(tmp_path, monkeypatch):
    _plenty_of_disk(monkeypatch)
    zsrc = tmp_path / "src.zip"
    _zip(zsrc)
    data = zsrc.read_bytes()
    srv, calls = _server(data, cut_first_at=len(data) // 3)
    monkeypatch.setattr(get_oda.time, "sleep", lambda s: None)
    out = tmp_path / "oda"
    rc = get_oda.main(["--out", str(out), "--url", f"http://127.0.0.1:{srv.server_port}/f", "--size", str(len(data)),
                       "--md5", hashlib.md5(data).hexdigest(), "--deadline-h", "0.01", "--min-free-gb", "0"])
    srv.shutdown()
    assert rc == 0
    assert len(calls) >= 2 and calls[1] > 0  # second request resumed where the first was cut
    assert (out / "3" / "3.bag").read_bytes() == b"bag3" * 1000
    assert (out / "12" / "12.bag").exists() and (out / "trial_overview.csv").exists()
    assert not (out / "3" / "dvs.csv").exists() and not (out / "12" / "12.avi").exists()
    assert get_oda.main(["--out", str(out), "--min-free-gb", "0"]) == 0  # second run: nothing to do


def test_md5_mismatch_deletes_the_zip(tmp_path, monkeypatch):
    _plenty_of_disk(monkeypatch)
    zsrc = tmp_path / "src.zip"
    _zip(zsrc)
    data = zsrc.read_bytes()
    srv, _ = _server(data)
    out = tmp_path / "oda"
    rc = get_oda.main(["--out", str(out), "--url", f"http://127.0.0.1:{srv.server_port}/f", "--size", str(len(data)),
                       "--md5", "0" * 32, "--deadline-h", "0.01", "--min-free-gb", "0"])
    srv.shutdown()
    assert rc == 1 and not (out / "_zip" / get_oda.NAME).exists()


def test_zip_inside_a_zip_and_per_trial_zips(tmp_path):
    inner = tmp_path / "inner.zip"
    _zip(inner)
    trial = tmp_path / "t.zip"
    with zipfile.ZipFile(trial, "w") as z:
        z.writestr("77/77.bag", b"bag77")
    outer = tmp_path / "outer.zip"
    with zipfile.ZipFile(outer, "w", zipfile.ZIP_DEFLATED) as z:  # as on 4TU: one zip holding the dataset zip
        z.write(inner, "Dupeyroux_et_al_2021_ODA_DATASET.zip")
        z.write(trial, "extra/77.zip")
    out = tmp_path / "oda"
    out.mkdir()
    n_new, _ = get_oda.extract(str(outer), str(out))
    assert n_new == 5  # 3.bag, 12.bag, trial_overview.csv, calib.mat, 77.bag
    assert (out / "3" / "3.bag").read_bytes() == b"bag3" * 1000 and (out / "77" / "77.bag").exists()
    assert not list(tmp_path.glob("_inner*"))  # temporary copies removed
    assert "1\t" in (out / "zip_members.txt").read_text()


def test_subset_zips_inside_the_dataset_zip_are_ignored(tmp_path):
    inner = tmp_path / "inner.zip"
    with zipfile.ZipFile(inner, "w") as z:  # the real layout: bags + two subset zips, one of them broken
        z.writestr("dataset/1/1.bag", b"b1")
        z.writestr("dataset/trial_overview.csv", b"x")
        z.writestr("dataset/1-20.zip", b"PK not really a zip")
        z.writestr("dataset/1-50.zip", b"garbage")
    outer = tmp_path / "outer.zip"
    with zipfile.ZipFile(outer, "w") as z:
        z.write(inner, "Dupeyroux_et_al_2021_ODA_DATASET.zip")
    out = tmp_path / "oda"
    out.mkdir()
    n_new, _ = get_oda.extract(str(outer), str(out))
    assert n_new == 2 and (out / "1" / "1.bag").read_bytes() == b"b1"
