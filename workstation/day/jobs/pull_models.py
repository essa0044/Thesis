"""Pull Ollama models through the local server's API, with retries (a pull resumes where it stopped)."""
import json, sys, time, urllib.request

URL = "http://127.0.0.1:11434"


def up():
    try:
        urllib.request.urlopen(URL + "/api/version", timeout=5).read()
        return True
    except Exception:
        return False


def have(m):
    try:
        tags = json.loads(urllib.request.urlopen(URL + "/api/tags", timeout=10).read())["models"]
        return any(t["name"] == m for t in tags)
    except Exception:
        return False


def pull(m):
    req = urllib.request.Request(URL + "/api/pull", data=json.dumps({"model": m, "stream": True}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    last, t0 = -10, time.time()
    with urllib.request.urlopen(req, timeout=600) as r:
        for line in r:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if "error" in d:
                raise RuntimeError(d["error"])
            if d.get("total") and d.get("completed") is not None:
                pct = 100 * d["completed"] / d["total"]
                if pct >= last + 10:
                    print(f"  {m}: {pct:.0f} % of {d['total'] / 1e9:.1f} GB", flush=True)
                    last = pct
            elif d.get("status") and "pulling" not in d["status"]:
                print(f"  {m}: {d['status']}", flush=True)
    print(f"{m}: pulled in {time.time() - t0:.0f} s", flush=True)


def main(models):
    for _ in range(120):  # the GPU job starts the server; wait up to 20 min for it
        if up():
            break
        time.sleep(10)
    bad = []
    for m in models:
        for attempt in range(1, 6):
            if have(m):
                print(f"{m}: present", flush=True)
                break
            try:
                print(f"{m}: pull, attempt {attempt}  {time.strftime('%a %H:%M:%S')}", flush=True)
                pull(m)
            except Exception as e:  # server restarted by the GPU job, network hiccup: wait and resume
                print(f"{m}: {e!r}", flush=True)
                time.sleep(60 * attempt)
                while not up():
                    time.sleep(30)
        if not have(m):
            bad.append(m)
    print("not pulled:", bad, flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
