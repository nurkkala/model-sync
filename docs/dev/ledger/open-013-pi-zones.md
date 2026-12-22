---
label: OPEN-013-pi-zones
title: "Can a zone be written for pi"
state: open
added: 2026-12-22 10:39:24
priority: 2
blocked_by: OPEN-011-locality
---

*Added 2026-12-22 10:39:24.*


TODO-012-omp-zones writes a zone to omp and to no other consumer, and `diff` says so for
pi on every run. The question is whether pi has a setting that can carry one.

What is known, read from pi 1.10.0's own docs on 2026-12-22 and not run: `enabledModels`
in `settings.json` is described as the patterns for startup selection and model cycling,
a project's `.pi/settings.json` overrides the user's, and no setting that disables a
provider was found.

To measure before ruling, as OPEN-011-locality did for omp:

1. Whether `--model` gets past `enabledModels`. omp's key of the same name limits nothing.
2. Whether pi has any setting that refuses a provider outright.
3. Whether a project's `.pi/settings.json` is read without a trust prompt in the way.

A zone for pi would mean writing a file inside each directory the zone names, which no
consumer does today. If the first measurement comes out as omp's did and the second finds
nothing, the answer is no: a zone that pi can walk past should not be written at all.
