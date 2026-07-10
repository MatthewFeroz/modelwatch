# Coverage and detection contract

## Current sources

| Provider | Public announcement source | Inventory source | Credentials |
|---|---|---|---|
| OpenAI | API changelog | `/v1/models` | API key for inventory |
| Anthropic | Claude Platform release notes | — | none |
| Google | Gemini API release notes | Gemini Models API | API key for inventory |
| Mistral | Mistral changelog | `/v1/models` | API key for inventory |
| Cohere | Cohere release notes | `/v1/models` | API key for inventory |
| xAI | — | `/v1/models` | API key |
| Meta Llama | — | official `meta-llama` Hugging Face org | none |
| Qwen | — | official `Qwen` Hugging Face org | none |
| DeepSeek | — | official `deepseek-ai` Hugging Face org | none |
| Black Forest Labs | — | official Hugging Face org | none |
| Stability AI | — | official Hugging Face org | none |

All configured sources poll every five minutes by default. Detection latency is
therefore normally provider-publication delay plus 0–5 minutes. HTTP validators
avoid downloading unchanged changelogs. Failures use capped exponential
backoff and remain visible through `/api/health`, `/api/sources`, and `/api/runs`.

## What counts as a release

- A stable, preview, beta, experimental, image, audio, video, embedding,
  moderation, or specialist model is retained if its official source exposes a
  model ID.
- Moving `latest` names and explicit pointer language are aliases, not new
  models. Alias changes are separate events.
- Deprecations and retirements update lifecycle and create lifecycle events;
  replacement recommendations are not mislabeled as retired models.
- The initial snapshot is historical inventory and is never actionable.

## Known gaps

- Some providers have no public listing API, so their announcement page is a
  single point of failure.
- Cloud aggregators such as Bedrock, Vertex AI, Azure AI, and OpenRouter are not
  yet treated as release authorities; adding them would improve availability
  detection but introduces duplicates and regional lag.
- Official social accounts can announce before documentation changes. They are
  intentionally excluded until an authenticated, stable feed and a provenance
  policy are defined.
- Hugging Face organization membership is trusted as provider-controlled, but a
  repository creation may precede a public product announcement.

Production operators should alert when any configured source has consecutive
failures, when its last success exceeds twice the polling interval, or when a
parser sanity check fails.

