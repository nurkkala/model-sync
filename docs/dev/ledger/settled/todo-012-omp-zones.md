---
label: TODO-012-omp-zones
title: "The index names zones of local-only directories, and the omp consumer writes them"
state: done
added: 2026-12-22 10:37:16
closed: 2026-12-22 10:39:08
priority: 1
blocked_by: OPEN-011-locality
---

*Added 2026-12-22 10:37:16 · done 2026-12-22 10:39:08.*

OPEN-011-locality ruled that the index should say which providers are local and which
directories admit those alone, built for omp first. Before this, the rule for Nurk's
three work directories lived in two hand-kept entries of omp's `config.yml`, and a model
newly served had to be typed into one of them.

The index gains two things. A provider takes `reach`, `"local"` or `"cloud"`, and one
with neither is treated as not local. A `[zones.<name>]` table takes `paths`. A zone has
no key saying what it admits, since "local providers alone" is the one meaning it has.

The `omp` consumer writes a zone as two entries scoped to the zone's paths, and the
measurements in OPEN-011-locality say what each is for.

1. `disabledProviders` is the limit. It holds every provider omp lists, less those the
   index marks local.
2. `enabledModels` is the convenience. It holds the live models of the local providers,
   sorted.

Rulings taken while building:

1. omp is asked for its providers with `omp models --json`, run from `/`. Measured: the
   answer leaves out a provider that is disabled where the command runs, so run inside a
   zone it would omit the providers the zone refuses. The refused list is therefore the
   union of what the entry already holds and what omp lists, less the local providers. A
   provider leaves it by being marked local in the index and in no other way.
2. The chat catalog alone is asked. `--kind all` adds the pseudo-providers `local` and
   `web`, and refusing those would turn off speech and web search, which this ticket does
   not judge.
3. A zone's entries are found by their paths: an entry scoped to exactly the zone's
   directories, under `paths` or `path`. A zone whose paths change gets new entries and
   the old ones stay, still refusing. That errs toward the stricter file.
4. When omp cannot be asked, every zone is left as the file has it and the model lists
   are still written. A local provider that did not answer keeps the models its zone
   already offers.
5. The zones are staged on a copy of the settings, so a zone the file cannot take leaves
   no half of itself behind for a later write to carry.
6. A zone change writes `config.yml` and leaves `models.yml` alone when no model list
   changed.
7. `diff` and `apply` print one line for each consumer of a kind that is written no
   zones. A rule that reads "local alone" and silently binds one agent of three would be
   read as binding all three.

Measured on 2026-12-22 with `model-sync diff` against the real files, after marking
`ollama` and `omlx` local and naming the three work directories as the zone `work`: the
zone is up to date. The index now produces the entries that were kept by hand, six models
offered and `anthropic` refused.

Not in scope:

1. pi and opencode, each owed a ticket after its mechanism is measured.
2. A role in `modelRoles` that names a cloud model. omp refuses the provider in the zone,
   and what the role falls back to there was not measured.
3. A provider omp gains between two runs of `apply`, which is open in the zone until the
   second.
4. Writing `config.yml` in omp's own indentation. No setting of the YAML library
   reproduced the file byte for byte, so a zone write re-indents it.

**Done when** — With `reach = "local"` on a provider and a `[zones.<name>]` table of paths in the index, `model-sync apply omp` writes one scoped `enabledModels` entry holding the live models of the local providers and one scoped `disabledProviders` entry holding every other provider omp lists, never removes a refused provider the index has not marked local, and keeps a zone as it is when omp cannot be asked. `diff` shows the change. `make check` passes.

*2026-12-22 10:37:17 — started.* Working area: src/model_sync/{index,plan,cli}.py, consumers/omp.py, tests/test_omp.py, README, index.example.toml.

*2026-12-22 10:43:10* — `status` now reports what the index says of zones: each provider's `reach` on its title line, and for each zone its paths, the local providers it admits with what each serves, the providers it refuses, and which consumers are and are not written it. It states the index and asks no agent. What an agent's file holds for a zone is `diff`'s to report, and `show` prints the file itself.
