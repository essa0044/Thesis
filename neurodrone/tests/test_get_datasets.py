"""get_datasets.get_drive against a fake Drive server: a cut-off transfer is resumed with a Range
request, a quota/virus-warning web page is never saved as the data file."""
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

pytest.importorskip("requests")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

DATA = bytes(range(256)) * 4000  # ~1 MB
STATE = {"calls": 0, "cut": True, "html": False}


class Fake(BaseHTTPRequestHandler):
    def do_GET(self):
        STATE["calls"] += 1
        if STATE["html"]:
            body = b"<html><title>Google Drive - Quota exceeded</title></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        rng = self.headers.get("Range")
        start = int(rng.split("=")[1].split("-")[0]) if rng else 0
        part = DATA[start:]
        self.send_response(206 if rng else 200)
        self.send_header("Content-Type", "application/octet-stream")
        if rng:
            self.send_header("Content-Range", f"bytes {start}-{len(DATA) - 1}/{len(DATA)}")
        self.send_header("Content-Length", str(len(part)))
        self.end_headers()
        if STATE["cut"]:  # first transfer dies half way
            STATE["cut"] = False
            self.wfile.write(part[: len(part) // 2])
            self.wfile.flush()
            self.connection.shutdown(2)
            return
        self.wfile.write(part)

    def log_message(self, *a):
        pass


@pytest.fixture()
def gd(monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("ND_DRIVE_URL", f"http://127.0.0.1:{srv.server_address[1]}/d?id={{id}}")
    import importlib
    import get_datasets
    importlib.reload(get_datasets)
    monkeypatch.setattr(get_datasets.time, "sleep", lambda s: None)
    monkeypatch.setattr(get_datasets, "MIN_FREE", 0)  # the disk reserve is tested separately
    yield get_datasets
    srv.shutdown()


def test_cut_transfer_is_resumed(gd, tmp_path):
    STATE.update(calls=0, cut=True, html=False)
    st = gd.Status(str(tmp_path / "s.json"))
    final = str(tmp_path / "x" / "f.hdf5")
    gd.get_drive("ID", final, len(DATA), "k", st)
    assert open(final, "rb").read() == DATA
    assert STATE["calls"] >= 2 and st.d["k"]["state"] == "done"


def test_web_page_is_not_saved_as_data(gd, tmp_path):
    STATE.update(calls=0, cut=False, html=True)
    st = gd.Status(str(tmp_path / "s.json"))
    final = str(tmp_path / "f.hdf5")
    gd.get_drive("ID", final, None, "k", st)
    assert not os.path.exists(final) and st.d["k"]["state"] == "failed"


def test_download_is_skipped_when_the_disk_would_fill(gd, tmp_path, monkeypatch):
    monkeypatch.setattr(gd, "MIN_FREE", 10 ** 18)  # more than any disk has
    st = gd.Status(str(tmp_path / "st.json"))
    final = str(tmp_path / "x" / "f.hdf5")
    gd.get_drive("abc", final, 1000, "k", st)
    assert not os.path.exists(final) and st.d["k"]["state"] == "skipped-disk-full"
