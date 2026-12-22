# model-sync

A coding agent such as [pi](https://pi.dev), [opencode](https://opencode.ai), or
[omp](https://omp.sh) reads the models of a local server from a list someone typed into
its configuration, and that list goes stale the first time a model is pulled or removed.
`model-sync` asks each server which models it serves and writes the answer into every
agent's file.

```sh
model-sync status   # ask every provider, show what each serves
model-sync diff     # show what apply would change in each file, writing nothing
model-sync apply    # write, keeping a backup of each file replaced
model-sync show     # print each agent's files as they are now, keys redacted
```

On a terminal, `apply` also asks what to do with a setting that names a model no longer
served: replace it with a live one, remove it, or leave it.

`diff`, `apply`, and `show` take consumer names (`model-sync apply pi`) and act on every
consumer when given none. `diff --exit-code` exits 1 when any file would change.

## Terms

A **provider** is a server that serves models: an Ollama daemon, an oMLX server, a
LiteLLM gateway, a cloud API. A **consumer** is a program whose configuration file lists models. The
**index** is the one file kept by hand, `~/.config/model-sync/index.toml`. It lists the
providers to ask and the consumer files to write, and it holds corrections to what a
provider reports.

## Rules the tool follows

1. **A model leaves a file only when its provider answered and did not list it.** A
   provider that cannot be reached (a tunnel down, a key rejected, a timeout) keeps every
   entry the file already has, and `diff` reports it as unreachable with the reason.
2. **A value in the index beats the value a provider reports.** A model the index does
   not mention still appears, with the reported values and a name made from its id.
3. **The tool owns one thing in a consumer's file: the model list of each provider in the
   index.** Every other key stays as it was, including providers the index does not list,
   with two exceptions: the one rule 4 describes, and the entries of a [zone](#zones)
   where the index names one. Inside an owned list the tool is the sole
   author, so a hand edit there is overwritten at the next `apply`. Put the correction in
   the index.
4. **A setting that points at a model no longer served draws a warning and blocks
   nothing.** The tool checks pi's default model, opencode's `model` and
   `agents.*.model`, and omp's `modelRoles`. `status` and `diff` report such a setting
   and leave it alone. So does `apply` when its input is no terminal. On a terminal,
   `apply` asks about each one (see [Stale settings](#stale-settings)) and edits a
   setting only on your answer.
5. **Nothing runs unless you run it.** There is no daemon and no schedule.

## The index

```toml
[providers.ollama]
kind = "ollama"
base_url = "http://127.0.0.1:11434"   # the server's root, without /v1
max_output = 16384                    # for every model here without its own

[providers.ollama.models."qwen3:4b"]  # optional, one table per model to correct
name = "Qwen3 4B"
max_output = 8192

[providers.gateway]
kind = "litellm"
base_url = "http://127.0.0.1:4000"
api_key = "$GATEWAY_KEY"

[consumers.pi]
kind = "pi"
path = "~/.pi/agent/models.json"

[consumers.opencode]
kind = "opencode"
path = "~/.config/opencode/opencode.jsonc"
```

A provider takes these keys:

| Key | Meaning |
| --- | --- |
| `kind` | The probe to use (see [Provider kinds](#provider-kinds)) |
| `base_url` | The server's root URL, without `/v1` |
| `name` | Display name, used when the tool creates the provider's block in a file |
| `api_key` | A literal key, `$NAME` or `${NAME}` from the environment, or `!command` whose output is the key |
| `sync` | `false` shows the provider in `status` and writes it to no consumer (default `true`) |
| `reach` | `"local"` when what is sent to the provider stays on hardware and networks you run, `"cloud"` when it does not. A [zone](#zones) admits a provider marked `local` and no other. |
| `timeout` | Seconds to wait for each answer (default 5) |
| `exclude` | Glob patterns of model ids to leave out |
| `max_output` | Output limit for every model without one of its own |
| `context` | The window the server runs its models with. A model is written with the smaller of this and the context it reports, and its reported input limit is held to the same number. |
| `extra.<consumer kind>` | Keys merged into every model entry written for that kind of consumer |
| `reasoning_extra.<consumer kind>` | The same, for models that reason |
| `models."<id>"` | Corrections for one model |

A model table takes `name`, `context`, `max_input`, `max_output`, `vision`, `tools`,
`reasoning`, and `extra.<consumer kind>`. An output limit is chosen in this order: the
model's `max_output`, the provider's `max_output`, the reported value. A model's own
`context` is written as given, above the provider's `context` when it says so. A model with no
word on a flag is written as able to call tools, unable to see images, and without
reasoning.

A consumer takes `kind`, `path`, and optionally `providers`, a list of provider ids that
restricts what the consumer receives. Without it a consumer receives every provider whose
`sync` is true.

A zone, `[zones.<name>]`, takes `paths`, a list of directories (see [Zones](#zones)).

An unknown key anywhere in the index is an error that shows the key.

[`index.example.toml`](index.example.toml) is a commented index to copy and change. A test
loads it, so it stays true to the schema.

## Provider kinds

| Kind | Asks | Learns |
| --- | --- | --- |
| `litellm` | `/model/info` | Ids, input and output limits, vision, tools, reasoning, as the gateway's operator configured them |
| `ollama` | `/api/tags`, then `/api/show` for each model | Ids, context window, vision, tools, reasoning. Embedding models are dropped. |
| `omlx` | `/v1/models`, then `/v1/models/status` | Ids, context window, output limit, vision, reasoning. Embedding, reranking, and audio models are dropped. |
| `openai` | `/v1/models` | Ids alone |

pi and opencode each carry a catalog of cloud models and refresh it themselves, so a
cloud provider needs no entry here. One with `sync = false` shows in `status` whether its
key works and what the key can reach.

## Consumer kinds

| Kind | File | How it is edited |
| --- | --- | --- |
| `opencode` | `opencode.jsonc` | Edited as text. The span of the provider's `models` value is replaced and nothing else, so comments outside that span survive and comments inside it do not. |
| `omp` | `models.yml` | Loaded as YAML and written back with the provider's `models` list replaced. Comments and key order survive. A key the tool does not write, such as `cost`, leaves an entry it rewrites. |
| `pi` | `models.json` | Loaded as JSON and written back with the provider's `models` list replaced. pi reads the file again each time `/model` opens. |

When a file has no block for a provider, the tool creates one from the index: the
endpoint at `base_url` plus `/v1`, and for pi the `api_key` setting as written (pi
resolves `$NAME` and `!command` itself). It writes no key into an opencode file, since
opencode keeps keys in its own store. For omp the block is the same as pi's with two
differences: `$NAME` is written as `NAME`, which omp reads as a variable's name, and a
provider without a key gets `auth: none`.

omp asks an Ollama server for its models by itself when the provider's block carries
`discovery`, and lays the block's `models` list over what it finds. The tool leaves
`discovery` alone and writes the list, so the names and limits in the index reach omp
either way.

A provider whose entries already match is left untouched, so its hand formatting stays.

## Stale settings

A setting is stale when it names a model whose provider answered without it. A provider
that could not be reached makes no setting stale, since nothing is known about what it
serves.

On a terminal, `apply` lists the models live in that run across the providers the
consumer receives, and takes one of three answers for each stale setting:

| Answer | Effect |
| --- | --- |
| A number | The setting names that model instead |
| `r` | The setting is deleted, and the agent falls back to its own default |
| `l`, or Enter | The setting stays, and the warning returns at the next run |

Input that ends at a question (Ctrl-D) answers `l` to it and to every question after it,
so the model lists are still written. Ctrl-C stops the run.

A model with a table in the index draws the warning and no question. The table says you
expect the model back, as with one that is pulled and removed by turns. Delete the table
to be asked.

In an opencode file the edit replaces the setting's value or deletes its member, and
every comment outside that member survives. Removing `agents.<name>.model` from an agent
that held nothing else removes the agent's block, and removes `agents` after its last
agent. A comment on a line of its own above the removed text stays where it was. pi keeps its default in
`settings.json` beside `models.json`. The tool rewrites that file with `defaultProvider`
and `defaultModel` changed or removed and every other key kept in order; the file's hand
formatting is lost.

omp keeps one model per role under `modelRoles` in `config.yml` beside `models.yml`, each
written `provider/model` with an optional thinking level after a last colon. Every role is
checked. A replaced role keeps its level, a removed role is deleted, and `modelRoles` goes
after its last role. The file's comments and key order survive and its indentation is
rewritten. `enabledModels` in the same file is a filter and is never checked or edited.

## Zones

A zone is a set of directories in which an agent may use local providers alone:

```toml
[providers.ollama]
reach = "local"

[zones.work]
paths = ["~/work/client-a", "~/work/client-b"]
```

`reach` is declared and never guessed from the URL, since a tunnel to another network and
a gateway that forwards to a cloud API both answer at `127.0.0.1`. A provider with no
`reach` is treated as not local.

Zones are written to an `omp` consumer and to no other kind. `diff` and `apply` say so
for each consumer they skip. In omp's `config.yml` a zone is two entries scoped to the
zone's paths, and each does a different job, measured against omp 19.8.8:

| Entry | Holds | What omp does with it |
| --- | --- | --- |
| `disabledProviders` | Every provider omp lists that the index does not mark local | Refuses the provider in those directories and beneath them, `--model` included |
| `enabledModels` | The models the local providers serve now | Offers those models and falls back to one of them when the default is not among them. `--model` gets past it. |

The first entry is the limit and the second is a convenience. Four rules follow from
that:

1. **A provider leaves the refused list only when the index marks it local.** omp is
   asked which providers it has (`omp models --json`, run from `/`), and it omits one
   that is disabled, so a provider already refused stays refused however omp answers.
2. **A zone is left as it is when omp cannot be asked.** The model lists are still
   written.
3. **A local provider that could not be reached keeps the models its zone offers**, as
   rule 1 of the tool keeps its entries.
4. **The entries are found by their paths.** An entry scoped to exactly the zone's
   directories is the zone's, and is created when there is none. Change a zone's paths
   and the old entries stay in the file, still refusing, until you remove them.

`status` prints each provider's `reach` and, for each zone, its paths, the providers it
admits with what each serves now, the providers it refuses, and the consumers that are
and are not written it. That is the index's account and asks no agent. `diff` says
whether an agent's file agrees, and `show` prints the file.

Write a path as omp reports it. On macOS omp sees `/tmp/x` where the shell may say
`/private/tmp/x`, and a scope that names the second never matches.

What a zone does not cover:

- A provider omp gains after the last `apply`, such as one you log in to, is open in the
  zone until the next `apply`.
- A role in `modelRoles` that names a cloud model is not checked against the zone. omp
  refuses the provider there; what the role falls back to was not measured.
- omp's web search and other tools that reach the network are no part of this.

Writing a zone rewrites `config.yml` through the YAML parser: comments and key order
survive, and the file's indentation changes.

## Reading the files

`show` prints every file a consumer reads, each under its consumer's name and its path:
the model list first, then the settings file where the consumer has one (pi's
`settings.json`, omp's `config.yml`). It asks no provider and writes nothing. A file that
does not exist is named and reported as missing.

The value of every member whose key ends in `apiKey`, `api_key`, `token`, `secret`,
`password`, or `authorization` is printed as `<redacted>`, whether it holds a key or the
command that fetches one. On a terminal the text is colored by syntax and paged through `$PAGER`; `--no-pager`
prints it straight. Through a pipe it is the file's own text with those values replaced,
and `--color` colors it there too, for a pager of your own choosing. That pager has to
pass color through: `less` and macOS's `more` both take `-R` for it
(`model-sync show --color | more -R`).

## Backups

`apply` copies each file it is about to replace to
`~/.local/state/model-sync/backups/<consumer>/<timestamp>-<filename>`, mode 600, and
prints the path. The new file is written beside the old one and renamed over it, with the
old file's permissions. A symlinked file is written through the link. pi's `settings.json`
and omp's `config.yml` are backed up and written the same way when a stale setting is
replaced or removed.

## Adding a provider kind

Write one function in `src/model_sync/probes.py` under `@probe("<kind>")`. It receives
the provider's index entry and an HTTP client that already carries the base URL, the
timeout, and the bearer key, and it returns a list of `Model`, with `None` for anything
the server does not report. A probe raises an `httpx` error when the server could not be
asked, and the caller records the provider as unreachable.

## Adding a consumer kind

Subclass `Consumer` in a new module under `src/model_sync/consumers/`, decorate it with
`@consumer("<kind>")`, and import the module at the bottom of
`consumers/__init__.py`. The class supplies eight methods:

1. `load` reads the file.
2. `current` returns the entries a provider has in the file now.
3. `entry` renders one model in the file's vocabulary.
4. `stage` replaces a provider's list in memory.
5. `references` lists the settings that point at a model.
6. `repoint` makes one of those settings name another model.
7. `drop` deletes one of those settings.
8. `text` returns the file as it would be written.

Backups and the atomic write are inherited. A consumer whose settings live in a second
file, as pi's and omp's do, also overrides `pending` to name that file when it has been
edited.

## Limits

- The context window reported for an Ollama model is the model's maximum. Ollama runs a
  model with the window set by `num_ctx` or by the server's default, which may be
  smaller. `ollama ps` shows the running window of a loaded model; set the provider's
  `context` to that number.
- A LiteLLM gateway reports whatever its operator typed. A gateway that repeats its input
  limit as its output limit needs `max_output` set in the index.
- A provider carries one id, used in the index and in every consumer's file. A consumer
  that calls the same provider by another id is unsupported.

## Development

`make` lists the targets. `make check` runs the linter and the tests; no test reaches a
real server or a real configuration file. `make install` puts `model-sync` on `PATH` as
an editable install, and the installed command runs the checkout.

Planned work and the rulings behind the tool live in `docs/dev/ledger/`, one ticket per
file. `make todo` lists what is pending.
