#!/usr/bin/env python3
"""Flash a signed firmware image into a RealSense D400 camera (what Intel's rs-fw-update does), with pip pyrealsense2
only - for the lab workstation (Ubuntu), so the firmware change is NOT done on the Jetson (firmware updates on
JetPack 6 with IMU cameras can hang in update mode).

    python rs_fw_update.py                                  # show the camera and its firmware, change nothing
    python rs_fw_update.py ~/Downloads/D400_Series_FW_5_13_0_50.zip    # flash (zip or .bin); asks before flashing

Route 1 (jetson/README.md) needs firmware 5.13.0.50 for Isaac ROS 3.2. Do not unplug the camera while it flashes
(about a minute). If it is left in update/recovery mode, run the same command again: it flashes the device it finds
in that mode. Needs: pip install pyrealsense2; librealsense's udev rules (else run with sudo).
"""
import argparse
import io
import os
import sys
import time
import zipfile


def load_image(path):
    """Bytes of the signed image: a .bin file, or the Signed_Image_UVC_*.bin inside Intel's firmware zip."""
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if os.path.basename(n).lower().startswith("signed_image")
                     and n.lower().endswith(".bin")]
            if len(names) != 1:
                raise SystemExit(f"expected one Signed_Image_*.bin in {path}, found {names or 'none'}")
            return os.path.basename(names[0]), z.read(names[0])
    with open(path, "rb") as f:
        return os.path.basename(path), f.read()


def info(rs, d, key):
    try:
        return d.get_info(getattr(rs.camera_info, key))
    except Exception:
        return None


def describe(rs, d):
    mode = "UPDATE/RECOVERY mode" if d.is_update_device() else f"firmware {info(rs, d, 'firmware_version')}"
    return f"{info(rs, d, 'name')}  serial {info(rs, d, 'serial_number')}  {mode}  USB {info(rs, d, 'usb_type_descriptor')}"


def wait_for(rs, ctx, want_update, timeout_s=30.0):
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        for d in ctx.query_devices():
            if bool(d.is_update_device()) == want_update:
                return d
        time.sleep(1.0)
    return None


def main(argv=None, ask=input):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image", nargs="?", help="firmware zip or Signed_Image_UVC_*.bin; without it: only show")
    ap.add_argument("--yes", action="store_true", help="do not ask before flashing")
    a = ap.parse_args(argv)
    import pyrealsense2 as rs
    ctx = rs.context()
    devs = list(ctx.query_devices())
    if not devs:
        print("no RealSense found: plug it into a USB 3 port; check udev rules (or run with sudo)")
        return 1
    if len(devs) > 1:
        print("more than one RealSense: plug in only the one to flash")
        return 1
    d = devs[0]
    print("found:", describe(rs, d))
    if not a.image:
        return 0
    name, img = load_image(os.path.expanduser(a.image))
    print(f"image: {name} ({len(img)} bytes)")
    data = list(img)
    if not d.is_update_device():
        upd = d.as_updatable()
        if not upd.check_firmware_compatibility(data):
            print("the camera says this image does not fit it - nothing flashed")
            return 1
        if not a.yes and ask(f"Flash {name} now? Do not unplug the camera until it says done. [y/N] ").strip().lower() != "y":
            print("nothing flashed")
            return 1
        print("switching the camera to update mode ...", flush=True)
        upd.enter_update_state()
        d = wait_for(rs, ctx, want_update=True)
        if d is None:
            print("the camera did not come back in update mode within 30 s: unplug/replug and run this again")
            return 1
    else:
        print("the camera is already in update/recovery mode: flashing it")
    last = [-1]

    def progress(p):
        pct = int(p * 100)
        if pct >= last[0] + 10:
            print(f"  {pct} %", flush=True)
            last[0] = pct
    d.as_update_device().update(data, progress)
    print("flashed; waiting for the camera to restart ...", flush=True)
    time.sleep(3.0)
    d = wait_for(rs, ctx, want_update=False, timeout_s=60.0)
    if d is None:
        print("the camera did not come back within 60 s: unplug and replug it, then run this without an image to check")
        return 1
    print("done:", describe(rs, d))
    return 0


if __name__ == "__main__":
    sys.exit(main())
