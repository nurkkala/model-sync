---
label: TODO-010-show-files
title: "show prints each consumer's files with every key redacted"
state: done
added: 2026-12-22 10:15:04
closed: 2026-12-22 10:15:04
priority: 1
---

*Added 2026-12-22 10:15:04 · done 2026-12-22 10:15:04.*

With three consumers the index writes five files in three formats and three folders, and
reading what a harness holds meant remembering each path and keeping a key off the screen
by hand. `model-sync show` prints them.

Each consumer class answers `files()`: the model file, then the settings file where it has
one. `show` prints each under the consumer's name and the path, colored by syntax on a
terminal and as the file's own text through a pipe. It asks no provider, so it works with
every server down, and it loads no file through its parser, so a file the tool cannot
parse is still printed.

Redaction works on the text. The value of a member whose key ends in `apiKey`, `api_key`,
`token`, `secret`, `password`, or `authorization` becomes `<redacted>`, in JSON and in
YAML. The match is on the end of the key so that `maxTokens` is left alone. A command that
fetches a key is redacted with the keys, since a command line can carry a secret of its
own.

Nurk chose this form on 2026-12-22 over two others offered:

1. One table of what each file holds, in the columns `status` prints. It compares
   harnesses at a glance and hides every key the tool does not own.
2. A `paths` command that prints the paths alone for an editor. It redacts nothing, since
   it prints no content.

Not in scope: the index itself, which `show` does not print.

**Done when** — `model-sync show` prints the model file and the settings file of every consumer in the index under its name and path, takes consumer names, and prints no key: on 2026-12-22 the two real keys held in the files of pi, omp, and opencode appeared nowhere in its output. `make check` passes.

*2026-12-22 10:19:01* — Nurk asked for color through a pager. On a terminal `show` now pages through `$PAGER` with color kept, and `--no-pager` turns that off. `--color` colors the text through a pipe. Measured on this Mac: `less` 710 passes color with `-R` or with `--RAW-CONTROL-CHARS` in `LESS`, and `more`, the same program under another name, ignores `LESS` and prints each escape as `ESC[31m` unless given `-R` or `MORE=-R`.
