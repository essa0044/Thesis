#!/usr/bin/env python3
"""Download the TU Delft ODA dataset (Dupeyroux et al. 2021, 4TU.ResearchData) and unpack only what we use.

    python scripts/get_oda.py --out ..\\data\\oda --deadline-h 30

The archive is one ~98 GB zip. The download resumes (HTTP Range) after any error, retries until the
deadline, and is checked against 4TU's md5. Only the ROS bags (<id>/<id>.bag) and trial_overview.csv
are extracted (~1/5 of the archive); the CSV/video copies are not needed (oda.py reads the bags).
State is written to <out>/get_oda_state.json, so a re-run skips finished steps.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile

URL = "https://data.4tu.nl/file/b74ea8f4-b20e-4b3e-9399-826a7953475d/a1cd3fba-09c4-4c84-a3e4-2daf502b18e4"
NAME = "Dupeyroux_et_al_2021_ODA_DATASET_Full.zip"
SIZE = 98186579073
MD5 = "189639db8176ccdbd728b88d99c27309"
CHUNK = 8 << 20


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def download(url, dst, size, deadline, timeout=120, ua="neurodrone-thesis/1.0"):
    """Resumable download into dst (.part until complete). Returns True when dst has `size` bytes."""
    part = dst + ".part"
    if os.path.exists(dst) and os.path.getsize(dst) == size:
        return True
    wait = 30
    while time.time() < deadline:
        have = os.path.getsize(part) if os.path.exists(part) else 0
        if have == size:
            os.replace(part, dst)
            return True
        if have > size:
            log(f"partial file larger than expected ({have} > {size}), restarting")
            os.remove(part)
            have = 0
        req = urllib.request.Request(url, headers={"User-Agent": ua, "Range": f"bytes={have}-"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                if have and r.status != 206:
                    log(f"server ignored the range (HTTP {r.status}); starting over")
                    have = 0
                mode = "ab" if have else "wb"
                t0, got, last = time.time(), 0, time.time()
                with open(part, mode) as f:
                    while True:
                        b = r.read(CHUNK)
                        if not b:
                            break
                        f.write(b)
                        got += len(b)
                        if time.time() - last > 60:
                            mbs = got / max(1e-6, time.time() - t0) / 1e6
                            done = have + got
                            eta = (size - done) / max(1.0, mbs * 1e6) / 60
                            log(f"  {done / 1e9:.1f}/{size / 1e9:.1f} GB  {mbs:.0f} MB/s  ~{eta:.0f} min left")
                            last = time.time()
                wait = 30
        except (urllib.error.URLError, OSError, TimeoutError) as e:  # includes HTTPError and resets
            log(f"download interrupted: {e!r}; retry in {wait} s")
            time.sleep(wait)
            wait = min(wait * 2, 900)
    return os.path.exists(dst) and os.path.getsize(dst) == size


def md5sum(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(CHUNK), b""):
            h.update(b)
    return h.hexdigest()


_BAG = re.compile(r"(?:^|/)(\d+)/(\d+)\.bag$")


def wanted(name):
    """Where a zip member goes inside out/, or None. <anything>/<id>/<id>.bag -> <id>/<id>.bag;
    trial_overview.csv -> trial_overview.csv; the DVS calibration is kept too (small)."""
    n = name.replace("\\", "/")
    m = _BAG.search(n)
    if m and m.group(1) == m.group(2):
        return f"{m.group(1)}/{m.group(1)}.bag"
    base = n.rsplit("/", 1)[-1]
    if base == "trial_overview.csv":
        return base
    if "/calibration/" in "/" + n and base and not n.endswith("/"):
        return "calibration/" + n.split("calibration/", 1)[1]
    return None


def extract(zpath, out, depth=0, listing=None):
    """Unpack the wanted members of zpath into out. The 4TU file is a zip holding one inner zip (and that
    one could hold more zips): a member that is itself a zip is copied out to a temporary file (it is
    compressed inside, so it cannot be read in place), unpacked the same way, and deleted."""
    n_new = n_skip = 0
    top = listing is None
    if top:
        listing = open(os.path.join(out, "zip_members.txt"), "w")  # to see the layout if nothing matched
    try:
        with zipfile.ZipFile(zpath) as z:
            infos = z.infolist()
            for info in infos:
                listing.write(f"{depth}\t{info.file_size}\t{info.filename}\n")
            listing.flush()
            for info in infos:
                rel = wanted(info.filename)
                # only the outer archive's zip is unpacked: inside the dataset zip, dataset/1-20.zip and
                # dataset/1-50.zip are subsets of the same trials (the second one is not even a valid zip)
                if rel is None and info.filename.lower().endswith(".zip") and depth == 0:
                    tmp = os.path.join(os.path.dirname(zpath), f"_inner{depth}_" + os.path.basename(info.filename))
                    if not (os.path.exists(tmp) and os.path.getsize(tmp) == info.file_size):
                        log(f"  copying out the inner zip {info.filename} ({info.file_size / 1e9:.1f} GB)")
                        with z.open(info) as src, open(tmp + ".part", "wb") as f:
                            for b in iter(lambda: src.read(CHUNK), b""):
                                f.write(b)
                        os.replace(tmp + ".part", tmp)
                    try:
                        a, b = extract(tmp, out, depth + 1, listing)
                    except zipfile.BadZipFile as e:
                        log(f"  {info.filename} is not a readable zip ({e}): skipped")
                        a = b = 0
                    n_new, n_skip = n_new + a, n_skip + b
                    os.remove(tmp)
                    continue
                if rel is None:
                    continue
                dst = os.path.join(out, *rel.split("/"))
                if os.path.exists(dst) and os.path.getsize(dst) == info.file_size:
                    n_skip += 1
                    continue
                os.makedirs(os.path.dirname(dst) or out, exist_ok=True)
                tmp = dst + ".tmp"
                with z.open(info) as src, open(tmp, "wb") as f:
                    for b in iter(lambda: src.read(CHUNK), b""):
                        f.write(b)
                os.replace(tmp, dst)
                n_new += 1
                if n_new % 100 == 0:
                    log(f"  extracted {n_new} files")
    finally:
        if top:
            listing.close()
    return n_new, n_skip


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--zip-dir", default=None, help="where the zip goes (default: <out>/_zip)")
    ap.add_argument("--deadline-h", type=float, default=30)
    ap.add_argument("--url", default=URL)
    ap.add_argument("--size", type=int, default=SIZE)
    ap.add_argument("--md5", default=MD5)
    ap.add_argument("--min-free-gb", type=float, default=50, help="leave at least this much free after download + extract")
    ap.add_argument("--delete-zip", action="store_true", help="delete the zip after a verified extraction")
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    zdir = a.zip_dir or os.path.join(a.out, "_zip")
    os.makedirs(zdir, exist_ok=True)
    zpath = os.path.join(zdir, NAME)
    sp = os.path.join(a.out, "get_oda_state.json")
    state = json.load(open(sp)) if os.path.exists(sp) else {}

    def save(**kw):
        state.update(kw, updated=time.strftime("%Y-%m-%d %H:%M:%S"))
        json.dump(state, open(sp, "w"), indent=1)

    deadline = time.time() + a.deadline_h * 3600
    if state.get("extracted"):
        log("already extracted:", state["extracted"])
        return 0
    if not state.get("md5_ok"):
        import shutil
        have = os.path.getsize(zpath + ".part") if os.path.exists(zpath + ".part") else 0
        free = shutil.disk_usage(zdir).free / 1e9
        need = (a.size - have) / 1e9 + 25
        if free - need < a.min_free_gb:
            log(f"not enough disk: {free:.0f} GB free, need {need:.0f} GB")
            save(status="skipped-disk-full")
            return 2
        save(status="downloading")
        log(f"downloading {NAME} ({a.size / 1e9:.1f} GB) to {zdir}")
        if not download(a.url, zpath, a.size, deadline):
            save(status="download-failed-deadline")
            log("gave up at the deadline")
            return 1
        log("checking md5 ...")
        got = md5sum(zpath)
        if a.md5 and got != a.md5:
            log(f"md5 mismatch {got} != {a.md5}; deleting the zip so a re-run downloads it again")
            os.remove(zpath)
            save(status="md5-mismatch", md5_got=got)
            return 1
        save(status="downloaded", md5_ok=True)
    log("extracting bags + trial_overview.csv ...")
    try:
        n_new, n_skip = extract(zpath, a.out)
    except zipfile.BadZipFile as e:
        save(status=f"bad-zip {e}")
        log("bad zip:", e)
        return 1
    bags = sum(1 for d in os.listdir(a.out) if d.isdigit() and os.path.exists(os.path.join(a.out, d, d + ".bag")))
    ok = os.path.exists(os.path.join(a.out, "trial_overview.csv")) and bags > 0
    save(status="extracted" if ok else "extract-incomplete", extracted=dict(bags=bags, new=n_new, kept=n_skip) if ok else None)
    log(f"{bags} bags in {a.out}" + ("" if ok else "  (trial_overview.csv missing!)"))
    if ok and a.delete_zip:
        os.remove(zpath)
        log("zip deleted")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
