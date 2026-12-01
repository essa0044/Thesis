"""Why does Ollama answer HTTP 500? Try text-only and image requests on each model, both APIs, print the bodies."""
import base64, io, json, sys, time, urllib.request, urllib.error
import numpy as np
from PIL import Image

sys.path.insert(0, r"C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis\neurodrone")
from neurodrone.vlm import SYSTEM_PROMPT, build_prompt, encode_jpeg

B = "http://127.0.0.1:11434"
img = np.zeros((420, 644, 3), np.uint8); img[100:300, 200:400] = (220, 30, 30)
jpeg, sent = encode_jpeg(img, max_side=1024, quality=90)
b64 = base64.b64encode(jpeg).decode()
print("sent size", sent, "jpeg bytes", len(jpeg))


def post(path, body):
    req = urllib.request.Request(B + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, r.read().decode()[:400], time.time() - t0
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:600], time.time() - t0
    except Exception as e:  # noqa: BLE001
        return None, repr(e)[:300], time.time() - t0


for m in sys.argv[1:]:
    print("=" * 20, m)
    print(" native text  ", post("/api/chat", {"model": m, "stream": False, "messages": [{"role": "user", "content": "Say OK."}]}))
    print(" native image ", post("/api/chat", {"model": m, "stream": False, "messages": [
        {"role": "user", "content": "Where is the red square? Answer with a bounding box.", "images": [b64]}]}))
    print(" v1 image     ", post("/v1/chat/completions", {"model": m, "temperature": 0, "max_tokens": 256, "messages": [
        {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}},
                                     {"type": "text", "text": "Where is the red square?"}]}]}))
    print(" v1 drone     ", post("/v1/chat/completions", {"model": m, "temperature": 0, "max_tokens": 256, "messages": [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}},
                                     {"type": "text", "text": build_prompt("the red square")}]}]}))
