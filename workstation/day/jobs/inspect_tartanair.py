"""Unpack one TartanAir V2 trajectory (P009) of AbandonedFactory and describe the event file, depth and pose."""
import io, os, sys, zipfile
import numpy as np
D = r"data\tartanair2\AbandonedFactory\Data_easy"
OUT = os.path.join(D, "P009")
os.makedirs(OUT, exist_ok=True)
with zipfile.ZipFile(os.path.join(D, "events_lcam_front.zip")) as z:
    for n in z.namelist():
        if "/P009/" in n and not n.endswith("/"):
            dst = os.path.join(OUT, os.path.basename(n))
            if not os.path.exists(dst):
                with z.open(n) as s, open(dst, "wb") as f:
                    while True:
                        b = s.read(8 << 20)
                        if not b:
                            break
                        f.write(b)
            print("unpacked", dst, os.path.getsize(dst))
import h5py
try:
    import hdf5plugin  # noqa: F401  (blosc/zstd filters used by event files)
    print("hdf5plugin", hdf5plugin.version)
except ImportError as e:
    print("no hdf5plugin:", e)
with h5py.File(os.path.join(OUT, "events_lcam_front.h5"), "r") as h:
    def show(name, o):
        if isinstance(o, h5py.Dataset):
            print(f"  {name}: shape {o.shape} dtype {o.dtype} chunks {o.chunks} compression {o.compression} filters {list(o._filters.keys()) if hasattr(o, '_filters') else ''}")
            try:
                first = o[:5] if o.ndim else o[()]
                last = o[-3:] if o.ndim and o.shape[0] > 3 else []
                print(f"     first {np.asarray(first).tolist()} last {np.asarray(last).tolist()}")
            except OSError as e:
                print("     could not read:", e)
        else:
            print(f"  group {name}")
        for k, v in o.attrs.items():
            print(f"     attr {k} = {v}")
    for k, v in h.attrs.items():
        print("  file attr", k, "=", v)
    h.visititems(show)
pose = np.loadtxt(os.path.join(OUT, "pose_lcam_front.txt"))
print("pose (events folder):", pose.shape, pose[:2].tolist())
from PIL import Image
with zipfile.ZipFile(os.path.join(D, "depth_lcam_front.zip")) as z:
    names = sorted(n for n in z.namelist() if "/P009/" in n and n.endswith(".png"))
    print("depth frames P009:", len(names), names[:2])
    a = np.asarray(Image.open(io.BytesIO(z.read(names[100]))))
    print("depth png", a.shape, a.dtype)
    dep = a.view("<f4").squeeze()
    print("as float32:", dep.shape, "min", float(dep.min()), "median", float(np.median(dep)), "max", float(dep.max()))
    for n in z.namelist():
        if "/P009/" in n and n.endswith(".txt"):
            print(n, z.read(n)[:300])
with zipfile.ZipFile(os.path.join(D, "image_lcam_front.zip")) as z:
    for n in z.namelist():
        if "/P009/" in n and n.endswith(".txt"):
            t = z.read(n).decode().splitlines()
            print(n, len(t), "lines; first:", t[:2])
