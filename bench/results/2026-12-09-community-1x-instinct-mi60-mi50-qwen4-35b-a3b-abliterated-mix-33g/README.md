# Community benchmark on AMD Instinct MI60 / MI50 (one card, GPU 0)

Measured on 2026-12-09 with `tools/strata_bench.py` (suite 1, 3 runs per test, medians with ranges). Speeds are the engine's own timings; first-token times are measured by the client over HTTP. Speed only: no correctness check was run.

## Hardware and software

- GPU and VRAM: AMD Instinct MI60 / MI50 (gfx906, 32 GB; one card, `--gpu 0`). The tool could not read the GPU (the host has no rocm-smi), so the header said CPU only; corrected by hand
- CPU: Intel(R) Xeon(R) CPU E5-2697 v2 @ 2.70GHz (24 cores, 24 threads); installed RAM: 125.8 GiB; storage: sda QEMU HARDDISK; sr0 QEMU DVD-ROM  sata
- OS: Linux 7.0.0-38-generic; GPU driver: not read; CUDA (driver supports up to): not read
- Strata: project 0.1.75.2, commit not a git checkout; engine 0.1.75.2
- Background workloads: not recorded (GPU power limit/draw read above). Added by hand: a short network test (3, then 6 connections through a proxy, 10 s each, no GPU) ran during the chat and the 16K phases

## Model and configuration

- Model and quantization: qwen4-35b-a3b-abliterated-mix-33g (added by hand: orcarouter's abliterated Mix-33G build, one 33.1 GB GGUF; experts IQ4_XS/IQ4_XS/Q4_K in layers 0-23 and Q4_K/Q4_K/Q5_K in layers 24-39, IQ4_NL n-gram table)
- Context: 131072 tokens; parallel slots: 1
- Settings: the install's own configuration, unchanged; thinking off for the suite; temperature 0

```text
strata --pack qwen4-abliterated-mix-33g --native trunk40-abliterated-mix-33g.gguf --native-dense-gguf trunk40-abliterated-mix-33g.gguf --ple-gguf Qwen4-35B-A3B-abliterated-Mix-33G.gguf --expert-profile expert-profile-40x256.bin --expert-cache auto --prefill 4096 --vram-reserve-mib 512 --kv int8 --vision --max-context 131072 --gpu 0 --mtp mtp-rt --spec 3 --spec-min-p 0.5
```

## Method

Run by `python tools/strata_bench.py` against the HTTP API of a Strata server (already running); model loading is not timed. One warm-up chat and a 1K prompt are discarded first. Every prompt starts with a unique tag, so the conversation cache cannot help the fresh-prompt tests.

- short chat: the three questions of `tools/ab_engine.py`, up to 100 new tokens, 3 runs
- 4K / 16K prompts: generated word lists sized by a calibration request, 24 new tokens, 3 fresh prompts each
- agent session: system prompt and four tools, then 5 turns that each add about 1500 words of a project file and continue from the model's own earlier answers (the way agent clients resend a conversation), 64 new tokens per turn, 3 sessions; the cache numbers come from the answer's usage (`cached_tokens`) and timings (`prompt_n`)
- concurrency (when run): N requests sent at the same moment, total tokens over the wall time of the burst, latency over all requests

## Results

| Configuration | Actual prompt tokens | Reused tokens | Generated tokens | Runs | Prompt tok/s median and range | Decode tok/s median and range | TTFT seconds median and range |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| short chat | 57 (54-62) | 0 | 100 (100-100) | 9 | not measured | 91.6 (84.6-105.9) | 0.43 (0.41-0.48) |
| 4K prompt, fresh | 4020 (4020-4020) | 0 (0-0) | 24 cap | 3 | 883.5 (880.4-892.0) | not measured | 4.58 (4.54-4.60) |
| 16K prompt, fresh | 16058 (16058-16058) | 0 (0-0) | 24 cap | 3 | 861.3 (845.8-885.4) | not measured | 18.69 (18.18-19.03) |
| agent session, follow-up turns | 15598 (15594-15600) at the last turn | see below | up to 64 | 3 | see below | 89.5 (83.6-98.3) | 3.73 (2.01-6.13) |

Ranges are the lowest and highest of the runs; `Runs` counts requests that returned a token.

### Agent session (conversation cache)

Cache hit over the follow-up turns: 71.3 % (71.3-71.3); earlier-turn tokens read again per session: 5 (5-5) (earlier turns that the cache did not hold; the 14819 (14819-14819) new tokens of the files are read once); first turn (nothing cached) first token: 1.34 s (0.98-1.42). Corpus: `repo_docs` (af07add01e94) [README.md, docs/HOW_IT_WORKS.md, docs/DETAILS.md, docs/INSTALL.md, docs/MODELS.md].

| Turn (run 1) | Prompt tokens | Reused | Read | Prompt tok/s | First token (s) | Decode tok/s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 546 | 0 | 546 | 570.2 | 0.984 | 79.0 |
| 1 | 5698 | 569 | 5129 | 844.3 | 6.119 | 83.6 |
| 2 | 7217 | 5747 | 1470 | 731.8 | 2.048 | 89.5 |
| 3 | 10501 | 7270 | 3231 | 809.9 | 4.028 | 87.8 |
| 4 | 12624 | 10556 | 2068 | 774.6 | 2.708 | 83.6 |
| 5 | 15598 | 12672 | 2926 | 796.6 | 3.713 | 98.3 |

Per-request data: `results.json`. Engine log lines from the start: `engine-log-excerpt.txt` (when this run started the server).

## Correctness and limitations

Not measured: this is a speed suite. The conversation uses the model's own replies, so token counts differ a little between runs. Machine details come from the server, `nvidia-smi`/`rocm-smi` and the OS; background load is not recorded. Total time of the suite: 158 s.
