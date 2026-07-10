# 001 — Baselines, evidence, and aliases

The throwaway ingestion-state prototype tested initial inventory, a new model,
duplicate announcement evidence, and a moving alias. It established these
rules, now absorbed into the production database reducer:

- Every source owns an independent silent baseline.
- Provider plus immutable model ID is the release identity.
- Repeated observations add evidence and never duplicate the release event.
- Aliases live outside the model table and emit `alias_changed`, not
  `model_released`.
- Actionable events and delivery are separated by a transactional outbox.

This prevents first-run notification floods, double alerts across provider
channels, and false releases caused by names such as `model-latest`.

