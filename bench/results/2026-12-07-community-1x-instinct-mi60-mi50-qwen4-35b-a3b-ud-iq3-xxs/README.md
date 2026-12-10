# Community benchmark on AMD Instinct MI60 / MI50 (one card used: GPU 0)

Measured on 2026-12-07 with `tools/strata_bench.py` (suite 1, 3 runs per test, medians with ranges). Speeds are the engine's own timings; first-token times are measured by the client over HTTP. Speed only: no correctness check was run.

## Hardware and software

- GPU and VRAM: AMD Instinct MI60 / MI50 (gfx906, 32 GB each; two are installed, this run used GPU 0 only). The tool could not read the GPU (the host has no rocm-smi), so the header said CPU only; corrected by hand. The engine's log: 13.6 GiB free on the card after loading
- CPU: Intel(R) Xeon(R) CPU E5-2697 v2 @ 2.70GHz (24 cores, 24 threads); installed RAM: 125.8 GiB; storage: sda QEMU HARDDISK; sr0 QEMU DVD-ROM  sata
- OS: Linux 7.0.0-38-generic; GPU driver: not read; CUDA (driver supports up to): not read
- Strata: project 0.1.75.2, commit not a git checkout; engine 0.1.75.2
- Background workloads: not recorded (GPU power limit/draw read above)

## Model and configuration

- Model and quantization: qwen4-35b-a3b-ud-iq3_xxs
- Context: 131072 tokens; parallel slots: 1
- Settings: the install's own configuration, unchanged; thinking off for the suite; temperature 0

```text
strata --pack qwen4-ud-iq3_xxs --native trunk40-UD-IQ3_XXS.gguf --native-dense-gguf trunk40-UD-IQ3_XXS.gguf --ple-gguf Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf --expert-profile expert-profile-40x256.bin --expert-cache auto --prefill 4096 --vram-reserve-mib 512 --kv int8 --spec 2 --max-context 131072 --gpu 0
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
| short chat | 57 (54-62) | 0 | 100 (100-100) | 9 | not measured | 95.2 (88.9-113.2) | 0.43 (0.40-0.45) |
| 4K prompt, fresh | 4020 (4020-4020) | 0 (0-0) | 24 cap | 3 | 698.4 (691.2-709.2) | not measured | 5.78 (5.70-5.84) |
| 16K prompt, fresh | 16058 (16058-16058) | 0 (0-0) | 24 cap | 3 | 683.8 (676.3-704.7) | not measured | 23.53 (22.83-23.81) |
| agent session, follow-up turns | 15600 (15588-15604) at the last turn | see below | up to 64 | 3 | see below | 93.4 (89.9-106.6) | 5.65 (3.72-9.83) |

Ranges are the lowest and highest of the runs; `Runs` counts requests that returned a token.

### Agent session (conversation cache)

Cache hit over the follow-up turns: 71.3 % (71.3-71.3); earlier-turn tokens read again per session: 5 (5-5) (earlier turns that the cache did not hold; the 14819 (14819-14819) new tokens of the files are read once); first turn (nothing cached) first token: 2.85 s (2.59-2.95). Corpus: `repo_docs` (af07add01e94) [README.md, docs/HOW_IT_WORKS.md, docs/DETAILS.md, docs/INSTALL.md, docs/MODELS.md].

| Turn (run 1) | Prompt tokens | Reused | Read | Prompt tok/s | First token (s) | Decode tok/s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 546 | 0 | 546 | 213.0 | 2.589 | 84.3 |
| 1 | 5686 | 557 | 5129 | 526.4 | 9.784 | 91.8 |
| 2 | 7212 | 5742 | 1470 | 399.3 | 3.72 | 90.7 |
| 3 | 10500 | 7269 | 3231 | 541.7 | 6.005 | 96.9 |
| 4 | 12621 | 10553 | 2068 | 460.2 | 4.529 | 93.6 |
| 5 | 15588 | 12662 | 2926 | 521.5 | 5.649 | 99.7 |

Per-request data: `results.json`. Engine log lines from the start: `engine-log-excerpt.txt` (when this run started the server).

## Correctness and limitations

Not measured: this is a speed suite. The conversation uses the model's own replies, so token counts differ a little between runs. Machine details come from the server, `nvidia-smi`/`rocm-smi` and the OS; background load is not recorded. Total time of the suite: 218 s.
