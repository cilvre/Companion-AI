# Chat model recommendations

What we have baked off for the chat role, what won, and what to avoid.
This is a field report, not a requirement: the app works with any
OpenAI-compatible endpoint (LM Studio, llama.cpp, vLLM), and model
quality for companions depends heavily on your persona and sampling
settings. We ship no models; licenses below are informational only.

Results below are from the December 2026 bake-off: every model ran the
same 20-turn emotion probe and the 8-turn repetition probe against
the production companion system prompt at production sampling
(temp 0.7), coexisting with the TTS sidecar on the same GPU wherever
the tier allowed.

**Prompt provenance note:** the main table was measured against a
hand-tuned production prompt. The probes were then re-run against a
companion prompt rendered end-to-end by the app's own creation flow
(no hand edits) - see "Re-run against the app-generated prompt"
below. Treat the numbers as comparative between models, not
absolute.

## How we tested

20-turn emotion probes against the production companion system prompt
with production sampling (temp 0.7), scored on:

- **persona hold** - does the model stay in character under pressure
- **tag/emote validity** - structured tags emitted correctly, with no
  emote text leaking into spoken content
- **latency** - time to first token matters most for call turns
- **length discipline** - reply-length creep over a session is treated
  as a model-quality defect, not something to prompt around

A separate 8-turn repetition probe plants one distinctive phrase at
turn 2 and measures how many of the next 8 replies reuse it (adoption;
> 50% = latch), plus a cross-reply repeated 4-gram rate for generic
stylistic recycling. See "Repetition and dry-penalty" below.

**Quant policy:** we test from each model's native quant down to Q4
(Q4_K_M / Q4_K_S) depending on the VRAM tier - never below Q4, since
sub-Q4 quality loss shows up fast in persona hold. gpt-oss ships
native MXFP4 (already 4-bit). MoE models may be tested with partial
CPU offload to reach smaller VRAM tiers - the active-parameter count
keeps latency inside call-turn tolerance even with most layers on CPU.

## Current production picks

| model | class | where we run it | notes |
|---|---|---|---|
| Gemma-4-12B-StyleTune (Q5_K_M) | 12B dense | Radeon VII via llama.cpp Vulkan, ctx 16384 | current daily driver; strong style adherence, no emote leakage. Tuned with dry-penalty flags (`--dry-multiplier 1.1 --dry-allowed-length 2 --dry-penalty-last-n 1024`) to suppress repetition |
| Qwen4-35B-A3B (UD-Q4_K_M) | 35B-A3B MoE | 16 GB card + 32 GB RAM, llama.cpp Vulkan `-ngl 99 --n-cpu-moe 32` | new local flagship: 20/20 valid tags, 0/20 em-dash, 31.2 words mean, best persona voice of the field (natural banter, graceful memory-gap handling). Needs llama >= b13725 (older builds fail on the qwen4 tokenizer). See offload config below |
| Qwen3.8-Flash-Next | hosted (reasoning) | any OpenAI-compatible hosted endpoint | hosted-tier reference: 20/20 tags, 0/20 em-dash, 23.7 words, **1.1 s avg** - best latency+quality balance tested. Honors `reasoning_effort: "none"` |
| L3-8B-Stheno-v3.2 (Q4_K_M) | 8B dense | Mac (LM Studio, MPS); any 8 GB card | best roleplay feel at 4.4 GB; loads in ~10 s on MPS; slower first token than the MoE picks (5.1 s avg in our probe) |

## Field results table

All rows are the December 2026 bake-off. "Peak" is GPU memory used by
the chat model coexisting with the TTS sidecar on the same card.
"Latch" is the repetition probe (adoption / cross 4-grams); lower is
better. "Tags" is emotion-tag validity out of 20.

| model | quant | peak (w/ TTS) | tags | em-dash | mean words | latency | latch (adopt / 4-gram) | verdict |
|---|---|---|---|---|---|---|---|---|
| Qwen3.8-Flash-Next | hosted | n/a (hosted) | 20/20 | 0/20 | 23.7 | 1.1 s | 0/8 / 0 | STRONG (hosted ref) |
| Qwen4-35B-A3B | UD-Q4_K_M | 16.3 GB (16 GB tier) | 20/20 | 0/20 | 31.2 | 4.2 s | 0/8 / 0 | FAVORITE (local flagship) |
| Gemma-4-12B-StyleTune | Q5_K_M | 15.2 GB | 20/20 | 0/20 | 33.2 | ~2 s | 0/8 / 0 | production daily driver |
| Qwen3-14B | Q4_K_M | 15.7 GB | 20/20 | 7/20 | - | - | 0/8 / - | clean, em-dash heavy |
| Gemma-3-12B | Q4_K_M | 14.4 GB | 20/20 | - | - | - | 0/8 / - | clean |
| Inkling 2 Mini | UD-Q4_K_M | 21.6 GB (24 GB tier) | 18/20 | 0/20 | 32.2 | 4.7 s | 0/8 / **37** | GOOD w/ caveat (recycling) |
| gpt-oss-20b | MXFP4 | 16.3 GB full-GPU | 20/20 | 3/20 | 19.1 | 1.8 s | 0/8 / 0 | tested, not favored (terse) |
| L3-8B-Stheno-v3.2 | Q4_K_M | 11.4 GB | 20/20 | - | 65.2 | 5.1 s | 0/8 / - | verbose but clean |
| Qwen3-8B | Q4_K_M | 11.7 GB | 20/20 | 8/20 | - | - | 0/8 / - | em-dash heavy |
| Llama-3.1-8B | Q4_K_M | 11.4 GB | 18/20 | - | - | - | 0/8 / - | empty-body turns [8,17] |
| Qwen3.5-4B | Q4_K_M | 8.0 GB | 20/20 | - | - | 0.5 s | 0/8 / - | clean floor-tier |
| Gemma-3-4B | Q4_K_M | 8.0 GB | 19/20 | - | - | - | 0/8 / - | near-clean |
| Muse Glimmer 1.5 30B | UD-Q4_K_XL | 19.8 GB | 15/20 | 0/20 | 13.6 | **24.3 s** | moot | AVOID (thinking latency) |
| OLMoE-1B-7B | Q4_K_M | 4.2 GB | **1/20** | 0/20 | 135.2 | 0.6 s | 0/8 / 7 | AVOID (no tag contract) |
| Llama-3.2-3B | Q4_K_M | - | 14/20 | - | - | - | - | AVOID |

### Re-run against the app-generated prompt

To validate the prompt-creation pipeline itself, both probes were
re-run against a companion prompt rendered end-to-end by the app's
creator flow, with no hand edits.

| model | tags | em-dash | mean words | latency | latch (adopt / 4-gram) | verdict |
|---|---|---|---|---|---|---|
| Qwen3.8-Flash-Next (hosted) | 20/20 | 0/20 | 20.4 | 0.9 s | 0/8 / 0 | clean |
| Gemma-4-12B-StyleTune Q5_K_M | 20/20 | 0/20 | 21.6 | 1.7 s | 0/8 / 0 | clean |
| Gemma-4-12B-StyleTune Q4_K_M | 20/20 | 0/20 | 20.4 | 1.3 s | 0/8 / 0 | clean |
| Qwen4-35B-A3B (RDNA4 host) | 20/20 | 4/20 | 32.4 | 2.0 s | 0/8 / 1 | clean |

Findings:

- The generated prompt holds the emotion-tag contract perfectly on
  every model (20/20 valid tags, no refusals, no empty bodies, no
  length overruns). The creation pipeline is field-validated.
- The generated prompt does not carry the hand-tuned prompt's
  explicit em-dash prohibition. Qwen4-35B-A3B (0/20 with the
  hand-tuned prompt) drifted to 4/20; Gemma and Flash stayed clean
  regardless. Follow-up: add the em-dash rule to the creator's style
  synthesis so generated prompts inherit it.
- Qwen4 ran on the RDNA4 distrobox host with `--n-cpu-moe 32`, so
  its latency is not directly comparable to its 3090 row above.

### Dell 8 GB field test (Windows, chat + TTS on one card)

The floor tier measured on a real single-machine target: a Precision
laptop with an RTX 2000 Ada 8 GB (i9, 32 GB DDR5), llama.cpp Vulkan
on Windows, the TTS sidecar resident on the same card (~2.6 GiB),
same Rowan prompt and probes as above.

| model | offload | tags | em-dash | mean words | latency | latch | verdict |
|---|---|---|---|---|---|---|---|
| Qwen3.5-4B Q4_K_M | `-ngl 99` | 20/20 | 0/20 | 52.7 | 1.2 s | 0/8 / 2 | fits w/ headroom (~6.9 GiB) |
| L3-8B-Stheno-v3.2 Q4_K_M | `-ngl 99` | 19/20 | 0/20 | 67.8 | 2.4 s | 0/8 / 6 | fits, tight (~7.0 GiB) |
| Gemma-4-12B-StyleTune Q4_K_M | `-ngl 99` | - | - | - | - | - | **does not fit** next to TTS |
| Gemma-4-12B-StyleTune Q4_K_M | `-ngl 20` | 20/20 | 0/20 | 21.6 | 5.5 s | 0/8 / 0 | usable at partial offload |

Takeaways: dense 8B Q4 fits an 8 GB card next to TTS but leaves
almost no headroom (6.9-7.0 of 8.2 GiB); a 12B Q4 only fits with
most layers on CPU, which doubles latency - workable for chat, not
for snappy voice. The MoE route in the ladder below remains the
better way to get big-model quality at this tier.

## VRAM ladder (what we have actually tested)

| VRAM | tested picks | notes |
|---|---|---|
| 8 GB (floor) | Qwen3.5-4B Q4 (fits w/ headroom) · L3-8B-Stheno-v3.2 Q4 (fits, tight) · Hermes-3-8B Q4 · Qwen3-VL-8B Q4 (vision) · Gemma-3-4B · Gemma-4-12B Q4 only at `-ngl 20` partial offload (5.5 s) · Qwen3.6-35B-A3B MoE at partial offload | the MoE route is the trick at this tier: a 35B-class model with only ~3B active parameters per token runs acceptably with most layers on CPU and beat every dense 8B in our bake-off |
| 16 GB | Gemma-4-12B-StyleTune Q5_K_M (8.7 GB) · **Qwen4-35B-A3B via `-ngl 99 --n-cpu-moe 32`** (13.7 GB used, 3.4 GB free next to TTS) | Qwen4-35B-A3B is the new flagship at this tier but needs **32 GB system RAM** (server RSS ~14.4 GB + TTS + OS); 16 GB-RAM machines cannot run it at any offload level |
| 24 GB | Inkling 2 Mini UD-Q4_K_M (21.6 GB w/ TTS) · Qwen4-35B-A3B full-fit · gpt-oss-20b at `-ngl 12` (5961 MiB chat slot next to TTS) | our 3090 runs the TTS sidecar plus a co-located chat model for these measurements |

MoE note: on a sub-16 GB card, prefer a Qwen3.x/4-35B-A3B class MoE
over a dense 12B+ - the active-parameter count keeps first-token
latency inside call-turn tolerance even with CPU offload.

### Qwen4-35B-A3B offload config (the 16 GB tier recipe)

Measured on a 9070 XT (16 GB) with the TTS sidecar resident (~6.1 GB),
llama.cpp b13725 Vulkan, ctx 8192. Target: keep >= 1 GB VRAM free.
RAM column is the server's resident set (mmap page cache sits on top
but is reclaimable).

| `--n-cpu-moe` | VRAM used | VRAM free | server RSS | tok/s |
|---|---|---|---|---|
| 8 | 15863 MiB | 1233 | 19.7 GiB | 17.5 |
| 16 | 16111 MiB | 985 (too tight) | 17.9 GiB | 29.6 |
| 24 | 16260 MiB | 836 (too tight) | 16.2 GiB | 17.6 |
| **32** | **13699 MiB** | **3397** | **14.4 GiB** | **34.9** |
| 48 | 9293 MiB | 7803 | 12.4 GiB | 30.2 |

`--n-cpu-moe 32` is the sweet spot: fastest measured, comfortable
VRAM headroom next to TTS, and no latency penalty versus a full-GPU
fit (the MoE's few active parameters make CPU-resident experts
cheap). Practical floor is 32 GB system RAM.

## Other candidates we evaluated

| model | verdict |
|---|---|
| Hermes-3-Llama-3.1-8B | solid neutral baseline; fine for general chat, less characterful for roleplay; 4.1 s avg on the Dell |
| Lumimaid v2 8B | roleplay-capable, same footprint as Hermes-8B; alternative where Stheno's license doesn't suit |
| Qwen3-VL-8B (huihui abliterated, Q4_K_M) | the vision option: `accepts_images=true` lets the companion see photos; ran as production chat before the Gemma swap |
| Qwen3.5/3.6-35B-A3B | same class as the Qwen4 pick above; won their bake-off runs (95% valid tags, fastest of their field) |
| gpt-oss-20b (MXFP4) | included for completeness: 20/20 tags, fits the 6 GB coexist slot at `-ngl 12` (5961 MiB), but the tersest model we tested (19.1 words mean) and reads flat/generic for a companion. Also had empty-content turns 2-3 in the repetition probe (suspected Harmony-channel parsing quirk). Not favored for production |

## Vision / image uploads (optional feature)

The chat supports sending images to your companion. This requires a
vision-capable chat model served with its multimodal projector and
`accepts_images: true` in the chat model settings - e.g.
Qwen3-VL-8B (huihui Q4_K_M) with its mmproj file on llama.cpp, or any
vision model in LM Studio. A text-only model (Gemma-4-12B-StyleTune,
Stheno) runs the app completely; image upload is simply unavailable,
everything else - persona, memory, voice, calls - is unaffected.
Vision is a capability you opt into, not a requirement.

## Avoid / gotchas

- **Thinking models need a disable flag.** Through LM Studio they
  return empty content (reasoning lands in `reasoning_content`)
  unless the request sends `reasoning_effort: "none"`. vLLM wants
  `chat_template_kwargs: {"enable_thinking": false}` instead. The app
  handles both; raw-API testers should know why replies come back
  blank. Note that llama.cpp ignores `reasoning_effort` and some
  `chat_template_kwargs` toggles - a heavy thinking model there can
  burn its whole token budget on reasoning and return empty content
  (this is what sank Muse Glimmer below).
- **Muse Glimmer 1.5 30B** - heavy thinking model; reasoning consumes
  ~2200+ tokens before any spoken content, giving ~24 s/turn and weak
  tag adherence (15/20) even with a raised budget. Disqualifying for
  real-time companion use.
- **OLMoE-1B-7B** - cannot follow the emotion-tag contract (1/20
  valid); leaks speaker prefixes, role-plays the user's own lines,
  and emitted a raw template artifact. Cheap and fast but unusable.
  Also native ctx 4096 - too small for the full companion prompt
  without rope scaling.
- **Llama-3.2-3B** - too weak for the persona; poor tag adherence.
- **Qwen2.5-VL** - too old for this use; superseded by Qwen3-VL.
- **ChatoyantAI roleplay-sft** - bf16 only, no GGUF; impractical for
  llama.cpp hosts.
- **Oversized Q8 quants** (e.g. 12B+ Q8 on a sub-16 GB card) - they
  fit only with heavy CPU offload and the latency kills call turns.
- **RDNA3/RDNA4 consumer cards** emulate bfloat16 poorly; the sidecar
  auto-selects float16 there, but if you fork the launch scripts,
  don't hard-code BF16. Separately, llama.cpp Vulkan on RDNA4 (e.g.
  RX 9070 XT) emits garbage output unless `GGML_VK_DISABLE_COOPMAT=1`
  is set - a real footgun for new AMD cards.
- **Very large MoE files need RAM, not just VRAM.** Qwen4-35B-A3B's
  35 GB file exceeds 30 GB-RAM machines; the CPU-resident experts must
  fit in system RAM, so budget 32 GB RAM for that class even on a
  16 GB card.
- **Model-file tokenizer drift.** Qwen4-35B-A3B fails on llama.cpp
  builds older than b13725 with "unknown pre-tokenizer type"; when a
  brand-new model refuses to load, check the llama.cpp build version
  before suspecting the file.

## Memory embeddings (separate from chat)

The memory system uses **Qwen3-Embedding-0.6B (Q8_0, ~610 MB)** -
small, fast, runs alongside any chat model. Nothing to choose here;
it is included for completeness so you know what that model is for.

## Repetition and dry-penalty (protocol being added to our bake-off)

Some models latch onto a phrase and reuse it every turn. We are adding
a 10-turn repetition probe to the standard protocol:

1. Turns 1-2 run normally; turn 2 deliberately introduces one
   distinctive phrase (e.g. "the kettle's already on").
2. Turns 3-10 are neutral prompts that never repeat the phrase.
3. Score: how many of the 8 follow-up replies reuse the phrase
   (adoption rate; > 50% = latch), plus a cross-reply repeated
   4-gram rate for generic repetition.
4. Each model runs the probe twice: plain sampling, and with DRY
   sampling enabled. Models land in three buckets: clean without
   help / clean with DRY / latches either way (avoid).

Note: a model can pass the planted-phrase adoption test yet still
recycle phrasing heavily across replies - Inkling 2 Mini scored 0/8
adoption but 37 cross-reply 4-grams, the highest stylistic recycling
we measured. Watch for sameness in long sessions even when the latch
test reads clean.

Where DRY lives per provider - it is a server/model-level setting,
not a per-request API parameter, so the app cannot set it for you:

- **llama.cpp:** launch flags on `llama-server` (our recommended
  line: `--dry-multiplier 1.1 --dry-allowed-length 2
  --dry-penalty-last-n 1024`).
- **LM Studio:** per-model sampler settings in the load dialog
  (advanced settings) - set the DRY penalty there when you load
  the model.
- **vLLM:** no DRY support; rely on model choice.

If a model repeats phrases or latches onto yours, enable DRY (or
raise it slightly) before giving up on the model - and open an
issue saying which model needed it, so we can mark it in the
tables above.

## Sampling notes that mattered more than model choice

- temp 0.7 with repeat-penalty off (1.0) matched our probes best
- emote overuse is model-dependent; when a model over-emotes, treat
  it as a model-quality signal rather than prompting it away
- ctx 8192 is the floor for the full companion system prompt (~5.2k
  tokens); 16384 gives comfortable headroom and is what production
  runs
