# ARDK Provider & Models Reference

> **Last verified:** 2026-08-01
> **Scope:** opt-in AI image generation and model discovery for ARDK. This is
> an integration guide, not a permanent catalog of third-party model names,
> prices, or quotas.

## Read this first

ARDK is a deterministic retro-development toolchain first. AI generation is
optional and may produce **candidate source art only**. Conversion, palette
planning, tile optimization, exports, builds, emulator captures, and tests
must remain deterministic and must not contact an AI provider.

The maintained path is deliberately fixture-first:

- `python -m tools.pipeline.cli generate plan` is always zero-network and
  zero-write. It emits sanitized request metadata and a SHA-256 identity of the
  prompt, never the prompt itself.
- `generate execute` validates an explicit paid-generation policy, but it does
  **not** submit a request, download an image, or create output. A host must
  choose and wire a provider adapter and transport after that gate.
- A request must name one allowed provider, use HTTPS, set positive per-call
  and session cost caps, set an explicit output root, require ZDR, deny data
  collection, and disable fallback routing.
- Receipts retain only auditable metadata: provider/endpoint/model/route,
  request or job identity, observed cost, optional seed, SHA-256 identities,
  and the terms URL/check time. They do not retain raw prompts, credentials,
  signed URLs, base64 images, image bytes, or raw provider responses.

Use `<PROVIDER_API_KEY>` in examples. Never place a credential, authorization
header, raw prompt, signed asset URL, base64 payload, or provider response in
the repository, a fixture, a log, or a receipt. Any credential that appeared in
an earlier revision of this file should be considered exposed and rotated.

## ARDK integration map

| Surface | Status | What it does | Source of truth |
| --- | --- | --- | --- |
| `tools/pipeline/generation_contract.py` | Maintained | Enforces the opt-in paid-generation policy; creates sanitized requests and receipts. | Code and its tests |
| `tools/pipeline/ai_providers/pixellab.py` | Maintained seam | Builds a guarded PixelLab v2 8-direction character request and parses completed-job fixtures. | [PixelLab v2 docs](https://api.pixellab.ai/v2/docs) |
| `tools/pipeline/ai_providers/openrouter_images.py` | Maintained seam | Builds a guarded OpenRouter Images request and parses URL-only completion fixtures. | [OpenRouter Image Generation](https://openrouter.ai/docs/guides/overview/multimodal/image-generation) |
| `tools/pipeline/ai_providers/registry.py` | Legacy | Registers the older `pixie_haus`, `pollinations`, and `sd_local` fallback chain. It does **not** register the two maintained seams above. | Code, not this guide |
| `tools/asset_generators/model_config.py` | Historical | January-era aliases, prices, and model preferences for older generator scripts. It is not a current inventory or pricing source. | Provider discovery endpoints |

The exports in `tools/pipeline/ai_providers/__init__.py` make the PixelLab and
OpenRouter adapters importable; they do not make them active registry defaults.
Do not silently add them to the legacy fallback chain: the current paid route
requires an explicit provider allowlist and **no fallback**.

## Provider routes supported by the maintained seam

### PixelLab v2 — original pixel-art characters

Use PixelLab when an original character needs a coherent 8-direction candidate
set before ARDK's deterministic sprite/palette pipeline. The adapter currently
builds:

| Purpose | Method and endpoint | ARDK behaviour |
| --- | --- | --- |
| Start a directional character | `POST https://api.pixellab.ai/v2/create-character-8dir` | Sends a bounded `description` only after the positive policy gate. |
| Poll a background job | `GET https://api.pixellab.ai/v2/job-status/{job_id}` | Accepts only a simple job ID and parses completed fixtures with HTTPS result URLs. |

PixelLab documents asynchronous job states such as `pending`, `processing`,
`completed`, and `failed`; a completed job can expose progress and a result URL.
Treat that result as transient external data. Before an asset becomes an ARDK
input, intentionally download it outside the planning step, inspect/license it,
then run the normal deterministic ingest, palette, and platform-export stages.

The current adapter deliberately does not claim coverage for every PixelLab v2
endpoint, model, control, image size, animation mode, or price. Consult the
[official v2 documentation](https://api.pixellab.ai/v2/docs) at the time of the
run and record the selected service/model details in the receipt—not in a
hard-coded table here.

### OpenRouter Images — explicitly routed image candidates

The adapter targets `POST https://openrouter.ai/api/v1/images`. It requires a
full OpenRouter image-model ID and defaults to an explicit `openai` route. Its
request body fixes the safety-relevant provider settings below:

```json
{
  "provider": {
    "only": ["openai"],
    "allow_fallbacks": false,
    "require_parameters": true,
    "data_collection": "deny",
    "zdr": true
  }
}
```

Those controls are intentional. They prevent a silent route change, require the
chosen endpoint to support the requested parameters, reject providers that may
collect the data, and restrict routing to zero-data-retention endpoints. Change
the route only through review and an explicit policy-aware call; do not turn on
fallbacks for convenience.

OpenRouter's image catalog changes independently of ARDK. Discover the current
set—and each model's capabilities and supported parameters—immediately before
a run:

```text
GET https://openrouter.ai/api/v1/images/models
```

The fixture's `openai/gpt-image-1-mini` is a contract-test identifier, **not** a
standing recommendation. Select a current model only after checking the
discovery result, its endpoint capabilities, the provider route, terms, and
observed price. See [OpenRouter's image-model discovery
reference](https://openrouter.ai/docs/guides/overview/multimodal/image-generation)
and [provider-routing reference](https://openrouter.ai/docs/guides/routing/provider-selection).

### Pollinations — legacy adapter, dynamic catalog

ARDK still contains an older, network-capable Pollinations provider and legacy
model configuration. It is useful only for existing workflows that have been
separately reviewed; it is not covered by the guarded PixelLab/OpenRouter seam
and must not be presented as a reliable free or no-limit fallback.

Do not copy the former static model list, capability matrix, price estimates, or
rate-limit claims from this document into new work. Pollinations exposes its
current image model metadata, aliases, pricing, and modalities at:

```text
GET https://gen.pollinations.ai/image/models
```

The general OpenAI-compatible model list is available at:

```text
GET https://gen.pollinations.ai/v1/models
```

The documented image URL route is `https://gen.pollinations.ai/image/{prompt}`
with model selection as a query parameter. Authenticate and operate it only as
the current service documentation requires; access, permitted models, and
prices can vary by key and provider policy. Check the [Pollinations API
documentation](https://enter.pollinations.ai/api/docs/index) for every run.

### Pixie.haus and local Stable Diffusion — legacy adapters

`PixieHausProvider` and `StableDiffusionLocalProvider` remain in the legacy
registry for older workflows. ARDK currently does not maintain a current
provider contract, tested price/rate-limit guidance, or safe remote execution
surface for them. A local Stable Diffusion endpoint is still a network service
from ARDK's point of view; do not assume it is available or silently use it as a
fallback.

## Safe workflow

### Prerequisite: install the pinned shared contract

Both `plan` and `execute` first verify the first-party `visual-toolchain`
package against the one exact commit in `VISUAL_TOOLCHAIN_PIN.txt`. This guards
the receipt schema and tool identity even when no request will be sent. From a
clean checkout of that pinned commit, install it without resolving unrelated
dependencies:

The current pin is `b9416ce234a29f18c41ff509756a70309c0a2da3`. It follows the
shared tool's initial contract commit with only generic visual-schema alignment
and an input-bound regression; it adds no provider transport, execution path,
asset retention, or paid operation to ARDK.

```powershell
git -C D:\Code\gamedev\visual-toolchain rev-parse HEAD
# Must equal the sole value in ARDK\VISUAL_TOOLCHAIN_PIN.txt.
python -m pip install --no-deps D:\Code\gamedev\visual-toolchain
```

If the package is absent or its identity does not match the pin, the CLI fails
closed before it hashes or displays the planned request. Do not bypass that
error with a sibling working tree or copied schema files.

### 1. Plan without transmitting a prompt

Run this from the ARDK repository. Substitute the provider endpoint and a
model ID discovered at run time; the command prints only the prompt SHA-256 and
sanitized route metadata.

```powershell
python -m tools.pipeline.cli generate plan `
  --provider openrouter `
  --endpoint https://openrouter.ai/api/v1/images `
  --model <current-image-model-id> `
  "original 16-bit guardian sprite, transparent background"
```

### 2. Deliberately open the policy gate

This command is a validation checkpoint, not a network call. It exits after
confirming that an embedding host may choose an adapter/transport.

```powershell
python -m tools.pipeline.cli generate execute `
  --provider openrouter `
  --endpoint https://openrouter.ai/api/v1/images `
  --model <current-image-model-id> `
  --execute `
  --allow-provider openrouter `
  --max-call-usd 0.25 `
  --max-session-usd 1.00 `
  --output-root candidate-output `
  "original 16-bit guardian sprite, transparent background"
```

For PixelLab, use provider `pixellab` with endpoint
`https://api.pixellab.ai/v2/create-character-8dir` and
`--allow-provider pixellab`. The host integration is responsible for keeping
credentials outside ARDK, submitting the request only after this gate, enforcing
the actual budget, and writing a sanitized receipt after inspecting the result.

### 3. Treat the result as an untrusted candidate

1. Confirm that the prompt and reference material were lawful, original, and
   permitted by the selected provider's current terms.
2. Review the image manually. Do not trust its dimensions, palette, frame
   layout, alpha, or licensing metadata.
3. Make the approved image a normal ARDK input and run the deterministic
   platform pipeline with its usual dry-run safeguards.
4. Record only the sanitized receipt/provenance needed to reproduce the
   decision—not provider payloads or secrets.

## Project-specific boundaries

| Project or experiment | Appropriate use of generation | Boundary that must hold |
| --- | --- | --- |
| **EPOCH** (active SGDK/Genesis game) | Original hero, Fenrir, enemy, projectile, UI, or environment candidates before Genesis quantization and resource export. | A candidate is not game-ready until it meets the 16-color/palette, tile, VRAM, and sprite-budget constraints in the deterministic pipeline. Builds and emulator tests do not generate art. |
| **ARDK demos / ardk-assets** | Small, explicitly reviewed visual experiments and staging of approved original inputs. | Keep provenance with the asset; do not store provider responses, credentials, or raw prompts alongside assets. |
| **Neon Survivors / archived NES prototype** | Original synthwave-style candidates only, if work resumes. | The NES requires legal 2bpp/4-color tile data; input art remains a disposable candidate, not an engine dependency. |
| **Jazz MD** | Only a future original commercial content pack may use original-art candidates. | The current Jazz Jackrabbit data is a local, ignored content pack used to exercise a reusable SGDK engine. Do not transmit JJ1 files, extracted assets, screenshots, or derived material to an AI provider; do not commit them through ARDK. |
| **Zelda C64, cleanroom C64, and PC Engine research ports** | Normally none for source-derived or reference-derived material. | Never send private ROMs, extracted data, upstream disassembly, screenshots containing protected source assets, or other confidential research inputs to a provider. Preserve each experiment's documented private/research boundary. |
| **Manyweather** (`D:\Code\24`) | Its original material/solver brief may inform an ARDK **dry-run** candidate plan when its separately documented M8-C authoring path is ready. | This is not an adopted runtime integration. No paid or network action may run from Manyweather builds, tests, captures, packaging, or launch; candidates belong in its disposable shared work area and require curation, provenance, and an independently committed/pinned toolchain before any release-asset use. |

## Updating this guide

Provider models, aliases, availability, price, quota, maximum resolution, and
retention terms are external state. Do not update them by memory or paste a
large static vendor catalog into this file.

When provider behaviour changes:

1. Read the official provider documentation and query its current discovery
   endpoint when available.
2. Verify the ARDK adapter, request schema, response parser, and tests match
   the change before documenting it.
3. Update the **Last verified** date and link the official source.
4. Add or refresh a redacted fixture and a contract test; fixtures may retain
   identifiers and HTTPS URL identities only, never payloads or credentials.
5. Keep a newly chosen model/route/cost/terms check in the per-run receipt or
   project record, not in a permanent claimed-inventory table.

## Official references

- [PixelLab API v2 documentation](https://api.pixellab.ai/v2/docs)
- [OpenRouter image generation and image-model discovery](https://openrouter.ai/docs/guides/overview/multimodal/image-generation)
- [OpenRouter provider routing and privacy controls](https://openrouter.ai/docs/guides/routing/provider-selection)
- [Pollinations API documentation and model discovery](https://enter.pollinations.ai/api/docs/index)
