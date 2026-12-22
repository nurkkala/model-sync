"""The omp consumer, end to end, through the command."""

from __future__ import annotations

from pathlib import Path

import pytest
from ruamel.yaml import YAML
from typer.testing import CliRunner

from model_sync import cli
from model_sync.consumers import omp as omp_module

runner = CliRunner()

MODELS = """\
# the owner's opening comment
providers:
  local:
    baseUrl: http://local.test/v1
    api: openai-responses
    auth: none
    discovery:
      type: ollama   # omp asks too
    models:
    - id: big:7b
      name: old name
    - id: gone:1b
      name: Gone
  untouched:
    models:
    - id: mine
"""

CONFIG = """\
theme:
    dark: titanium
modelRoles:
    default: local/gone:1b
    slow: local/gone:1b:high
    plan: local/big:7b:high
    smol: elsewhere/any
    tiny: "@smol"
"""


def load(path: Path):
    return YAML(typ="safe").load(path.read_text())


@pytest.fixture
def omp(root: Path) -> Path:
    folder = root / "omp"
    folder.mkdir()
    (folder / "models.yml").write_text(MODELS)
    (folder / "config.yml").write_text(CONFIG)
    with (root / "index.toml").open("a") as index:
        index.write(
            f'\n[consumers.omp]\nkind = "omp"\npath = "{folder}/models.yml"\n'
            'providers = ["local"]\n'
        )
    return folder


@pytest.fixture
def run(omp, probes, monkeypatch):
    monkeypatch.setattr(cli, "run_probe", lambda provider: probes["local"])

    def invoke(*arguments: str, keys: str | None = None):
        if keys is not None:
            monkeypatch.setattr(cli, "_interactive", lambda: True)
        return runner.invoke(cli.app, [*arguments, "omp"], input=keys)

    return invoke


def test_apply_replaces_the_list_and_keeps_everything_else(run, omp):
    result = run("apply")
    assert result.exit_code == 0, result.output
    text = (omp / "models.yml").read_text()
    assert "# the owner's opening comment" in text
    assert "# omp asks too" in text
    data = load(omp / "models.yml")
    local = data["providers"]["local"]
    assert list(local) == ["baseUrl", "api", "auth", "discovery", "models"]
    assert local["api"] == "openai-responses"
    assert local["models"] == [
        {
            "id": "big:7b",
            "name": "Big 7B",
            "contextWindow": 8192,
            "maxTokens": 2000,
            "reasoning": True,
            "input": ["text", "image"],
        },
        {
            "id": "new:3b",
            "name": "new 3b",
            "contextWindow": 4096,
            "maxTokens": 1000,
            "reasoning": False,
            "input": ["text"],
        },
    ]
    assert data["providers"]["untouched"] == {"models": [{"id": "mine"}]}
    assert (omp / "config.yml").read_text() == CONFIG


def test_apply_twice_changes_nothing_the_second_time(run, omp):
    run("apply")
    written = (omp / "models.yml").read_text()
    result = run("diff", "--exit-code")
    assert result.exit_code == 0, result.output
    assert (omp / "models.yml").read_text() == written


def test_a_missing_file_gets_a_block_with_the_key_as_omp_reads_it(run, omp, root):
    (omp / "models.yml").unlink()
    index = root / "index.toml"
    index.write_text(
        index.read_text().replace(
            'base_url = "http://local.test"',
            'base_url = "http://local.test"\napi_key = "${LOCAL_KEY}"',
        )
    )
    assert run("apply").exit_code == 0
    local = load(omp / "models.yml")["providers"]["local"]
    assert (local["baseUrl"], local["api"], local["apiKey"]) == (
        "http://local.test/v1",
        "openai-completions",
        "LOCAL_KEY",
    )
    assert "auth" not in local


def test_a_keyless_provider_is_created_with_no_auth(run, omp):
    (omp / "models.yml").unlink()
    assert run("apply").exit_code == 0
    local = load(omp / "models.yml")["providers"]["local"]
    assert local["auth"] == "none"
    assert "apiKey" not in local


def test_stale_roles_are_reported_and_a_thinking_level_is_no_part_of_the_id(run):
    result = run("diff")
    assert "`modelRoles.default`" in result.output
    assert "`modelRoles.slow`" in result.output
    assert "names local/gone:1b," in result.output
    assert "modelRoles.plan" not in result.output
    assert "modelRoles.smol" not in result.output
    assert "modelRoles.tiny" not in result.output


def test_a_role_is_repointed_keeping_its_level_and_another_removed(run, omp, root):
    result = run("apply", keys="1\nr\n")
    assert result.exit_code == 0, result.output
    config = load(omp / "config.yml")
    assert config["theme"] == {"dark": "titanium"}
    assert config["modelRoles"] == {
        "default": "local/big:7b",
        "plan": "local/big:7b:high",
        "smol": "elsewhere/any",
        "tiny": "@smol",
    }
    backups = root / "state" / "backups" / "omp"
    assert sorted(path.name.split("-", 2)[2] for path in backups.iterdir()) == [
        "config.yml",
        "models.yml",
    ]


def test_roles_are_untouched_when_the_answer_is_leave(run, omp):
    assert run("apply", keys="l\nl\n").exit_code == 0
    assert (omp / "config.yml").read_text() == CONFIG


def test_an_unreadable_file_is_reported_and_not_written(run, omp):
    (omp / "models.yml").write_text("providers: [not, a, mapping]\n")
    result = run("apply")
    assert "expected a mapping" in result.output
    assert (omp / "models.yml").read_text() == "providers: [not, a, mapping]\n"


# --- zones: directories that admit local providers alone (TODO-012-omp-zones)

ZONED = """\
composer:
    shape: box
disabledProviders:
    - paths:
        - /work/a
        - /work/b
      providers:
        - cloudco
    - elsewhere-off
enabledModels:
    - paths:
        - /work/b
        - /work/a
      models:
        - local/gone:1b
        - gateway/remote-a
        - cloudco/big
    - paths:
        - /other
      models:
        - cloudco/big
modelRoles:
    default: local/big:7b
"""


@pytest.fixture
def zoned(omp, root, monkeypatch):
    """A zone over two paths, `local` marked local, and omp listing three providers."""
    (omp / "config.yml").write_text(ZONED)
    index = root / "index.toml"
    index.write_text(
        index.read_text().replace(
            'base_url = "http://local.test"',
            'base_url = "http://local.test"\nreach = "local"',
        )
        + '\n[zones.work]\npaths = ["/work/a", "/work/b"]\n'
    )
    monkeypatch.setattr(
        omp_module, "listed_providers", lambda: {"local", "cloudco", "newcloud"}
    )
    return omp


def test_a_zone_offers_the_live_local_models_and_refuses_every_other_provider(
    run, zoned
):
    result = run("apply")
    assert result.exit_code == 0, result.output
    assert "zone work  2 paths" in result.output
    assert "+ offers local/big:7b" in result.output
    assert "- offers cloudco/big" in result.output
    assert "+ refuses newcloud" in result.output
    config = load(zoned / "config.yml")
    assert config["enabledModels"] == [
        {"paths": ["/work/b", "/work/a"], "models": ["local/big:7b", "local/new:3b"]},
        {"paths": ["/other"], "models": ["cloudco/big"]},
    ]
    assert config["disabledProviders"] == [
        {"paths": ["/work/a", "/work/b"], "providers": ["cloudco", "newcloud"]},
        "elsewhere-off",
    ]
    assert config["composer"] == {"shape": "box"}
    assert config["modelRoles"] == {"default": "local/big:7b"}
    assert run("diff", "--exit-code").exit_code == 0


def test_a_refused_provider_stays_refused_when_omp_no_longer_lists_it(
    run, zoned, monkeypatch
):
    monkeypatch.setattr(omp_module, "listed_providers", lambda: {"local"})
    assert run("apply").exit_code == 0
    refused = load(zoned / "config.yml")["disabledProviders"][0]["providers"]
    assert refused == ["cloudco"]


def test_a_provider_the_index_marks_local_leaves_the_refused_list(run, zoned, root):
    config = zoned / "config.yml"
    config.write_text(ZONED.replace("- cloudco\n", "- cloudco\n        - local\n"))
    result = run("apply")
    assert "- refuses local" in result.output
    assert load(config)["disabledProviders"][0]["providers"] == ["cloudco", "newcloud"]


def test_a_zone_is_left_alone_when_omp_cannot_be_asked(run, zoned, monkeypatch):
    def fail():
        raise omp_module.ConsumerError("omp could not be asked for its providers: x")

    monkeypatch.setattr(omp_module, "listed_providers", fail)
    result = run("apply")
    assert "zones left as they are" in result.output
    assert (zoned / "config.yml").read_text() == ZONED
    assert "new:3b" in (zoned / "models.yml").read_text()


def test_an_unreachable_local_provider_keeps_what_its_zone_offers(
    run, zoned, monkeypatch
):
    from model_sync.probes import ProbeResult

    monkeypatch.setattr(cli, "run_probe", lambda provider: ProbeResult(None, "down"))
    assert run("apply").exit_code == 0
    models = load(zoned / "config.yml")["enabledModels"][0]["models"]
    assert models == ["local/gone:1b"]


def test_a_zone_with_no_entry_gets_both_and_a_missing_config_is_created(run, zoned):
    (zoned / "config.yml").unlink()
    result = run("apply")
    assert "new zone" in result.output
    config = load(zoned / "config.yml")
    assert config == {
        "enabledModels": [
            {
                "paths": ["/work/a", "/work/b"],
                "models": ["local/big:7b", "local/new:3b"],
            }
        ],
        "disabledProviders": [
            {"paths": ["/work/a", "/work/b"], "providers": ["cloudco", "newcloud"]}
        ],
    }


def test_a_zone_change_alone_writes_config_and_not_the_model_file(run, zoned, root):
    run("apply")
    config = zoned / "config.yml"
    config.write_text(config.read_text().replace("- newcloud\n", ""))
    before = (zoned / "models.yml").stat().st_mtime_ns
    result = run("apply")
    assert "wrote" in result.output
    assert "models.yml" not in result.output.split("wrote", 1)[1]
    assert (zoned / "models.yml").stat().st_mtime_ns == before
    assert "newcloud" in config.read_text()


def test_other_consumers_say_that_zones_are_not_written_to_them(
    zoned, probes, monkeypatch
):
    monkeypatch.setattr(cli, "run_probe", lambda provider: probes["local"])
    result = runner.invoke(cli.app, ["diff", "pi"])
    assert "zones are not written to pi consumers" in result.output


def test_status_reports_reach_and_each_zone_as_the_index_states_it(
    zoned, probes, monkeypatch
):
    monkeypatch.setattr(
        cli,
        "run_probe",
        lambda provider: probes["local" if "local" in provider.base_url else "gateway"],
    )
    result = runner.invoke(cli.app, ["status"])
    assert result.exit_code == 0, result.output
    lines = [" ".join(line.split()) for line in result.output.splitlines()]
    assert "local ollama http://local.test local 2 live" in lines
    assert "zone work 2 paths" in lines
    assert "/work/a" in lines
    assert "admits local (2 live)" in lines
    assert (
        "refuses gateway (no reach set), every other provider the agent lists" in lines
    )
    assert "written to omp" in lines
    assert "not written to pi, opencode" in lines
