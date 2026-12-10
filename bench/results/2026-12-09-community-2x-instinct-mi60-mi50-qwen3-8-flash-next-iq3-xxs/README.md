# Community benchmark on AMD Instinct MI60 / MI50 (two cards, layer split 18)

Measured on 2026-12-09 with `tools/strata_bench.py` (suite 1, 3 runs per test, medians with ranges). Speeds are the engine's own timings; first-token times are measured by the client over HTTP. Speed only: no correctness check was run.

## Hardware and software

- GPU and VRAM: AMD Instinct MI60 / MI50 (gfx906, 32 GB each; two cards, `--gpu 0,1 --layer-split 18`). The tool could not read the GPU (the host has no rocm-smi), so the header said CPU only; corrected by hand
- CPU: Intel(R) Xeon(R) CPU E5-2697 v2 @ 2.70GHz (24 cores, 24 threads); installed RAM: 125.8 GiB; storage: sda QEMU HARDDISK; sr0 QEMU DVD-ROM  sata
- OS: Linux 7.0.0-38-generic; GPU driver: not read; CUDA (driver supports up to): not read
- Strata: project 0.1.75.2, commit not a git checkout; engine 0.1.62
- Background workloads: not recorded (GPU power limit/draw read above). Added by hand: a network download (about 5 MB/s over 24 connections, little CPU, no GPU) ran during the suite

## Model and configuration

- Model and quantization: qwen3.8-flash-next-IQ3_XXS
- Context: 262144 tokens; parallel slots: 1
- Settings: the install's own configuration, unchanged; thinking off for the suite; temperature 0

```text
strata --pack orca-iq3_xxs --native Qwen3.8-Flash-Next-Uncensored-IQ3_XXS-00001-of-00002.gguf --ple-gguf Qwen3.8-Flash-Next-Uncensored-IQ3_XXS-00001-of-00002.gguf --expert-profile expert-profile.bin --expert-cache auto --prefill auto --spec 4 --spec-min-p 0.5 --gpu 0,1 --layer-split 18 --mtp rt --max-context 262144 --kv int8 --kv-grow --vram-reserve-mib 768 --resident-experts --conversation-cache-mib 8192 --conversation-cache-slots 4 --conversation-cache-min-tokens 8192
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
| short chat | 88 (85-93) | 0 | 100 (100-100) | 9 | not measured | 51.2 (38.7-69.5) | 0.96 (0.95-0.97) |
| 4K prompt, fresh | 4021 (4021-4021) | 0 (0-0) | 24 cap | 3 | 490.8 (490.5-491.6) | not measured | 8.24 (8.23-8.25) |
| 16K prompt, fresh | 16058 (16058-16058) | 0 (0-0) | 24 cap | 3 | 616.4 (614.8-623.6) | not measured | 26.11 (25.82-26.18) |
| agent session, follow-up turns | 15688 (15688-15733) at the last turn | see below | up to 64 | 3 | see below | 54.8 (44.2-61.5) | 6.80 (3.87-10.83) |

Ranges are the lowest and highest of the runs; `Runs` counts requests that returned a token.

### Agent session (conversation cache)

Cache hit over the follow-up turns: 71.5 % (71.5-71.6); earlier-turn tokens read again per session: 5 (5-5) (earlier turns that the cache did not hold; the 14832 (14832-14832) new tokens of the files are read once); first turn (nothing cached) first token: 3.11 s (2.55-3.16). Corpus: `repo_docs` (af07add01e94) [README.md, docs/HOW_IT_WORKS.md, docs/DETAILS.md, docs/INSTALL.md, docs/MODELS.md].

| Turn (run 1) | Prompt tokens | Reused | Read | Prompt tok/s | First token (s) | Decode tok/s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 647 | 0 | 647 | 258.3 | 2.554 | 34.8 |
| 1 | 5781 | 650 | 5131 | 476.9 | 10.828 | 44.2 |
| 2 | 7317 | 5844 | 1473 | 385.5 | 3.882 | 47.0 |
| 3 | 10614 | 7380 | 3234 | 441.5 | 7.395 | 54.8 |
| 4 | 12748 | 10677 | 2071 | 415.7 | 5.041 | 58.8 |
| 5 | 15688 | 12760 | 2928 | 435.7 | 6.783 | 61.2 |

Per-request data: `results.json`. Engine log lines from the start: `engine-log-excerpt.txt` (when this run started the server).

## Correctness and limitations

Not measured: this is a speed suite. The conversation uses the model's own replies, so token counts differ a little between runs. Machine details come from the server, `nvidia-smi`/`rocm-smi` and the OS; background load is not recorded. Total time of the suite: 268 s.
