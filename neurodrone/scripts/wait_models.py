#!/usr/bin/env python3
"""Wait until the Ollama server lists all the given models (pulled), then exit 0; exit 1 on timeout."""
import json
import sys
import time
import urllib.request

models = sys.argv[1:]
deadline = time.time() + 3 * 3600
while time.time() < deadline:
    try:
        tags = json.loads(urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=5).read())
        have = {m["name"] for m in tags.get("models", [])} | {m["name"].replace(":latest", "") for m in tags.get("models", [])}
        missing = [m for m in models if m not in have]
        if not missing:
            print("all models present:", ", ".join(models), flush=True)
            sys.exit(0)
        print(time.strftime("%H:%M:%S"), "still missing:", ", ".join(missing), flush=True)
    except Exception as e:  # server not up yet
        print(time.strftime("%H:%M:%S"), "Ollama not reachable yet:", repr(e)[:120], flush=True)
    time.sleep(30)
print("timeout waiting for models", flush=True)
sys.exit(1)
