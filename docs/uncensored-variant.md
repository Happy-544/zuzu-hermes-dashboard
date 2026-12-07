# Fix Jarvis Hermes Uncensored

This is an isolated working copy of the latest Zuzu Hermes Dashboard. The
original `jarvis-hermes-dashboard` checkout is not modified by this variant.

## Current boundary

- Zuzu's persona and Egyptian Arabic behavior are preserved from the source
  checkout.
- Voice and conversation model settings are separate. `liveModel`/`voice`
  control the voice path; `provider`/`model` control the conversation brain.
- The existing provider and custom-model controls are retained. They can point
  at an OpenAI-compatible endpoint such as Venice or OpenRouter without
  changing the interface.
- The experimental copy selects Venice `deepseek-v4-1-flash-uncensored` in
  Hermes mode. Hermes remains the agent for conversation and tools; the
  original Zuzu checkout is unchanged.

## Validation before final model approval

The Venice account was queried through its OpenAI-compatible model endpoint.
The account exposes DeepSeek uncensored variants, and the provisional
`deepseek-v4-1-flash-uncensored` model returned a short Egyptian-Arabic reply
in about one second in a local latency check. A second check returned one
`get_weather` function call, confirming tool-call support at the API level.
Hermes now has a private named Venice provider using `VENICE_API_KEY` from its
local `.env`. A live Hermes API check returned an Egyptian-Arabic reply and a
separate read-only terminal tool call on this model. This verifies the model
route and one tool, not every integration or voice behavior.

## Next decision

Keep the API key in private `.env` files only; never place credentials in the
repository or UI. Test voice and longer tool workflows before treating this
experimental variant as the primary Zuzu installation.

