"""Oh My Pi's `~/.omp/agent/models.yml`: YAML, each provider holding a list of models.

The file is loaded and written back through a round-trip parser, so its comments and key
order survive. omp keeps the model each role uses in `config.yml` beside that file, under
`modelRoles`. The tool reads it to warn about a role whose model is no longer served, and
writes it only when `apply` asked and was told to replace or remove that role.
"""

from __future__ import annotations

import copy
import io
import json
import subprocess
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from model_sync.consumers import (
    Consumer,
    ConsumerError,
    Reference,
    ZonePlan,
    consumer,
    v1_url,
)
from model_sync.index import _ENV_REFERENCE, Provider, Zone
from model_sync.resolve import Resolved

# A role may end in a thinking level, `ollama/gpt-oss:120b:high`, which is no part of the
# model's id.
_LEVELS = ("off", "minimal", "low", "medium", "high", "xhigh", "max")


def _yaml() -> YAML:
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = 4096  # never fold a long line
    return yaml


def _dump(data: Any) -> str:
    out = io.StringIO()
    _yaml().dump(data, out)
    return out.getvalue()


def _plain(value: Any) -> Any:
    """The parser's own containers as dicts and lists, so two entries compare and print."""
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_plain(item) for item in value]
    return value


def listed_providers() -> set[str]:
    """Every provider omp offers a chat model from, asked of omp itself.

    Run from `/`, which no zone names, since omp leaves a provider out of this list in
    a directory where that provider is disabled.
    """
    try:
        done = subprocess.run(
            ["omp", "models", "--json"],
            cwd="/",
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        rows = json.loads(done.stdout)["models"]
        return {row["provider"] for row in rows}
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as e:
        raise ConsumerError(
            f"omp could not be asked for its providers: {type(e).__name__}: {e}"
        ) from None


def _scope(entry: Any) -> set[str] | None:
    """The directories a scoped entry names, or None for an entry with no scope."""
    if not isinstance(entry, dict):
        return None
    named: list[str] = []
    for key in ("path", "paths"):
        value = entry.get(key)
        named += [value] if isinstance(value, str) else list(value or [])
    return {str(Path(path).expanduser()) for path in named} or None


@consumer("omp")
class Omp(Consumer):
    def load(self) -> None:
        try:
            self.data = _yaml().load(self.path.read_text())
        except FileNotFoundError:
            self.data = None
        except YAMLError as error:
            raise ConsumerError(f"{self.path}: {error}") from None
        if self.data is None:
            self.data = {}
        if not isinstance(self.data, dict) or not isinstance(
            self.data.get("providers", {}), dict
        ):
            raise ConsumerError(
                f"{self.path}: expected a mapping holding a `providers` mapping"
            )
        # An absent or unreadable config file means no role to check or edit.
        self.settings_path = self.path.with_name("config.yml")
        try:
            settings = _yaml().load(self.settings_path.read_text())
        except (OSError, YAMLError):
            settings = None
        self.settings = settings if isinstance(settings, dict) else None

    def _scoped(self, key: str, values: str, paths: list[str]) -> tuple[Any, bool]:
        """The entry under `key` scoped to exactly `paths`, made when there is none."""
        entries = self.settings.setdefault(key, [])
        if not isinstance(entries, list):
            raise ConsumerError(f"{self.settings_path}: `{key}` is not a list")
        for entry in entries:
            if _scope(entry) == set(paths):
                if not isinstance(entry.get(values) or [], list):
                    raise ConsumerError(
                        f"{self.settings_path}: `{key}` holds `{values}` that is no list"
                    )
                return entry, False
        entry = {"paths": list(paths), values: []}
        entries.append(entry)
        return entry, True

    def stage_zones(
        self, zones: dict[str, Zone], local: dict[str, list[str] | None]
    ) -> list[ZonePlan]:
        if self.settings is None:
            if self.settings_path.exists():
                raise ConsumerError(
                    f"{self.settings_path}: not a readable YAML mapping"
                )
            self.settings = {}
        listed = listed_providers()
        # Staged on a copy, so that a zone the file cannot take leaves no half of itself.
        kept, self.settings = self.settings, copy.deepcopy(self.settings)
        try:
            plans = self._stage_zones(zones, local, listed)
        except ConsumerError:
            self.settings = kept
            raise
        if any(plan.has_changes for plan in plans):
            self.settings_edited = True
        else:
            self.settings = kept
        return plans

    def _stage_zones(
        self,
        zones: dict[str, Zone],
        local: dict[str, list[str] | None],
        listed: set[str],
    ) -> list[ZonePlan]:
        plans = []
        for name, zone in zones.items():
            paths = [str(path.expanduser()) for path in zone.paths]
            plan = ZonePlan(name, len(paths))

            # `enabledModels` decides what is offered and what the default falls to.
            # A provider that was not asked keeps the models the zone already offers.
            entry, made_models = self._scoped("enabledModels", "models", paths)
            before = [str(model) for model in entry.get("models") or []]
            wanted: list[str] = []
            for provider_id, live in local.items():
                prefix = f"{provider_id}/"
                wanted += (
                    [model for model in before if model.startswith(prefix)]
                    if live is None
                    else [prefix + model_id for model_id in live]
                )
            wanted = sorted(set(wanted))
            plan.allowed = [model for model in wanted if model not in before]
            plan.disallowed = [model for model in before if model not in wanted]
            if before != wanted:
                entry["models"] = wanted

            # `disabledProviders` is the limit. A provider leaves it only when the index
            # marks that provider local, since omp's list omits whatever is disabled.
            entry, made_providers = self._scoped(
                "disabledProviders", "providers", paths
            )
            before = [str(provider) for provider in entry.get("providers") or []]
            wanted = sorted((set(before) | listed) - set(local))
            plan.refused = [provider for provider in wanted if provider not in before]
            plan.admitted = [provider for provider in before if provider not in wanted]
            if before != wanted:
                entry["providers"] = wanted

            plan.created = made_models and made_providers
            plans.append(plan)
        return plans

    def files(self) -> list[Path]:
        return [self.path, self.path.with_name("config.yml")]

    def current(self, provider_id: str) -> dict[str, dict[str, Any]] | None:
        block = self.data.get("providers", {}).get(provider_id)
        if block is None:
            return None
        return {entry["id"]: _plain(entry) for entry in block.get("models") or []}

    def entry(self, model: Resolved) -> dict[str, Any]:
        entry: dict[str, Any] = {"id": model.id, "name": model.name}
        if model.context is not None:
            entry["contextWindow"] = model.context
        if model.max_output is not None:
            entry["maxTokens"] = model.max_output
        entry["reasoning"] = model.reasoning
        entry["input"] = ["text", "image"] if model.vision else ["text"]
        return entry

    def stage(
        self, provider_id: str, provider: Provider, entries: dict[str, dict[str, Any]]
    ) -> None:
        providers = self.data.setdefault("providers", {})
        if provider_id not in providers:
            block: dict[str, Any] = {
                "baseUrl": v1_url(provider),
                "api": "openai-completions",
            }
            # omp resolves `!command` itself and reads a bare word as the name of an
            # environment variable, so `$NAME` is written without its sigil.
            if provider.api_key:
                named = _ENV_REFERENCE.fullmatch(provider.api_key)
                block["apiKey"] = named.group(1) if named else provider.api_key
            else:
                block["auth"] = "none"
            providers[provider_id] = block
        providers[provider_id]["models"] = list(entries.values())

    def _roles(self) -> dict[str, Any]:
        roles = (self.settings or {}).get("modelRoles")
        return roles if isinstance(roles, dict) else {}

    def references(self) -> list[Reference]:
        found = []
        for role, value in self._roles().items():
            if not isinstance(value, str) or "/" not in value:
                continue
            provider_id, model_id = value.split("/", 1)
            head, _, tail = model_id.rpartition(":")
            level = tail if head and tail in _LEVELS else ""
            where = f"`modelRoles.{role}` in {self.settings_path}"
            found.append(
                Reference(
                    where, provider_id, head if level else model_id, (role, level)
                )
            )
        return found

    def repoint(self, reference: Reference, provider_id: str, model_id: str) -> None:
        role, level = reference.key
        value = f"{provider_id}/{model_id}" + (f":{level}" if level else "")
        self.settings["modelRoles"][role] = value
        self.settings_edited = True

    def drop(self, reference: Reference) -> None:
        role, _ = reference.key
        roles = self.settings["modelRoles"]
        del roles[role]
        if not roles:
            del self.settings["modelRoles"]
        self.settings_edited = True

    def pending(self, models_changed: bool) -> list[tuple[Path, str]]:
        files = [(self.path, self.text())] if models_changed else []
        if self.settings_edited:
            files.append((self.settings_path, _dump(self.settings)))
        return files

    def text(self) -> str:
        return _dump(self.data)
