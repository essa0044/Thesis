#!/usr/bin/env python3
"""Download chosen TartanAir V2 files from Hugging Face (theairlabcmu/tartanair2) and describe what is inside.

    python scripts/get_tartanair.py --out ..\\data\\tartanair2 --env AbandonedFactory --files events_lcam_front depth_lcam_front flow_lcam_front imu image_lcam_front

Downloads resume after errors (HTTP Range) and are checked against the size Hugging Face lists. The zips are
kept as they are (readers open them in place); <out>/<env>/inventory.txt lists every member, and the first
file of each kind is opened and described (array names, shapes, dtypes, first values), to settle the format
before writing a loader.
"""
import argparse
import io
import json
import os
import sys
import time
import zipfile
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from get_oda import download, log  # noqa: E402

BASE = "https://huggingface.co/datasets/theairlabcmu/tartanair2/resolve/main"
# sizes as listed on the Hub, 4 Nov 2026 (bytes)
SIZES = {
    "AbandonedFactory": {"events_lcam_front": 33450141645, "depth_lcam_front": 1971236896, "flow_lcam_front": 2838131071,
                         "imu": 37595341, "image_lcam_front": 4865540097},
    "OldTownSummer": {"events_lcam_front": 29271228833, "depth_lcam_front": 750437464, "imu": 13875358,
                      "flow_lcam_front": 1134687108},
    "ConstructionSite": {"events_lcam_front": 76161819470, "depth_lcam_front": 2715026461, "imu": 49302714,
                         "flow_lcam_front": 4180158160},
}


def describe(z, info, out):
    data = z.read(info) if info.file_size < 400_000_000 else None
    out.write(f"\n--- {info.filename}  ({info.file_size} bytes)\n")
    if data is None:
        out.write("  (too large to open here)\n")
        return
    name = info.filename.lower()
    try:
        import numpy as np
        if name.endswith(".npz"):
            d = np.load(io.BytesIO(data))
            for k in d.files:
                a = d[k]
                out.write(f"  {k}: shape {a.shape} dtype {a.dtype} first {a.ravel()[:8].tolist()}\n")
        elif name.endswith(".npy"):
            a = np.load(io.BytesIO(data))
            out.write(f"  shape {a.shape} dtype {a.dtype} first rows {a[:5].tolist() if a.ndim else a}\n")
        elif name.endswith((".h5", ".hdf5")):
            import h5py
            with h5py.File(io.BytesIO(data), "r") as h:
                h.visititems(lambda n, o: out.write(f"  {n}: {getattr(o, 'shape', '')} {getattr(o, 'dtype', '')}\n"))
        elif name.endswith((".txt", ".csv", ".json", ".yaml", ".md")):
            out.write("  " + data[:1500].decode(errors="replace").replace("\n", "\n  ") + "\n")
        elif name.endswith((".png", ".jpg")):
            from PIL import Image
            im = Image.open(io.BytesIO(data))
            out.write(f"  image {im.size} mode {im.mode}\n")
        else:
            out.write(f"  first bytes {data[:64]!r}\n")
    except Exception as e:  # noqa: BLE001
        out.write(f"  could not open: {e!r}\n")


def inventory(path, out):
    with zipfile.ZipFile(path) as z:
        infos = [i for i in z.infolist() if not i.filename.endswith("/")]
        out.write(f"\n===== {os.path.basename(path)}: {len(infos)} files, {sum(i.file_size for i in infos) / 1e9:.1f} GB unpacked\n")
        out.write("kinds: " + json.dumps(Counter(os.path.splitext(i.filename)[1] for i in infos)) + "\n")
        dirs = Counter("/".join(i.filename.split("/")[:-1]) for i in infos)
        out.write(f"folders ({len(dirs)}): " + json.dumps(dict(list(dirs.items())[:40])) + "\n")
        seen = set()
        for i in infos:  # first member of each extension, plus every small text file of the first folder
            ext = os.path.splitext(i.filename)[1]
            if ext not in seen:
                seen.add(ext)
                describe(z, i, out)
        first_dir = "/".join(infos[0].filename.split("/")[:-1]) if infos else ""
        for i in infos:
            if "/".join(i.filename.split("/")[:-1]) == first_dir and i.filename.endswith((".txt", ".json", ".yaml")) and i.file_size < 2_000_000:
                describe(z, i, out)
        for i in infos[:60]:
            out.write(f"  {i.file_size:>12d}  {i.filename}\n")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--env", required=True)
    ap.add_argument("--level", default="Data_easy")
    ap.add_argument("--files", nargs="+", required=True)
    ap.add_argument("--deadline-h", type=float, default=12)
    a = ap.parse_args(argv)
    d = os.path.join(a.out, a.env, a.level)
    os.makedirs(d, exist_ok=True)
    deadline = time.time() + a.deadline_h * 3600
    ok = True
    for f in a.files:
        size = SIZES.get(a.env, {}).get(f)
        if size is None:
            log(f"{f}: size unknown for {a.env}; add it to SIZES"); ok = False
            continue
        dst = os.path.join(d, f + ".zip")
        log(f"{a.env}/{f}.zip ({size / 1e9:.1f} GB)")
        if not download(f"{BASE}/{a.env}/{a.level}/{f}.zip", dst, size, deadline):
            log(f"{f}: not complete at the deadline"); ok = False
    with open(os.path.join(d, "inventory.txt"), "w", encoding="utf-8") as out:
        for f in a.files:
            p = os.path.join(d, f + ".zip")
            if os.path.exists(p):
                try:
                    inventory(p, out)
                except Exception as e:  # noqa: BLE001
                    out.write(f"\n===== {f}: could not read the zip: {e!r}\n")
    log("inventory written to", os.path.join(d, "inventory.txt"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
