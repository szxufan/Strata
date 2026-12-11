# Strata on ROCm (gfx906): switching models and the helper scripts

This machine runs Strata's engine for AMD Instinct MI60 / MI50 (gfx906) in Docker, one container per model. The containers share
port 8080 and the two cards, so one runs at a time. These are the scripts that were used to set that up and to test it; the
working copies are `~/.local/bin/strata-model` and `~/.local/lib/strata-model/`.

Every model answers to the model name `qwen3.8-flash-next`, so a client's setting survives a switch.

## Paths: `~/.config/strata-model/paths`

No path is written in the scripts. Each one reads `~/.config/strata-model/paths` (`KEY=VALUE` lines; the template is
[`paths.example`](paths.example)) and takes a key the file does not set from the default, which is under the home directory:

| key | default | what it is |
| --- | --- | --- |
| `REPO` | `$HOME/Strata-rocm` | the repository checkout; the container mounts it under the same path |
| `LIB` | `$HOME/.local/lib/strata-model` | the working copies of the scripts in `lib/` |
| `ABLITERATED_DIR` | `$HOME/Qwen4-35B-A3B-abliterated-GGUF` | the abliterated Mix-33G model folder |
| `QWEN4_IQ3_DIR` | `$HOME/Qwen4-35B-A3B-GGUF-IQ3_XXS` | Unsloth's UD-IQ3_XXS (its draft layer is copied for the abliterated model) |
| `QWEN4_STRATA_DIR` | `$HOME/Qwen4-35B-A3B-Strata` | the official download: tokenizer, draft layer |

Another file: `STRATA_MODEL_PATHS=/path/to/file`. A script that runs inside the ROCm container (`make_qwen4_config.py`) gets
`REPO` from the script that starts the container, because the container's home directory is not the user's.

## `bin/strata-model`: which model is serving, and how to change it

| command | model | context | cards |
| --- | --- | --- | --- |
| `strata-model` | what is serving now | | |
| `strata-model flashnext` | Qwen3.8-Flash-Next IQ3_XXS | 262144 | 2, layer split 18 |
| `strata-model qwen4` | Qwen4-35B-A3B UD-IQ3_XXS | 131072 | 1 |
| `strata-model qwen4-2gpu` | Qwen4-35B-A3B UD-IQ3_XXS | 131072 | 2, layer split 20 |
| `strata-model abliterated` | Qwen4-35B-A3B abliterated Mix-33G | 131072 | 1 |
| `strata-model abliterated-1m` | the same | 1048576 | 1 (not enough VRAM: 16 % of the experts stay on the CPU) |
| `strata-model abliterated-1m-2gpu` | the same | 1048576 | 2, layer split 20 |
| `strata-model abliterated-512k-b4` | the same, 4 batch slots | 524288 | 2, layer split 20 |
| `strata-model restart`, `stop`, `logs [N]` | | | |

A switch stops the running container, starts the other and waits until the model is loaded; if the new one stops while loading,
the one that served before is started again. The run configs are `strata-*.json` in the repository's root (not in git: they hold
the API key).

## `lib/`

| script | what it does |
| --- | --- |
| `make_qwen4_config.py` | writes a Qwen4 GGUF run config with the installer's own functions (run it in the ROCm container) |
| `create-container.sh` | creates a service container with the same options as the Flash-Next one |
| `temp-model.sh` | tries one config for a moment in a container that is removed when it stops |
| `prepare-abliterated.sh`, `finish-abliterated.sh`, `abliterated-download.sh`, `slow_fetch.py` | download the abliterated GGUF (resumable, in pieces, optionally over a SOCKS5 proxy), check its SHA-256, and prepare it |
| `gguf_header.py`, `make_needle_prompt.py` | read a GGUF header from a partial file; build a long prompt with three facts to look for |
| `ask.py`, `ask_file.py`, `ask_image.py`, `concurrency_test.py` | one chat request, one with a prompt from a file, one picture question, N requests at once |

## Measured here

- Flash-Next: `bench/results/2026-12-09-community-2x-instinct-mi60-mi50-qwen3-8-flash-next-iq3-xxs`.
- Qwen4: the other `bench/results/2026-12-0*-community-*` folders.
- abliterated Mix-33G with 1,048,576 tokens of context on two cards: a 980,792-token prompt read in 1257 s (767 tok/s), then
  56 tok/s; three facts placed at 10 %, 50 % and 90 % of it were all found. With 307,621 tokens: 242 s (1269 tok/s), 71 tok/s.
- Batch slots, 400-token answers, thinking off: two cards and 512K with 4 slots give one request 75 tok/s and four at once
  185 tok/s in total (48 tok/s each); 256K with 8 slots give eight at once 230 tok/s (30 tok/s each); one card and 128K with 4
  slots give four at once 126 tok/s. While a long prompt is being read, the other slots do not start: three short requests sent
  during the reading of a 312,403-token prompt began after 213 s.
