---
label: TODO-009-omp-consumer
title: "An omp consumer kind writes Oh My Pi's models.yml"
state: done
added: 2026-12-22 10:07:53
closed: 2026-12-22 10:07:53
priority: 1
---

*Added 2026-12-22 10:07:53 · done 2026-12-22 10:07:53.*

Oh My Pi (`omp`, 19.8.8 on this machine) reads custom providers from
`~/.omp/agent/models.yml`. A provider block there holds a `models` list in pi's vocabulary:
`id`, `name`, `contextWindow`, `maxTokens`, `reasoning`, `input`. The `omp` consumer writes
that list.

Read from omp's `docs/models.md` on 2026-12-22, and not tested against a running omp:

1. A `models` entry whose provider and id match a discovered model patches it field by
   field, and one that matches nothing is appended. A block that carries `discovery`
   therefore still takes its names and limits from the list, so the tool leaves
   `discovery` alone.
2. `apiKey` is read first as the name of an environment variable and then as a literal,
   and `!command` is run. The index's `$NAME` is therefore written as `NAME`.
3. A provider with a `models` list needs `apiKey` unless it says `auth: none`, so a
   provider with no key in the index is created with `auth: none`.
4. A file that fails omp's schema loads nothing. A new block therefore carries `baseUrl`,
   `api`, and the key or `auth`, and no `name`, which the documented keys do not include.

Rulings taken while building:

1. The file goes through `ruamel.yaml`, a new dependency, in round-trip mode. Comments and
   key order survive a write. Rejected: PyYAML, which oMLX's own `launch omp` uses and
   which drops every comment in the file.
2. The settings checked are the roles under `modelRoles` in `config.yml`. A role is
   `provider/model`, with an optional thinking level after a last colon. The level is one
   of seven words and is taken off before the model is looked up, since an Ollama id
   carries colons of its own. A replaced role keeps its level.
3. `config.yml` is rewritten through the same parser when a role is replaced or removed.
   Its comments and key order survive. Its indentation does not, as omp writes that file
   four spaces deep in a style the parser cannot reproduce. `settings.json` for pi loses
   its formatting the same way.
4. `enabledModels` in `config.yml` is left alone. It is a filter of selectors and globs,
   scoped by path, and no entry of it is a setting that names one model.
5. An entry the tool rewrites loses a key the tool does not write. The block oMLX wrote
   carries `cost` on its one model, and `extra.omp` in the index is where to put it back.

Measured on 2026-12-22 with `model-sync diff` against the real file: two models removed
from the `ollama` block that Ollama no longer serves, five given names and limits, and the
`omlx` entry changed to `reasoning: true` with its `cost` dropped. No role was stale.

Not in scope: whether omp reads `models.yml` again without a restart, which its
documentation does not say.

**Done when** — With a consumer of `kind = "omp"`, `model-sync apply` replaces each provider's `models` list in `models.yml` and keeps every other key and comment, and a stale `modelRoles` entry in `config.yml` is replaced or removed on the owner's answer. The README's consumer-kinds table and `index.example.toml` carry the kind. `make check` passes.

