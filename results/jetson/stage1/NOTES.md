# Stage 1 on the Jetson (4 Dec 2026): what the numbers say

`report.md` is the bench's report as printed on the Jetson (copied from the terminal; the raw files - per-answer
JSONL, tegrastats logs, accuracy runs - are in `~/nd_results/stage1` on the Jetson, and the first, frozen attempt in
`~/nd_results/stage1_froze_cache_on`).

**Result: all five checks pass.** Qwen3-VL-4B-Instruct (q4_K_M, the workstation's exact file, digest 84f7ed8042fa)
runs entirely on the GPU of the Orin Nano Super 8 GB at MAXN SUPER:

| | Jetson | Workstation (Ch. 4, RTX 6000 Ada) |
|---|---|---|
| answer, median (p90) | 4.69 s (5.24 s) | 0.6 s |
| of which prefill / decode | 3.19 s / 1.43 s (1,142 / 29 tokens; 20.4 tokens/s) | - |
| RefDrone test, IoU >= 0.5 | 0.681 (0.65-0.71) | 0.683 |
| gRefCOCO val, IoU >= 0.5 | 0.885 (0.84-0.92) | 0.889 |
| model load (cold) | 5.3 s | - |
| memory | 5.9 GB used max, >= 1.7 GB free, no swap | - |
| 30 min soak | 367 answers, median flat at 4.69 s, max 65 C, 17 W mean | - |

**Findings for Chapter 6**

1. Accuracy carries over: the same model file gives the same accuracy within 0.4 points (well inside the CIs).
2. The answer takes ~8x longer than on the workstation; two thirds of it is prefill (reading prompt + picture).
3. **The picture size does not change the cost** on this set-up: 448 and 896 px both give 1,142 prompt tokens and
   ~3.2 s prefill, 640 and 1024 px 1,185 tokens and ~3.4 s. The runner evidently scales every picture to roughly the
   same number of image tokens (~1,000), so sending smaller pictures saves nothing; only a lower image-token setting in
   the runner (with its effect on accuracy to be measured) could shorten the prefill.
4. **Ollama 0.40's prompt cache froze the board** in the first attempt: llama-server keeps each prompt with its picture
   (~160 MB) in a RAM cache of up to 8 GiB by default; with a new picture every answer the 8 GB board ran out of memory
   after ~15 answers and the watchdog restarted it. Fixed with `LLAMA_ARG_CACHE_RAM=0` (memory then flat over 400+
   answers); found with `jetson/memtest.sh`; ollama/ollama#18264.
5. Memory budget: the VLM takes ~5.1 GB; ~1.7 GB is left for the operating system, the VIO (Isaac ROS) and the
   mission program - the tightest point for stage 6.

**Caveat:** tegrastats on L4T 36.4.7 does not print the GPU clock, so the "throttled" check rested on temperature
(max 65 C, far from ~99 C) - supported by the answer time staying at 4.69 s through all 30 minutes. The GPU clock is now
read from sysfs (devfreq) for later runs.

**Set-up as measured:** JetPack 6.2.x (L4T 36.4.7, after `apt upgrade` from the 6.2.1 SD image), SD-card system, work SSD
at /ssd, MAXN SUPER + jetson_clocks, no desktop (multi-user.target), swap = 16 GB file on the SSD (zram off), Ollama
0.40.21 with LLAMA_ARG_CACHE_RAM=0, num_ctx 2048, 896 px JPEG (quality 90).
