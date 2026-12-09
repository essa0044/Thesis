#!/usr/bin/env python3
"""Live preview of the RealSense for setting up a test (the Jetson has no screen): serves the colour picture with the
depth laid over it, the measured centre region (--roi, as in realsense_bench.py depth) and the median depth there, as
a web page. Open it in the workstation's browser: http://192.168.55.1:8090

    $PY $ND/rs_preview.py --roi 0.05          # Ctrl+C to stop (it holds the camera: stop it before a test)
"""
import _path  # noqa: F401
import argparse
import io
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

from realsense_bench import depth_overlay

PAGE = b"""<!doctype html><meta charset=utf-8><title>RealSense preview</title>
<body style="margin:0;background:#111;color:#eee;font-family:sans-serif">
<img src="/stream" style="width:100%;max-width:1280px;display:block;margin:auto">
<p style="text-align:center">Box = measured region. Depth over colour: red near, blue far, no tint = no depth.</p>"""


def roi_box(w, h, roi):
    """Pixel corners of the centre region (same as depth_stats in realsense_bench)."""
    rw, rh = max(1, int(w * roi)), max(1, int(h * roi))
    x0, y0 = (w - rw) // 2, (h - rh) // 2
    return x0, y0, x0 + rw, y0 + rh


def render(rgb, depth_m, roi):
    """JPEG bytes: depth over colour, the region's box and its median depth; also returns the median (m)."""
    h, w = depth_m.shape[:2]
    x0, y0, x1, y1 = roi_box(w, h, roi)
    patch = depth_m[y0:y1, x0:x1]
    ok = patch[np.isfinite(patch) & (patch > 0)]
    med = float(np.median(ok)) if ok.size else None
    fill = ok.size / max(1, patch.size)
    img = depth_overlay(rgb, depth_m)
    text = f"centre {med:.3f} m  fill {fill:.0%}" if med is not None else "centre: no depth"
    try:
        from PIL import Image, ImageDraw
        im = Image.fromarray(img)
        d = ImageDraw.Draw(im)
        for k in range(3):
            d.rectangle([x0 - k, y0 - k, x1 + k, y1 + k], outline=(255, 255, 0))
        d.line([(w // 2, 0), (w // 2, h)], fill=(255, 255, 255))
        d.line([(0, h // 2), (w, h // 2)], fill=(255, 255, 255))
        d.rectangle([0, 0, 360, 34], fill=(0, 0, 0))
        try:
            from PIL import ImageFont
            font = ImageFont.load_default(size=26)
        except Exception:
            font = None
        d.text((8, 4), text, fill=(255, 255, 0), font=font)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=75)
        return buf.getvalue(), med
    except ImportError:
        import cv2  # type: ignore
        bgr = np.ascontiguousarray(img[:, :, ::-1])
        cv2.rectangle(bgr, (x0, y0), (x1, y1), (0, 255, 255), 3)
        cv2.line(bgr, (w // 2, 0), (w // 2, h), (255, 255, 255), 1)
        cv2.line(bgr, (0, h // 2), (w, h // 2), (255, 255, 255), 1)
        cv2.putText(bgr, text, (8, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 255), 2)
        return cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, 75])[1].tobytes(), med


def make_handler(state):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path == "/stream":
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.end_headers()
                last = None
                try:
                    while not state["stop"]:
                        jpg = state["jpg"]
                        if jpg is None or jpg is last:
                            time.sleep(0.05)
                            continue
                        last = jpg
                        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                         + str(len(jpg)).encode() + b"\r\n\r\n" + jpg + b"\r\n")
                except (BrokenPipeError, ConnectionResetError):
                    return
            else:
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(PAGE)
    return H


def start(cams, roi=0.1, port=8090, fps=5.0):
    """Serve the preview in background threads while another program uses the same camera object (e.g.
    realsense_bench.py depth --preview). Returns a stop() function."""
    state = {"jpg": None, "stop": False}
    srv = ThreadingHTTPServer(("0.0.0.0", port), make_handler(state))
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def loop():
        last = 0
        while not state["stop"]:
            f = cams.wait_new(last, timeout_s=1.0)
            if f is None:
                continue
            last = f.idx
            try:
                state["jpg"], _ = render(f.rgb, f.depth_m, roi)
            except Exception:
                pass
            time.sleep(max(0.0, 1.0 / fps - 0.01))
    threading.Thread(target=loop, daemon=True).start()
    print(f"preview at http://192.168.55.1:{port}", flush=True)

    def stop():
        state["stop"] = True
        srv.shutdown()
        srv.server_close()
    return stop


def main(argv=None, cams=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--roi", type=float, default=0.1)
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--fps", type=float, default=5.0, help="pictures per second sent to the browser")
    ap.add_argument("--color", type=int, nargs=3, default=[1280, 720, 15])
    ap.add_argument("--depth", type=int, nargs=3, default=[848, 480, 30])
    ap.add_argument("--emitter", choices=["on", "off"], default="on")
    ap.add_argument("--seconds", type=float, default=None, help="stop by itself (tests)")
    a = ap.parse_args(argv)
    if cams is None:
        from neurodrone.realsense import RealSenseCameras
        cams = RealSenseCameras(color=tuple(a.color), depth=tuple(a.depth), emitter=a.emitter == "on", imu=False)
    state = {"jpg": None, "stop": False}
    srv = ThreadingHTTPServer(("0.0.0.0", a.port), make_handler(state))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"preview at http://192.168.55.1:{a.port}  (Ctrl+C to stop)", flush=True)
    t0, last, last_print = time.monotonic(), 0, 0.0
    try:
        while a.seconds is None or time.monotonic() - t0 < a.seconds:
            f = cams.wait_new(last, timeout_s=2.0)
            if f is None:
                continue
            last = f.idx
            state["jpg"], med = render(f.rgb, f.depth_m, a.roi)
            if time.monotonic() - last_print > 1.0:
                print(f"  centre {med:.3f} m" if med is not None else "  centre: no depth", flush=True)
                last_print = time.monotonic()
            time.sleep(max(0.0, 1.0 / a.fps - 0.01))
    except KeyboardInterrupt:
        pass
    finally:
        state["stop"] = True
        srv.shutdown()
        cams.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
