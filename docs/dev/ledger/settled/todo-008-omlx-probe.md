---
label: TODO-008-omlx-probe
title: "An omlx provider kind reads an oMLX server's models and their limits"
state: done
added: 2026-12-22 10:03:16
closed: 2026-12-22 10:03:16
priority: 1
---

*Added 2026-12-22 10:03:16 · done 2026-12-22 10:03:16.*

oMLX 0.8.8 serves MLX models on an OpenAI-compatible endpoint, so `kind = "openai"` already
listed its models, with ids alone. The server reports more, across two endpoints, and the
`omlx` kind reads both.

1. `/v1/models` lists what a request may name, with `model_type` and `max_model_len`. It
   applies the server's own visibility rules: a hidden model is absent, and a model with an
   alias is listed under the alias.
2. `/v1/models/status` adds `max_tokens` and `reasoning_levels` for each model, keyed by the
   id on disk, with `model_alias` beside it.

The probe takes the list from the first and joins the second by id or alias. A model is kept
when its `model_type` is `llm`, `vlm`, or absent, which drops the embedding, reranking, audio,
and document models the server lists beside the chat ones. `vlm` is written as seeing
images. A model reasons when its `reasoning_levels` is non-empty. The server says nothing
about tool calling, so the default stands.

Measured on 2026-12-22 against the server on this machine: one model, reported with a context
of 1048576, an output limit of 32768, vision, and four reasoning levels. The context is the
model's maximum. Whether the machine's memory can hold a window that size was not measured;
where it cannot, the provider's `context` key is the correction, as with Ollama.

Rejected: reading `/v1/models/status` alone. It lists hidden models and omits the aliases a
request must use, so the tool would write ids the server refuses or hides.

A failure of either endpoint makes the provider unreachable. Read from oMLX's
source and not run: with its `allow_unauthenticated_inference` on, `/v1/models` answers
without a key and `/v1/models/status` still asks for one, so that setup needs the key in the
index all the same.

Not in scope: where oMLX puts a thinking model's chain of thought (`reasoning_content` in its
response schema) and whether pi and opencode read it without a `reasoning_extra` entry.

**Done when** — With `kind = "omlx"` on a provider, `model-sync status` lists the server's chat models with the context, output limit, vision, and reasoning it reports, and leaves out its embedding, reranking, and audio models. The README's provider-kinds table and `index.example.toml` carry the kind. `make check` passes.

