---
label: OPEN-011-locality
title: "Should the index mark providers local or cloud, and restrict directories to local ones"
state: ruled
added: 2026-12-22 10:25:54
closed: 2026-12-22 10:37:10
priority: 1
---

*Added 2026-12-22 10:25:54 · ruled 2026-12-22 10:37:10.*


Nurk keeps three work directories on local models alone. When this was asked, before
TODO-012-omp-zones, that rule lived in omp's `config.yml` and nowhere else: `enabledModels` lists six models for those paths and
`disabledProviders` turns `anthropic` off there. The list was kept by hand. On 2026-12-22 a
model newly served by oMLX had to be typed into it, and a model removed from Ollama would
stay named in it. The question is whether the index should hold the rule, so that every
consumer gets it and the lists follow what is served.

What each consumer offers, read on 2026-12-22 and none of it tested by running the agent:

| Consumer | Restricting models | Per directory |
| --- | --- | --- |
| omp 19.8.8 | `enabledModels` (selectors and globs) and `disabledProviders` in `config.yml` | An entry of either key carries `paths` |
| pi 1.10.0 | `enabledModels` in `settings.json`, documented as the patterns for startup selection and model cycling. No setting that disables a provider was found in its docs. | A project's `.pi/settings.json` overrides the user's |
| opencode 2.2.0 | The names `enabled_providers`, `disabled_providers`, and a provider's `whitelist` and `blacklist` are in the executable's config schema | Not read; opencode merges a project's own config file |

The opencode names sit beside `npm` and `options` in that schema, the older spelling of a
provider block, and Nurk's file uses the newer `package` and `settings`. Whether they apply
to a file in the newer spelling is unverified, and is the first thing to settle for
opencode.

A sketch, to rule on:

1. A provider takes `reach = "local"` or `reach = "cloud"`, declared and never guessed
   from the URL. `spark-cluster` is reached at `127.0.0.1` through a tunnel, and a gateway
   on this machine can forward to a cloud API, so the address says nothing.
2. A top-level table names directories and what they allow, such as
   `[zones.work] paths = [...]`, `allow = "local"`.
3. Each consumer writes the zone in its own way: omp as one `enabledModels` entry and one
   `disabledProviders` entry with those paths, pi as `enabledModels` in each directory's
   `.pi/settings.json`, opencode as whatever its project file takes.

What a ruling has to weigh:

1. The cloud providers are mostly absent from the index, since each agent carries its own
   catalog. A zone therefore has to be an allow-list of what is local. A deny-list of what
   is cloud would miss every provider the index never heard of.
2. An agent sends text to more than its main model. omp's `smol` role is
   `anthropic/claude-opus-5-5`, and opencode's `agents.title.model` names a model too. A
   zone that restricts the picker and leaves a role pointing at a cloud model leaks all
   the same.
3. None of these settings is known to be a hard limit. pi documents its key as scoping
   selection and cycling. Whether `--model` or a role gets past omp's is untested. Until
   that is measured the feature is a convenience and must not be described as a guard.
4. Rule 3 says the tool owns one thing in a consumer's file. This adds a second, and for
   pi it means writing files inside project directories.

Recommended: build it for omp first, where the mechanism exists and is in use, as the
smallest step that removes the hand-kept list: `reach` on a provider, one zone table, and
the `omp` consumer writing the two path-scoped entries. Measure point 3 against omp before
writing a word of documentation that says "restricts". Take pi and opencode as separate
tickets once their mechanisms are verified. The answer flips to "no" if the test shows
omp's filter is cosmetic, since a rule that does not hold is worse kept in one more place.

*2026-12-22 10:31:14* — Measured against omp 19.8.8 in a scratch directory, each run `omp -p` with a `--config` overlay, a one-word prompt, and the answering provider read from `--mode json`.

1. An overlay is applied: one that set `modelRoles.default` to the oMLX model changed which model answered.
2. `enabledModels` does not stop a model named with `--model`. With the list holding one Ollama model, unscoped, `--model omlx/Qwen4-35B-A3B-oQ8e-mtp` was answered by oMLX. The key filters selection and is no limit.
3. `disabledProviders` unscoped is a limit: with `omlx` in it, the same command exited 1 with 'Provider "omlx" is disabled'.
4. `disabledProviders` scoped to the directory did not stop the same command, under `paths:` as Nurk's file spells it and under `path:`. Whether a scoped entry in `config.yml` itself behaves as it did in an overlay was not measured, since that means editing the real file or running omp in a work directory.
5. Disabling a provider moves the default elsewhere without stopping. With `ollama` disabled and no `--model`, omp warned that the default `ollama/qwen4:35b-a3b` was unavailable and answered from `anthropic/claude-opus-5-5`. That run sent the test prompt to Anthropic on Nurk's account, which the test was meant never to do.

What this does to the recommendation: an allow-list written as `enabledModels` restricts nothing, so the sketch's zone cannot rest on it. The key that holds is `disabledProviders`, a deny-list, and point 1 of the weighing said a deny-list misses every provider the index never heard of. Finding 5 is the case point 2 warned of, seen happening. Nothing was built.

*2026-12-22 10:34:05* — Finding 4 of the previous note was wrong, and the test behind it was invalid. omp reports its working directory as `/tmp/...`, and the scoped entries named `/private/tmp/...`, so they never matched. The scoped tests were run again with the path omp reports, as entries in the real `config.yml`, which was restored afterward to the bytes it held before.

1. A scoped `disabledProviders` entry is a limit inside its paths. With `omlx` disabled for the directory, `--model omlx/Qwen4-35B-A3B-oQ8e-mtp` exited 1 with 'Provider "omlx" is disabled' from that directory and from a subdirectory of it, and was answered from a directory outside.
2. A scoped `enabledModels` entry changes the default inside its paths and limits nothing. With the directory's list holding the oMLX model alone, a run with no `--model` warned that the default `ollama/qwen4:35b-a3b` was 'not in enabledModels' and answered from oMLX. The same directory with `--model ollama/qwen4:35b-a3b` was answered by Ollama.
3. omp's own code reads a scope from `path`, `paths`, `pathPrefix`, or `pathPrefixes`, and a scope matches a directory at or beneath it.

So Nurk's three work directories do refuse `anthropic`, by the `disabledProviders` entry. The `enabledModels` entry there sets what is offered and what the default falls to. Findings 2, 3, and 5 of the previous note stand. Not measured: what a role such as `smol`, which names an Anthropic model, falls to inside those directories.

For the sketch: a zone needs both keys. The deny-list is the limit, and it has to name every provider that is not local. omp listed three providers on this machine, Anthropic, Ollama, and omlx, so today that list is one name.

*2026-12-22 10:37:09* — Ruled by Nurk on 2026-12-22, after the measurements above: yes, built for omp first. A provider takes `reach`, a top-level `zones` table names directories, and the `omp` consumer writes both scoped entries: `enabledModels` from what the local providers serve, and `disabledProviders` naming every provider omp lists that the index does not mark local. The narrower option, keeping the model list alone and leaving `disabledProviders` to hand, was offered and passed over. pi and opencode wait on their own tickets, each after its mechanism is measured as omp's was.
