#!/usr/bin/env python3
"""Turn the benchmark outputs into markdown tables (for the thesis and the day summary).

    python scripts/report_results.py --results ..\\results --out ..\\results\\REPORT.md

Reads results/vlm/<run>/summary.json (bench_grounding.py) and results/events*/run.json, sweep.json
(eval_events.py). Only numbers that exist in those files are printed; nothing is filled in.
"""
import argparse
import glob
import json
import os
import re
import sys

# Qwen2.5-VL technical report (arXiv 2502.13923), Table 6, RefCOCO accuracy @ IoU 0.5, 3B model
PUBLISHED = {("qwen2.5vl:3b", "refcoco:val"): 89.1, ("qwen2.5vl:3b", "refcoco:testA"): 91.7,
             ("qwen2.5vl:3b", "refcoco:testB"): 84.0}


def pct(x, ci=None):
    if x is None:
        return "–"
    s = f"{100 * x:.1f}"
    if ci and all(c == c for c in ci):  # not NaN
        s += f" ({100 * ci[0]:.0f}–{100 * ci[1]:.0f})"
    return s


def vlm_tables(results):
    out = []
    for f in sorted(glob.glob(os.path.join(results, "vlm", "*", "summary.json"))):
        run = os.path.basename(os.path.dirname(f))
        rows = json.load(open(f))
        if not rows:
            continue
        out.append(f"\n### VLM run `{run}`\n")
        out.append("| model | task | prompt | max side | n | acc@IoU0.5 % (95% CI) | centre in box % | "
                   "no-target correct % | small-target acc % | valid % | latency median / p90 s | coords |")
        out.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
        for s in sorted(rows, key=lambda r: (r["task"], r["max_side"], r["prompt"], r["model"])):
            small = (s.get("by_size") or {}).get("small (<1% of image)")
            out.append("| {model} | {task} | {prompt} | {ms} | {n} | {acc} | {cin} | {nt} | {sm} | {v} | {l1:.2f} / {l2:.2f} | {c} |".format(
                model=s["model"], task=s["task"], prompt=s["prompt"], ms=s["max_side"], n=s.get("n"),
                acc=pct(s.get("acc_iou50"), s.get("acc_iou50_ci95")), cin=pct(s.get("centre_in_box")),
                nt=pct(s.get("no_target_correct"), s.get("no_target_correct_ci95")),
                sm=(pct(small["acc_iou50"]) + f" (n={small['n']})") if small else "–",
                v=pct(s.get("valid_rate")), l1=s.get("latency_s_median", float("nan")),
                l2=s.get("latency_s_p90", float("nan")), c=s.get("coords")))
        pub = [(s, PUBLISHED[(s["model"].replace("-fp16", ""), s["task"])]) for s in rows
               if (s["model"].replace("-fp16", ""), s["task"]) in PUBLISHED and s.get("acc_iou50") is not None]
        if pub:
            out.append("\nCompared with the published Qwen2.5-VL-3B numbers (technical report, Table 6):\n")
            out.append("| model | task | prompt | ours % | published % |")
            out.append("|---|---|---|---|---|")
            for s, p in pub:
                out.append(f"| {s['model']} | {s['task']} | {s['prompt']} | {pct(s['acc_iou50'], s.get('acc_iou50_ci95'))} | {p} |")
    return out


def event_tables(results):
    out = []
    for f in sorted(glob.glob(os.path.join(results, "events*", "run*.json"))):
        if os.path.basename(os.path.dirname(f)).endswith("_check"):  # short timing runs, not results
            continue
        rows = json.load(open(f))
        if not rows:
            continue
        out.append(f"\n### Event detectors `{os.path.relpath(f, results)}`\n")
        ev = [r for r in rows if r.get("dataset") == "EvTTC"]
        if ev:
            out.append("| sequence | split | category | detector | first-alarm TTC s | early onsets | onsets total | "
                       "alarm share last 3 s | CPU ms / 10 ms packet |")
            out.append("|---|---|---|---|---|---|---|---|---|")
            for r in ev:
                fa = r.get("first_alarm_ttc_s")
                sh = r.get("alarm_share_last_near")
                out.append(f"| {r['seq']} | {r['split']} | {r.get('category', '')} | {r['impl']} | "
                           f"{'–' if fa is None else f'{fa:.2f}'} | {r['early_alarm_onsets']} | {r['onsets_total']} | "
                           f"{'–' if sh is None else f'{100 * sh:.0f} %'} | {r['proc_ms_mean']:.1f} |")
        mv = [r for r in rows if r.get("dataset") == "MVSEC"]
        if mv:
            out.append("\n| MVSEC flight | detector | minutes | alarm onsets | false onsets / min | alarm share when TTC < 3 s |")
            out.append("|---|---|---|---|---|---|")
            for r in mv:
                fpm, sh = r.get("false_per_min"), r.get("alarm_share_in_near")
                out.append(f"| {r['seq']} | {r['impl']} | {r.get('minutes', 0):.1f} | {r['onsets_total']} | "
                           f"{'–' if fpm is None else f'{fpm:.2f}'} | {'–' if sh is None else f'{100 * sh:.0f} %'} |")
    return out


def beta_curve(results):
    """Spiking-detector trade-off over beta, on ALL sequences (sensitivity analysis, not tuning)."""
    import re
    by_beta = {}  # later sources replace earlier ones: theta0 96 runs (curve, curve2) win over the default run (theta0 6)
    for name, beta in (("events_default", 0.12), ("events_tuned", None)):
        f = os.path.join(results, name, "run.json")
        if os.path.exists(f):
            if beta is None:
                ch = os.path.join(results, "events_sweep", "chosen.json")
                beta = json.load(open(ch))["spiking"]["sp_beta"] if os.path.exists(ch) else None
            if beta is not None:
                by_beta[round(beta, 4)] = [r for r in json.load(open(f)) if r.get("impl") == "spiking"]
    for pattern in (os.path.join(results, "events_beta_curve", "curve_b*.json"),
                    os.path.join(results, "events_beta_curve2", "b*", "curve_b*.json")):
        for f in sorted(glob.glob(pattern)):
            by_beta[round(float(re.search(r"curve_b([0-9.]+)\.json$", f).group(1)), 4)] = json.load(open(f))
    runs = sorted(by_beta.items())
    if not runs:
        return []
    out = ["\n### Spiking detector: trade-off over beta (all sequences; sensitivity analysis, not tuning)\n",
           "| beta | collision approaches with an alarm at TTC <= 6 s | median first-alarm TTC s | early onsets (all EvTTC) | "
           "near-miss sequences with any alarm | MVSEC false onsets / min |", "|---|---|---|---|---|---|"]
    for beta, rows in runs:
        ev = [r for r in rows if r.get("dataset") == "EvTTC"]
        coll = [r for r in ev if r.get("category") == "collision course"]
        hit = [r for r in coll if r.get("first_alarm_ttc_s") is not None]
        fa = sorted(r["first_alarm_ttc_s"] for r in hit)
        near = [r for r in ev if r.get("category", "").startswith("near miss")]
        mv = [r for r in rows if r.get("dataset") == "MVSEC" and r.get("false_per_min") is not None]
        mins = sum(r["minutes"] for r in mv)
        fpm = sum(r["false_onsets"] for r in mv) / mins if mins else None
        out.append(f"| {beta:g} | {len(hit)} / {len(coll)} | {fa[len(fa) // 2]:.2f} | " if fa else f"| {beta:g} | 0 / {len(coll)} | – | ")
        out[-1] += (f"{sum(r['early_alarm_onsets'] for r in ev)} | {sum(1 for r in near if r['onsets_total'] > 0)} / {len(near)} | "
                    f"{'–' if fpm is None else f'{fpm:.1f}'} |")
    return out


def cv_section(results):
    f = os.path.join(results, "events_cv", "cv.json")
    if not os.path.exists(f):
        return []
    c = json.load(open(f))
    h = c["held_out"]
    out = ["\n### Spiking detector: beta chosen by leave-one-sequence-out cross-validation\n",
           f"Rule: {c['rule']}. Betas tested: {', '.join(f'{b:g}' for b in c['betas_tested'])}.", "",
           "| held-out sequence | category | beta chosen on the other 11 | alarm at TTC <= 6 s | first-alarm TTC s | early onsets |",
           "|---|---|---|---|---|---|"]
    for x in c["folds"]:
        fa = x["first_alarm_ttc_s"]
        out.append(f"| {x['held_out']} | {x['category']} | {x['beta']:g} | {'yes' if x['hit'] else 'no'} | "
                   f"{'–' if fa is None else f'{fa:.2f}'} | {x['early_onsets']} |")
    m = c["mvsec_at_most_chosen_beta"]
    out += ["", f"Held out: collision approaches alarmed {h['collision_hits']}, pedestrians {h['pedestrian_hits']}, "
                f"near miss alarmed {h['near_miss_alarmed']}, early onsets {h['early_onsets_total']}, median first-alarm TTC "
                f"{h['median_first_alarm_ttc_s'] if h['median_first_alarm_ttc_s'] is None else round(h['median_first_alarm_ttc_s'], 2)} s. "
                f"MVSEC at the most often chosen beta ({m['beta']:g}): "
                f"{'–' if m['false_per_min'] is None else round(m['false_per_min'], 2)} false onsets / min over {m['minutes']:.1f} min."]
    return out


def onsets_section(results):
    out = []
    for name in ("onsets", "onsets_hybrid_default"):
        f = os.path.join(results, name, "onsets.json")
        if not os.path.exists(f):
            continue
        o = json.load(open(f))
        out += [f"\n### Early alarm onsets vs ego motion (`{name}`; still < {o['still_ms']} m/s, rotating > {o['turn_rads']} rad/s)\n",
                "| run | early onsets: still / min | moving / min | rotating / min | not rotating / min | onsets by phase |",
                "|---|---|---|---|---|---|"]
        for tag, s in sorted(o["summary"].items()):
            e = s["early_onsets_by_state"]
            fmt = lambda k: "–" if e[k]["per_min"] is None else f"{e[k]['onsets']} in {e[k]['minutes']:.1f} min = {e[k]['per_min']:.1f}"
            out.append(f"| {tag} | {fmt('still')} | {fmt('moving')} | {fmt('turning')} | {fmt('straight')} | "
                       + ", ".join(f"{k} {v}" for k, v in sorted(s["phases"].items())) + " |")
    return out


LOIHI_PJ_PER_SYNOP = 23.6  # Davies et al. 2018, IEEE Micro: min energy per synaptic spike op, pre-silicon, 0.75 V


def energy_section(results):
    rows = []
    for f in sorted(glob.glob(os.path.join(results, "events_beta_curve2", "b*", "curve_b*.json"))):
        for r in json.load(open(f)):
            st = r.get("stats") or {}
            secs = r.get("duration_s") or (r.get("minutes", 0) * 60)
            if st.get("synops") and secs:
                rows.append((r.get("sp_beta"), r["dataset"], r["seq"], st["synops"] / secs, st.get("events", 0) / secs))
    if not rows:
        return []
    out = ["\n### Spiking detector activity and a neuromorphic energy floor\n",
           f"Synaptic operations per second x {LOIHI_PJ_PER_SYNOP} pJ (Loihi's minimum energy per synaptic spike operation). "
           "A floor for the synaptic part only: neuron updates, spike routing and I/O are not counted.", "",
           "| beta | dataset | sequence | events / s (M) | synaptic ops / s (M) | synaptic energy floor (uW) |", "|---|---|---|---|---|---|"]
    for beta, ds, seq, sops, evs in rows:
        if beta not in (0.2,):
            continue
        out.append(f"| {beta:g} | {ds} | {seq} | {evs / 1e6:.2f} | {sops / 1e6:.1f} | {sops * LOIHI_PJ_PER_SYNOP * 1e-6:.0f} |")
    return out


def seed_section(results):
    a, b = os.path.join(results, "vlm", "full", "summary.json"), os.path.join(results, "vlm", "seed1", "summary.json")
    if not (os.path.exists(a) and os.path.exists(b)):
        return []
    s0 = {(x["model"], x["task"]): x for x in json.load(open(a)) if x["prompt"] == "drone"}
    s1 = {(x["model"], x["task"]): x for x in json.load(open(b))}
    out = ["\n### VLM stability: seed 0 vs seed 1 (different samples), drone prompt, acc at IoU 0.5 %\n",
           "| model | task | seed 0 (95% CI) | seed 1 (95% CI) |", "|---|---|---|---|"]
    for k in sorted(s1):
        if k in s0 and s1[k].get("acc_iou50") is not None:
            out.append(f"| {k[0]} | {k[1]} | {pct(s0[k]['acc_iou50'], s0[k].get('acc_iou50_ci95'))} | "
                       f"{pct(s1[k]['acc_iou50'], s1[k].get('acc_iou50_ci95'))} |")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", required=True)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    lines = ["# NeuroDrone benchmark results", "",
             "Generated by scripts/report_results.py from the raw result files; CIs are Wilson 95 %."]
    lines += vlm_tables(a.results)
    lines += event_tables(a.results)
    lines += beta_curve(a.results)
    lines += cv_section(a.results)
    lines += onsets_section(a.results)
    lines += energy_section(a.results)
    lines += seed_section(a.results)
    ch = os.path.join(a.results, "events_sweep", "chosen.json")
    if os.path.exists(ch):
        lines += ["", "Detector settings chosen on the training sequences (CCRs-1-low/medium-100%) by the fixed rule:",
                  "", "```", json.dumps(json.load(open(ch)), indent=1), "```"]
    text = "\n".join(lines) + "\n"
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
