---
label: OPEN-014-opencode-zones
title: "Can a zone be written for opencode"
state: open
added: 2026-12-22 10:39:24
priority: 2
blocked_by: OPEN-011-locality
---

*Added 2026-12-22 10:39:24.*


TODO-012-omp-zones writes a zone to omp and to no other consumer, and `diff` says so for
opencode on every run. The question is whether opencode has a setting that can carry one.

What is known, read from the opencode 2.2.0 executable on 2026-12-22 and not run: its
config schema carries the names `enabled_providers`, `disabled_providers`, and a
provider's `whitelist` and `blacklist`. They sit beside `npm` and `options`, the older
spelling of a provider block, and Nurk's file uses the newer `package` and `settings`.

To measure before ruling:

1. Whether those keys are read from a file in the newer spelling, and under what names.
2. Whether a disabled provider is refused when a model of it is asked for by name.
3. Where a per-directory rule can live. opencode merges a project's own config file, and
   a zone would then mean writing a file inside each directory it names.
