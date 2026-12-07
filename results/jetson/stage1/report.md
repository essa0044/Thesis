# Stage 1: VLM on the Jetson - qwen3-vl:4b-instruct

Generated 2026-12-04 20:45 from `/home/essa04/nd_results/stage1`.

## Set-up

- Board: NVIDIA Jetson Orin Nano Engineering Reference Developer Kit Super; # R36 (release), REVISION: 4.7, GCID: 42132812, BOARD: generic, EABI: aarch64, DATE: Thu Sep 18 22:54:44 UTC 2025; JetPack 6.2.x (L4T 36.4.7) (from the L4T release)
- Power mode: NV Power Mode: MAXN_SUPER; memory 7619 MB, swap 16383 MB; boots to multi-user.target (graphical = desktop running, ~1 GB less for the VLM)
- Ollama 0.40.21; model digest 84f7ed8042fa, Q4_K_M, 4.0B; num_ctx 2048, images 896 px

## Pass checks

| Check | Measured | Limit | Result |
|---|---|---|---|
| median answer time (s) | 4.687820571999993 | <= 10.0 | pass |
| accuracy refdrone:test vs workstation 0.683 | 0.681 | >= 0.663 | pass |
| accuracy grefcoco:val vs workstation 0.889 | 0.885 | >= 0.869 | pass |
| smallest free memory (MB) | 1708 | >= 1024.0 | pass |
| throttling during the soak | False | no | pass |

## Cold start

Model load 5.3 s; first answer 5.3 s (prefill 3.816383, decode 1.4231790000000002); share on the GPU 1.0; available memory 6882 -> 1720 MB.

## Latency

- 50 answers (0 errors) in 4.1 min
- answer time median 4.687820571999993 s, p90 5.2442700421000215 s, max 5.437366407000013 s
- prefill (prompt + image) median 3.1882200000000003 s for 1142.0 tokens; decode median 1.4261975000000002 s for 29.0 tokens (20.36384128480585 tokens/s)
- calls that reloaded the model: 0; answers parsed: 1.0
- memory used max 5863 of 7620 MB (swap max 0 MB); temperature max 63.875 C; power mean 16.856036885245903 W, max 18.848 W
- busy GPU clock first / last 5 min: None / None MHz (max None); throttled: False

## Soak

- 367 answers (0 errors) in 30.0 min
- answer time median 4.689360165000039 s, p90 5.238490396799852 s, max 5.645581054999639 s
- prefill (prompt + image) median 3.200648 s for 1142.0 tokens; decode median 1.426636 s for 29.0 tokens (20.340000645268983 tokens/s)
- calls that reloaded the model: 0; answers parsed: 1.0
- memory used max 5912 of 7620 MB (swap max 0 MB); temperature max 65.125 C; power mean 17.00609531772575 W, max 18.926 W
- busy GPU clock first / last 5 min: None / None MHz (max None); throttled: False
- median answer time per 5 min: 0-5 min: 4.69 s, 5-10 min: 4.69 s, 10-15 min: 4.69 s, 15-20 min: 4.69 s, 20-25 min: 4.68 s, 25-30 min: 4.69 s, 30-35 min: 4.84 s

## Picture size vs answer time

| Longest side (px) | Answers | Median (s) | p90 (s) | Prefill (s) | Prefill tokens | Decode (s) |
|---|---|---|---|---|---|---|
| 448 | 20 | 4.671892364499854 | 4.8383780143000426 | 3.1861175000000004 | 1142.0 | 1.4223925 |
| 640 | 20 | 4.84430963900013 | 5.355602327299858 | 3.3750525000000002 | 1185.0 | 1.4260130000000002 |
| 896 | 20 | 4.690363584999886 | 5.261968550499887 | 3.2114395 | 1142.0 | 1.423575 |
| 1024 | 20 | 4.88913840899977 | 5.408539401299867 | 3.3711200000000003 | 1185.0 | 1.47405 |

## Accuracy (drone prompt, IoU >= 0.5)

| Task | Px | n | Accuracy (95 % CI) | Not found when absent | Workstation | Median answer | Prefill / decode |
|---|---|---|---|---|---|---|---|
| refdrone:test | 896 | 1102 | 0.681 (0.65-0.71) | 0.5197368421052632 | 0.683 | 4.67 s | 3.2191425000000002 / 1.421274 s |
| grefcoco:val | 896 | 252 | 0.885 (0.84-0.92) | 0.7016129032258065 | 0.889 | 4.67 s | 3.3088945 / 1.3694405 s |
