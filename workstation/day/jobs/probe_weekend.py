"""Facts needed to plan the weekend runs: free disk, cores, Ollama state, full task sizes, quant tags."""
import json, os, shutil, sys, time, urllib.request
base = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(base, "neurodrone", "scripts"))
sys.path.insert(0, os.path.join(base, "neurodrone"))
data = os.path.join(base, "data")
du = shutil.disk_usage(base)
print(f"disk: total {du.total/2**30:.0f} GiB, free {du.free/2**30:.0f} GiB")
print("cpu logical:", os.cpu_count())
tot = 0
for root, _, files in os.walk(os.path.join(data, "evttc")):
    for f in files:
        tot += os.path.getsize(os.path.join(root, f))
print(f"data/evttc: {tot/2**30:.1f} GiB;", "sequences with events:",
      sorted(d for d in os.listdir(os.path.join(data, "evttc")) if os.path.exists(os.path.join(data, "evttc", d, d + ".hdf5"))))
try:
    with urllib.request.urlopen("http://127.0.0.1:11434/api/version", timeout=5) as r: print("ollama:", r.read().decode())
    with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=5) as r:
        print("models:", [(m["name"], round(m["size"] / 1e9, 1)) for m in json.loads(r.read())["models"]])
except Exception as e:
    print("ollama not reachable:", e)
for tag in ["2b-instruct-q8_0", "2b-instruct-bf16", "4b-instruct-q8_0", "4b-instruct-bf16", "8b-instruct-q8_0", "30b-a3b-instruct", "32b-instruct"]:
    req = urllib.request.Request(f"https://registry.ollama.ai/v2/library/qwen3-vl/manifests/{tag}",
                                 headers={"Accept": "application/vnd.docker.distribution.manifest.v2+json"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            m = json.loads(r.read()); print("registry", tag, r.status, round(sum(l.get("size", 0) for l in m.get("layers", [])) / 1e9, 2), "GB")
    except Exception as e:
        print("registry", tag, "ERR", e)
import bench_grounding as bg
t = time.time()
import pyarrow.parquet as pq
for split in ["testA", "testB", "val"]:
    d = os.path.join(data, "refcoco"); rows = sents = 0
    for f in sorted(x for x in os.listdir(d) if x.startswith(split + "-") and x.endswith(".parquet")):
        for a in pq.read_table(os.path.join(d, f), columns=["answer"]).column("answer").to_pylist():
            rows += 1; sents += len([s for s in (a or []) if s])
    print(f"refcoco {split}: {rows} rows (objects), {sents} expressions")
refs = json.load(open(os.path.join(data, "grefcoco", "grefs(unc).json")))
for split in ["val", "testA", "testB"]:
    rs = [r for r in refs if r["split"] == split]
    print(f"grefcoco {split}: {len(rs)} refs, no-target {sum(r['no_target'] for r in rs)}, multi {sum((not r['no_target']) and len(r['ann_id']) > 1 for r in rs)}, single {sum((not r['no_target']) and len(r['ann_id']) == 1 for r in rs)}, sentences {sum(len(r['sentences']) for r in rs)}")
js = json.load(open(os.path.join(data, "refdrone", "RefDrone_test_mdetr.json")))
by = {}
for a in js.get("annotations", js.get("annotaions", [])): by.setdefault(a["image_id"], []).append(a)
n1 = n0 = nm = 0
for im in js["images"]:
    a = [x for x in by.get(im["id"], []) if not x.get("empty", 0) and x.get("bbox") and x["bbox"][2] > 0]
    n1 += len(a) == 1; n0 += len(a) == 0; nm += len(a) > 1
print(f"refdrone test: {len(js['images'])} expressions, single {n1}, none {n0}, multi {nm}")
print(f"counted in {time.time() - t:.0f}s")
