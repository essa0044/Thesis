#!/usr/bin/env python3
"""Download the public datasets used for the thesis tests (see the workstation day plan).

    python scripts/get_datasets.py --root ..\\data            # everything (~45 GB)
    python scripts/get_datasets.py --root ..\\data --only hf    # just the VLM benchmarks (~2.3 GB)

Every file comes from the dataset authors' own hosting (Hugging Face or their Google Drive links;
Drive files are fetched from Drive's direct-download URL and resumed after a break).
Existing files of the right size are skipped, so the script can simply be run again after a break.
Progress is written to <root>/download_status.json; nothing is ever deleted.
"""
import argparse
import concurrent.futures as cf
import json
import shutil
import os
import re
import sys
import threading
import time
import traceback

# ----------------------------------------------------------------------------- what to fetch
HF = [  # (repo, file in repo, local sub-folder, approx bytes)
    ("lmms-lab-encoder/RefCOCO", "data/testA-00000-of-00001.parquet", "refcoco", 129_502_844),
    ("lmms-lab-encoder/RefCOCO", "data/testB-00000-of-00001.parquet", "refcoco", 133_276_177),
    ("lmms-lab-encoder/RefCOCO", "data/val-00000-of-00004.parquet", "refcoco", 152_138_231),
    ("lmms-lab-encoder/RefCOCO", "data/val-00001-of-00004.parquet", "refcoco", 217_257_428),
    ("lmms-lab-encoder/RefCOCO", "data/val-00002-of-00004.parquet", "refcoco", 382_645_907),
    ("lmms-lab-encoder/RefCOCO", "data/val-00003-of-00004.parquet", "refcoco", 390_523_008),
    ("FudanCVL/gRefCOCO", "grefs(unc).json", "grefcoco", 58_950_386),
    ("FudanCVL/gRefCOCO", "instances.json", "grefcoco", 120_213_916),
    ("sunzc-sunny/RefDrone", "RefDrone_test_mdetr.json", "refdrone", 3_287_485),
    ("sunzc-sunny/RefDrone", "refdrone_test_base64.tsv", "refdrone", 884_067_043),
]

# EvTTC (https://nail-hnu.github.io/EvTTC/download/download/): name -> (hdf5 Drive id, approx GB, gt_ttc Drive id)
EVTTC = {
    "CCRs-1-low-100%": ("1IRKsc70nwGkOcAmrkg5K3LuJf2hfzCz2", 3.22, "1l5_doDb30GsscNAtJquthr96RYZUXGBy"),
    "CCRs-1-medium-100%": ("1pubHCSs0dCes1jnfKQmTU7Bz5wOt2GSY", 3.59, "1cTwpIZIsRucXClgz8loDjxfaCFMGzN9C"),
    "CCRs-1-high-100%": ("1vH-eQAW7Wzgg3rnjj8X-oMPF4OY7HZP3", 3.22, "1wal9fIaBpnUwsqnNiW-2yLPGq2uNC4ES"),
    "CCRs-1-low-50%": ("1aVrZlgUG9_XF0jxyLNpbfzTR6-2EaEtp", 4.84, "1zEn5STm-3g4R0tv5PWfDddTRrJ61Gc0M"),
    "CCRs-1-medium-50%": ("1hrm_6cFoq-Axh6r_ej5qCjCN2aEhEZQC", 4.30, "17O7JDpDes0_f7MVvYWvsBfOaaxKF63LU"),
    "CCRs-1-high-50%": ("1iYp9zNcXtY2ciqbR2XUZhDKT5s9mP-LQ", 7.06, "1WZsF3vOUpozFj3Zl6b0mdZEOSAbbYf2e"),
    "CCRs-1-low-0%": ("1iY0RIMoTPj0QV7_i4wy29dIyqCr1jQpo", 5.02, "1maTtgLAlCAIs7HtN_aoCbgqHg6_STeOM"),
    "CCRs-1-medium-0%": ("15FePYRua1ZApfD3_XDMJzvqYA-9a3fc-", 4.31, "1oIt07qqtrhqQ-bk9CJ4H36ZRPF8ayzB1"),
    "CCRs-1-high-0%": ("19AXe6M_on8-6-Ma1DA61D7VDBgjM7Oj0", 6.98, "1JM7hJ9_kmVb540SO_kt73iueKr437xe0"),
    "CCRs-2-low-100%": ("1WryT8rzEeKHV7yiKs_sxUWarYXig8M6P", 4.86, "13Kv8s6lR0RBDB5VnadbdUhuGNASHBSY8"),
    "CCRs-2-medium-100%": ("1si2ueUx9j_jH0LLOh07M0v62PtS2Y7se", 5.26, "1wE88B6cryhHiFTTprsdzrHdqOdndoxhq"),
    "CCRs-2-high-100%": ("1sfbHjkhBcLUs9puFsYslJknPpHkDNHD1", 6.36, "1GUmIGGE7GYo7UEc9Lvq2PvIkRpSHMup9"),
    "CCRs-3-low-100%": ("1O_YJkuJGizZ3leqDxoc4SkBSHvnCl9rV", 4.98, "1ZbOT6_7aOipgSyoSpWUA0QuI4UxRX0cb"),
    "CCRs-3-medium-100%": ("1XiNqRFEq8dp_xutmioWYL9EvC3Kr_66m", 5.17, "1gyczRGD3LzFGm0xvBGl6vLzVlqIQRFkY"),
    "CCRs-side-low": ("1G3n7TIDlXBEHXu2IFSglQ_Ham1FeH-oM", 4.48, "1xY4ErB9ciicnaP5V9hkmDzw7D7DN0A75"),
    "CCRs-side-medium": ("17Ph0WUvkNLF4g7AUb5QT1JMqa0trkYMI", 4.26, "1AdWsom8N1yPUM3rxHMZUQS_-FaRtoIWz"),
    "CCRs-side-high": ("1dUnAqWo8JR7P-MyryuD6ZGntC2o6SGJu", 5.17, "1O_pN0gVgrqMN5ekQQDjvA4g73_IqWy-o"),
    "CCRm-low-100%": ("1OqxMiQP8dUBZdiYdhAs_51VE_4iHBVv3", 5.85, "138lYJFbto7y5jSeBnfI5_DPqWXmINxqP"),
    "CCRm-medium-100%": ("16_xABfpzanR2btb1rT_SgQtG1XY8N7C5", 7.70, "1bcDgPVkrhQFROTGZkedVbSeq8Gjo6EXy"),
    "CCRm-low-50%": ("1c29LzBsnp06Q55uPVl2BvfkRBlxlHyY0", 5.27, "1hLoV2Pu05NokTT61zm83I9KMFBMXyeyX"),
    "CCRm-medium-50%": ("1xTYFRU8UYTBmB9_qyeoB_P7BxnuW7vhY", 5.44, "1haMG2TTFzQfv73cUGB0kCLJvnL5HkSdF"),
    "CCRm-low-0%": ("15ggKyIEfg722U_1S9l2GOckYaip5Lsel", 6.79, "1jfixSuzN3MTLS7hXpTAbyRreqBfgJxco"),
    "CCRm-medium-0%": ("1gf5kpyeEPHVH6l4KGdrhBOfnYkPmdihN", 6.47, "1gF2as6kRgjvyJiTgPuW9_7qYG7EgUOBw"),
    "CPLA-low": ("10oKP-BrkexYN33oIJSWg4-lWdIRzv31Y", 7.01, "1GTuIiaYRJuetAsPSoJU-56zyQaydREJg"),
    "CPLA-medium": ("1qnu1-oD7zKMxKDCWSl0_eUW_HRIw7A2O", 6.13, "1iov7gaCyyXQR-OIfwTMkgegWqMz3hWOd"),
    "CPLA-high": ("1Qg4bEOqp7gmNTc-N20KUgejiRCrbl1CN", 6.52, "12YFy6S-5V5Kbdl5o2MyBzfGR4exdKHvb"),
    "CPNA-low": ("1mdQwShlLrZWCxixuMpuvoqbznPFhzLEf", 6.99, "1bxvzAlE44bAZUMazvayGIcFoRVw0VVjI"),
    "CPNA-medium": ("16FDA4PVOHaVW2S7XkKokwmMu0jKdmgfJ", 6.42, "1YfXc-wsuvuUTTU2cAeGHlphVxZGCIaso"),
    "CPNA-high": ("1JeiAg3bItmdM11Epk5i7Cu1xw0so8Ihp", 7.22, "1NUUYHzaozYThWhpiVuTKVtNF_E58Mqh7"),
    "CPNAO-low": ("1JtNRASbCC6AuC1eM30YVF7gbPuVFcN8q", 7.60, "1qQionqh1RF1y08D2pW8GJgyUtBI1zSVy"),
    "CPNAO-medium": ("1l6HkXjfDuxnfRGZjZA69kw6aIKnwBDwB", 5.97, "1b2RZZ5_7mGOap__je-L-fm7bPAwWhRwL"),
    "CPNAO-high": ("1SHGohBqHiide2mWdVfvS8vqWkRo9gAVI", 5.86, "1UghCyGkUzgc46kkoj7StRRWSURkhosCV"),
}
# sequences whose (big) event files we download; gt_ttc.csv is fetched for all 32 (tiny)
EVTTC_EVENTS = ["CCRs-1-low-100%", "CCRs-1-medium-100%",            # tuning
                "CCRs-2-low-100%", "CCRs-3-low-100%",                # held-out: straight approaches
                "CCRs-1-low-0%", "CCRs-side-low", "CPNA-low"]        # held-out: offset, side, crossing
EVTTC_EXTRA = ["CCRs-1-low-50%", "CCRs-2-medium-100%", "CCRm-low-100%", "CPLA-low", "CCRs-side-medium"]

# MVSEC indoor_flying HDF5 (https://daniilidis-group.github.io/mvsec/download/ -> Drive folder "hdf5/indoor_flying")
MVSEC = {
    "indoor_flying1_data.hdf5": "18lISHaEtIHxTETuuNHBRHPTtsVhq29l_",
    "indoor_flying1_gt.hdf5": "1U9NChDGHdBGVSZrQJeQLSG0_i_z3NquN",
    "indoor_flying2_data.hdf5": "1BD7cVNUdDgvqTYPdzxy9Tcyl1FrjhrjF",
    "indoor_flying2_gt.hdf5": "1zKJS-2Ayn2FitjRw40x_qVYLQDmh-C4u",
    "indoor_flying3_data.hdf5": "1Q7Mm_oZrSI_cTRktY8LcUaLSrGUmAERJ",
    "indoor_flying3_gt.hdf5": "1DnT5SOOuKP2xuM3clMd_L54qnRG-JOI6",
    "indoor_flying4_data.hdf5": "1bngs9QbVX3KtESrPLyXJbGyxuZI8j9tb",
    "indoor_flying4_gt.hdf5": "1UweN8PPaNlG27qp-ORc89gFRIzaid38o",
}

_lock = threading.Lock()


class Status:
    def __init__(self, path):
        self.path = path
        self.d = json.load(open(path)) if os.path.exists(path) else {}

    def set(self, key, **kw):
        with _lock:
            self.d.setdefault(key, {}).update(kw, t=time.strftime("%Y-%m-%d %H:%M:%S"))
            tmp = self.path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self.d, f, indent=1)
            os.replace(tmp, self.path)


def log(*a):
    with _lock:
        print(time.strftime("%H:%M:%S"), *a, flush=True)


def size_ok(path, approx, tol=0.12):
    return os.path.exists(path) and (approx is None or abs(os.path.getsize(path) - approx) <= tol * approx)


def get_hf(repo, fname, sub, approx, root, st):
    from huggingface_hub import hf_hub_download
    dest_dir = os.path.join(root, sub)
    final = os.path.join(dest_dir, os.path.basename(fname))
    key = f"hf:{repo}/{fname}"
    if size_ok(final, approx, 0.02):
        st.set(key, state="done", bytes=os.path.getsize(final), path=final)
        return
    st.set(key, state="downloading")
    log("HF  ", repo, fname)
    p = hf_hub_download(repo_id=repo, filename=fname, repo_type="dataset", local_dir=os.path.join(dest_dir, "_hf"))
    os.makedirs(dest_dir, exist_ok=True)
    os.replace(p, final)
    st.set(key, state="done", bytes=os.path.getsize(final), path=final)
    log("done", final, os.path.getsize(final))


DRIVE_URL = os.environ.get("ND_DRIVE_URL", "https://drive.usercontent.google.com/download?id={id}&export=download&confirm=t")


def _drive_fetch(file_id, part, key):
    """One attempt: stream the file into `part`, resuming from its current size. Returns the total
    size the server reports. Uses Drive's direct download URL with confirm=t (gdown 6.5 stopped
    getting past the "too large to scan for viruses" page for big files)."""
    import requests
    have = os.path.getsize(part) if os.path.exists(part) else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    with requests.get(DRIVE_URL.format(id=file_id), headers=headers, stream=True, timeout=120) as r:
        if r.status_code == 416:  # nothing left to fetch
            return have
        if r.status_code not in (200, 206):
            raise RuntimeError(f"HTTP {r.status_code}")
        if "text/html" in r.headers.get("Content-Type", ""):
            m = re.search(r"<title>(.*?)</title>", r.text, re.S)
            raise RuntimeError("Drive answered with a web page: " + (m.group(1).strip() if m else r.text[:200]))
        cr = r.headers.get("Content-Range", "")
        if r.status_code == 206 and "/" in cr:
            total = int(cr.rsplit("/", 1)[1])
        else:  # full answer: start over
            have = 0
            total = int(r.headers.get("Content-Length", "0")) or None
        mode = "ab" if have else "wb"
        got, next_log = have, have + 1_000_000_000
        with open(part, mode) as f:
            for chunk in r.iter_content(chunk_size=8 << 20):
                f.write(chunk)
                got += len(chunk)
                if got >= next_log:
                    log("    ", key, f"{got / 1e9:.1f} / {total / 1e9 if total else float('nan'):.1f} GB")
                    next_log += 1_000_000_000
        return total if total is not None else got


MIN_FREE = 30 * 2**30  # bytes left free on the disk at all times (main() sets it from --min-free-gb)


def get_drive(file_id, final, approx, key, st):
    if size_ok(final, approx):
        st.set(key, state="done", bytes=os.path.getsize(final), path=final)
        return
    part0 = final + ".part"
    need = (approx or 0) - (os.path.getsize(part0) if os.path.exists(part0) else 0)
    free = shutil.disk_usage(os.path.dirname(os.path.abspath(final)) if os.path.exists(os.path.dirname(os.path.abspath(final))) else ".").free
    if free - need < MIN_FREE:
        st.set(key, state="skipped-disk-full", free_gb=round(free / 2**30, 1), need_gb=round(need / 2**30, 1))
        log("SKIP", key, f"not enough disk: {free / 2**30:.0f} GiB free, needs {need / 2**30:.1f} GiB + {MIN_FREE / 2**30:.0f} GiB reserve")
        return
    os.makedirs(os.path.dirname(final), exist_ok=True)
    st.set(key, state="downloading", path=final)
    log("GDRV", key)
    part = final + ".part"
    total = None
    for attempt in range(6):
        try:
            total = _drive_fetch(file_id, part, key)
            if total and os.path.getsize(part) >= total:
                os.replace(part, final)
                break
            log("  incomplete", key, os.path.getsize(part), "of", total, "- resuming")
        except Exception as e:  # network hiccup / quota page
            log("  retry", key, attempt + 1, repr(e)[:200])
            time.sleep(15 * (attempt + 1))
    if not (os.path.exists(final) and os.path.getsize(final) > 0):
        st.set(key, state="failed", browser_link=f"https://drive.google.com/file/d/{file_id}/view",
               hint="Open the link in a browser, download it, and save it as " + final)
        log("FAIL", key, "-> open https://drive.google.com/file/d/%s/view and save as %s" % (file_id, final))
        return
    n = os.path.getsize(final)
    st.set(key, state="done" if size_ok(final, approx) else "done-size-unexpected", bytes=n, path=final)
    log("done", final, n)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--only", choices=["hf", "evttc-gt", "mvsec", "evttc", "extra", "evttc-all"], nargs="*")
    ap.add_argument("--min-free-gb", type=float, default=30.0, help="never fill the disk below this")
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    global MIN_FREE
    MIN_FREE = int(a.min_free_gb * 2**30)
    root = os.path.abspath(a.root)
    os.makedirs(root, exist_ok=True)
    st = Status(os.path.join(root, "download_status.json"))
    want = set(a.only or ["hf", "evttc-gt", "mvsec", "evttc"])
    jobs = []
    if "hf" in want:
        jobs += [("hf", (r, f, s, n, root, st)) for r, f, s, n in HF]
    if "evttc-gt" in want:
        for name, (_, _, gid) in EVTTC.items():
            jobs.append(("drive", (gid, os.path.join(root, "evttc", name, "gt_ttc.csv"), None, f"evttc:{name}:gt", st)))
    seqs = (EVTTC_EVENTS if "evttc" in want else []) + (EVTTC_EXTRA if "extra" in want else [])
    if "evttc-all" in want:  # all 32 sequences (about 182 GB in total)
        seqs = list(EVTTC)
    for name in dict.fromkeys(seqs):
        hid, gb, _ = EVTTC[name]
        jobs.append(("drive", (hid, os.path.join(root, "evttc", name, name + ".hdf5"), gb * 2**30, f"evttc:{name}:hdf5", st)))
    if "mvsec" in want:
        for fn, fid in MVSEC.items():
            jobs.append(("drive", (fid, os.path.join(root, "mvsec", fn), None, f"mvsec:{fn}", st)))
    log(f"{len(jobs)} files to check/download into {root}")

    def run(job):
        kind, args = job
        try:
            (get_hf if kind == "hf" else get_drive)(*args)
        except Exception:
            key = f"hf:{args[0]}/{args[1]}" if kind == "hf" else args[3]
            st.set(key, state="failed", error=traceback.format_exc()[-800:])
            log("FAIL", key, traceback.format_exc()[-400:])

    hf_jobs = [j for j in jobs if j[0] == "hf"]
    drive_jobs = [j for j in jobs if j[0] == "drive"]
    with cf.ThreadPoolExecutor(max_workers=a.workers + 1) as ex:
        futs = [ex.submit(run, j) for j in hf_jobs]          # HF first: the VLM tests need it
        futs += [ex.submit(run, j) for j in drive_jobs]
        for f in cf.as_completed(futs):
            f.result()
    bad = {k: v for k, v in st.d.items() if v.get("state") != "done"}
    log("FINISHED.", len(st.d) - len(bad), "ok,", len(bad), "not ok")
    for k, v in bad.items():
        log("  ", k, v.get("state"), v.get("browser_link", ""))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
