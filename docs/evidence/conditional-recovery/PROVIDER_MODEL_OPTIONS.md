# Read-only provider/model inventory for Human selection

Observed 2026-12-10 15:56 UTC. This is an inventory only. It does not select a
provider, change the scientist configuration, load a model, or authorize an
inference run.

## Local Ollama

The Windows-host Ollama `/api/tags` response exposed these exact installed
model digests. The API-reported digest is the immutable selection identity;
the shorter IDs shown by `ollama list` are prefixes only.

| Provider | Model tag | Full digest | Reported model details |
|---|---|---|---|
| Ollama | `qwen4:latest` | `2590105c1e3ff8b0af8a47323af2ad954b1d4d547ff93b56ec765f9967d397cd` | 56.4B, Q4_K_M, runner context metadata 1,048,576 |
| Ollama | `qwen3.6:35b-a3b` | `a7eb95c53bcf96b4bdd008d0fab4a5dac88047d9c1a7a9ab88ed453423fbd87c` | 35.5B, Q4_K_M, context metadata 262,144 |
| Ollama | `seneca-qwen35-4b-8k:latest` | `a2a264674625eab1f966e31092a7518447823031932e583278320b5537078dfe` | 4.2B, Q4_K_M; the inspected Modelfile sets `num_ctx 8192` (the tag metadata reports 262,144 for the parent model) |
| Ollama | `qwen3.5:4b` | `d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04` | 4.2B, Q4_K_M, context metadata 262,144 |
| Ollama | `qwen3:4b-instruct-2507-q4_K_M` | `0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0` | 4.0B, Q4_K_M, context metadata 262,144 |
| Ollama | `granite4.2:8b` | `f586c02fdecdf151b656207c339aa003997345774a41768bac1fd6d2fb85913b` | 8.8B, Q4_K_M, context metadata 131,072 |

The values above are model metadata, not a guarantee of effective per-request
context or available runtime capacity. This inventory did not load or unload a model; Ollama loaded-runner status was not collected.

## Private OpenAI-compatible endpoint

A read-only `GET /v1/models` response from the LAN endpoint shown in the
scientist Settings page (`http://192.168.2.140:8080/v1`) reported:

- model ID: `qwen4-35b-a3b-ud-q4_k_xl`
- status: loaded at time of observation
- advertised context: 65,536 tokens
- immutable digest: **not provided by this endpoint**

This can be considered for Human selection only if the endpoint owner supplies
a stable deployment/model digest and the exact direct-output/reasoning settings
are captured in the sealed run manifest. The response is not evidence that this
LAN model is the scientist's active configuration. No API key or secret was
read or recorded.
