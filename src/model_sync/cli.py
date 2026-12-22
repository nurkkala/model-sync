"""The `model-sync` command: `status`, `diff`, `apply`, and `show`."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.markup import escape
from rich.syntax import Syntax

from model_sync.consumers import CONSUMERS, Consumer
from model_sync.index import ConfigError, Index, config_path, load_index, state_dir
from model_sync.plan import ABSENT, ConsumerPlan, Stale, plan_consumer
from model_sync.probes import PROBES, ProbeResult, run_probe
from model_sync.resolve import resolve
from model_sync.version import report

app = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    help="Probe model providers and write what they serve into each consumer's configuration.",
)
out = Console(highlight=False, soft_wrap=True)
err = Console(stderr=True, highlight=False)

ConfigOption = Annotated[
    Path | None,
    typer.Option("--config", help="The provider index to read instead of the default."),
]
ConsumerArgument = Annotated[
    list[str] | None,
    typer.Argument(
        help="Consumers to act on; every consumer in the index when omitted."
    ),
]


def _version(show: bool) -> None:
    if show:
        for line in report():
            typer.echo(line)
        raise typer.Exit()


@app.callback()
def main(
    _: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_version,
            is_eager=True,
            help="Print the version and the code behind it, and exit.",
        ),
    ] = False,
) -> None:
    pass


def _fail(message: str) -> typer.Exit:
    err.print(f"[red]error:[/red] {escape(message)}")
    return typer.Exit(2)


def _load(config: Path | None) -> Index:
    try:
        index = load_index(config or config_path())
    except ConfigError as error:
        raise _fail(str(error)) from None
    for provider_id, provider in index.providers.items():
        if provider.kind not in PROBES:
            raise _fail(
                f"providers.{provider_id}.kind: no probe named {provider.kind!r}; "
                f"known kinds are {', '.join(sorted(PROBES))}"
            )
    for name, consumer in index.consumers.items():
        if consumer.kind not in CONSUMERS:
            raise _fail(
                f"consumers.{name}.kind: no consumer named {consumer.kind!r}; "
                f"known kinds are {', '.join(sorted(CONSUMERS))}"
            )
    return index


def _probe_all(index: Index, only: set[str] | None = None) -> dict[str, ProbeResult]:
    results = {}
    for provider_id, provider in index.providers.items():
        if only is None or provider_id in only:
            with err.status(f"asking {provider_id}"):
                results[provider_id] = run_probe(provider)
    return results


def _chosen(index: Index, names: list[str] | None) -> list[str]:
    for name in names or []:
        if name not in index.consumers:
            raise _fail(
                f"no consumer named {name!r}; the index has {', '.join(index.consumers) or 'none'}"
            )
    chosen = names or list(index.consumers)
    if not chosen:
        raise _fail("the index lists no consumers")
    return chosen


def _plans(index: Index, names: list[str] | None) -> list[ConsumerPlan]:
    chosen = _chosen(index, names)
    needed = set()
    for name in chosen:
        listed = index.consumers[name].providers
        needed |= set(
            listed
            if listed is not None
            else [provider_id for provider_id, p in index.providers.items() if p.sync]
        )
    probes = _probe_all(index, needed)
    return [plan_consumer(name, index, probes) for name in chosen]


def _show(value: Any) -> str:
    return "(absent)" if value is ABSENT else json.dumps(value, ensure_ascii=False)


def _print_plan(plan: ConsumerPlan) -> None:
    out.print(f"[bold]{escape(plan.name)}[/bold]  {escape(str(plan.path))}")
    if plan.error:
        out.print(f"  [red]skipped:[/red] {escape(plan.error)}")
        return
    for step in plan.providers:
        if not step.reachable:
            out.print(
                f"  [bold]{escape(step.provider_id)}[/bold]  [yellow]unreachable[/yellow] "
                f"({escape(step.reason or 'no reason given')}); "
                f"{step.kept} {'entry' if step.kept == 1 else 'entries'} left as they are"
            )
            continue
        state = "" if step.has_changes else "  [dim]up to date[/dim]"
        new_block = "  [green]new provider block[/green]" if step.created else ""
        out.print(
            f"  [bold]{escape(step.provider_id)}[/bold]  {step.live} live{new_block}{state}"
        )
        for model_id in step.added:
            out.print(f"    [green]+ {escape(model_id)}[/green]")
        for model_id in step.removed:
            out.print(f"    [red]- {escape(model_id)}[/red]")
        for model_id, changes in step.changed.items():
            out.print(f"    [yellow]~ {escape(model_id)}[/yellow]")
            for key, old, new in changes:
                out.print(
                    f"        {escape(key)}: {escape(_show(old))} -> {escape(_show(new))}"
                )
    if plan.zone_error:
        out.print(f"  [red]zones left as they are:[/red] {escape(plan.zone_error)}")
    elif plan.zones is None and plan.zoned:
        out.print(
            f"  [dim]zones are not written to {escape(plan.kind)} consumers[/dim]"
        )
    for zone in plan.zones or []:
        state = "" if zone.has_changes else "  [dim]up to date[/dim]"
        new_zone = "  [green]new zone[/green]" if zone.created else ""
        count = "1 path" if zone.paths == 1 else f"{zone.paths} paths"
        out.print(f"  [bold]zone {escape(zone.name)}[/bold]  {count}{new_zone}{state}")
        for model in zone.allowed:
            out.print(f"    [green]+ offers {escape(model)}[/green]")
        for model in zone.disallowed:
            out.print(f"    [red]- offers {escape(model)}[/red]")
        for provider in zone.refused:
            out.print(f"    [green]+ refuses {escape(provider)}[/green]")
        for provider in zone.admitted:
            out.print(f"    [red]- refuses {escape(provider)}[/red]")
    for warning in plan.warnings:
        out.print(f"  [yellow]warning:[/yellow] {escape(warning)}")


@app.command()
def status(config: ConfigOption = None) -> None:
    """Ask every provider in the index what it serves, and show the answer."""
    index = _load(config)
    probes = _probe_all(index)
    for provider_id, provider in index.providers.items():
        result = probes[provider_id]
        title = f"[bold]{escape(provider_id)}[/bold]  {escape(provider.kind)}  {escape(provider.base_url)}"
        if provider.reach:
            title += f"  [cyan]{provider.reach}[/cyan]"
        if not provider.sync:
            title += "  [dim]status only[/dim]"
        if not result.reachable:
            out.print(
                f"{title}  [yellow]unreachable[/yellow] ({escape(result.error or '')})"
            )
            continue
        out.print(f"{title}  {len(result.models)} live")
        rows = [("model", "name", "context", "output", "sees", "tools", "reasons")]
        rows += [
            (
                model.id,
                model.name,
                "?" if model.context is None else str(model.context),
                "?" if model.max_output is None else str(model.max_output),
                "text, image" if model.vision else "text",
                "yes" if model.tools else "no",
                "yes" if model.reasoning else "no",
            )
            for model in resolve(provider, result.models)
        ]
        # Padded by hand: a rich table truncates a model id to fit a narrow terminal, and
        # the id is the one column that must be readable whole.
        widths = [
            max(len(row[column]) for row in rows) for column in range(len(rows[0]))
        ]
        for number, row in enumerate(rows if result.models else []):
            cells = [
                cell.rjust(width) if column in (2, 3) else cell.ljust(width)
                for column, (cell, width) in enumerate(zip(row, widths))
            ]
            line = escape("  " + "  ".join(cells).rstrip())
            out.print(f"[dim]{line}[/dim]" if number == 0 else line)
    _print_zones(index, probes)


def _print_zones(index: Index, probes: dict[str, ProbeResult]) -> None:
    """Each zone as the index states it: its paths, who it admits, and who is written it."""
    if not index.zones:
        return
    admitted, other = [], []
    for provider_id, provider in index.providers.items():
        if provider.reach == "local":
            result = probes[provider_id]
            count = f"{len(result.models)} live" if result.reachable else "unreachable"
            admitted.append(f"{provider_id} ({count})")
        else:
            other.append(f"{provider_id} ({provider.reach or 'no reach set'})")
    written, unwritten = [], []
    for name, consumer in index.consumers.items():
        writes = CONSUMERS[consumer.kind].stage_zones is not Consumer.stage_zones
        (written if writes else unwritten).append(name)
    for name, zone in index.zones.items():
        count = "1 path" if len(zone.paths) == 1 else f"{len(zone.paths)} paths"
        out.print(f"[bold]zone {escape(name)}[/bold]  {count}")
        for path in zone.paths:
            out.print(f"  {escape(str(path))}")
        rows = [
            ("admits", ", ".join(admitted) or "no provider: none is marked local"),
            ("refuses", ", ".join([*other, "every other provider the agent lists"])),
            ("written to", ", ".join(written) or "no consumer"),
        ]
        if unwritten:
            rows.append(("not written to", ", ".join(unwritten)))
        for label, value in rows:
            out.print(f"  [dim]{label:<14}[/dim]  {escape(value)}")


@app.command()
def diff(
    consumers: ConsumerArgument = None,
    config: ConfigOption = None,
    exit_code: Annotated[
        bool, typer.Option("--exit-code", help="Exit 1 when any consumer would change.")
    ] = False,
) -> None:
    """Show what `apply` would change in each consumer's file, writing nothing."""
    plans = _plans(_load(config), consumers)
    for plan in plans:
        _print_plan(plan)
    if any(plan.error for plan in plans):
        raise typer.Exit(2)
    if exit_code and any(plan.has_changes for plan in plans):
        raise typer.Exit(1)


def _interactive() -> bool:
    """Whether someone is there to answer: `apply` asks nothing of a pipe or a script."""
    return sys.stdin.isatty()


def _ask(plan: ConsumerPlan, stale: Stale) -> bool:
    """Ask what to do with one stale setting, and stage the answer.

    False when input ended at the question: that answers "leave" here and for every
    question after it, so the model lists are still written. Ctrl-C stops the run.
    """
    reference = stale.reference
    out.print(
        f"  [bold]{escape(reference.where)}[/bold] names "
        f"{escape(reference.provider_id)}/{escape(reference.model_id)}. Replace it with:"
    )
    for number, (provider_id, model_id) in enumerate(plan.live, start=1):
        out.print(f"    {number:>2}  {escape(provider_id)}/{escape(model_id)}")
    out.print("     r  remove the setting")
    out.print("     l  leave it as it is")
    while True:
        out.print("  choice \\[l]: ", end="")
        try:
            answer = input().strip().lower() or "l"
        except EOFError:
            out.print()
            out.print(
                "  [dim]input ended; every remaining setting is left as it is[/dim]"
            )
            return False
        if answer == "l":
            return True
        if answer == "r":
            plan.consumer.drop(reference)
            out.print(f"  [red]removed[/red] {escape(reference.where)}")
            return True
        if answer.isdigit() and 1 <= int(answer) <= len(plan.live):
            provider_id, model_id = plan.live[int(answer) - 1]
            plan.consumer.repoint(reference, provider_id, model_id)
            out.print(
                f"  [green]repointed[/green] {escape(reference.where)} "
                f"to {escape(provider_id)}/{escape(model_id)}"
            )
            return True
        out.print(f"  [yellow]no such choice:[/yellow] {escape(answer)}")


@app.command()
def apply(consumers: ConsumerArgument = None, config: ConfigOption = None) -> None:
    """Write the live model lists into each consumer's file, keeping a backup of each.

    On a terminal, also ask what to do with each setting that names a model no longer
    served, unless the index has a table for that model.
    """
    plans = _plans(_load(config), consumers)
    backups = state_dir() / "backups"
    asking = _interactive()
    for plan in plans:
        _print_plan(plan)
        if plan.error:
            continue
        for stale in plan.stale:
            if asking and not stale.expected:
                asking = _ask(plan, stale)
        for path, text in plan.consumer.pending(plan.models_changed):
            backup = plan.consumer.write(path, text, backups)
            kept = f"; the previous file is {backup}" if backup else ""
            out.print(f"  [green]wrote[/green] {escape(str(path))}{escape(kept)}")
    if any(plan.error for plan in plans):
        raise typer.Exit(2)


# A key whose name ends in one of these holds a secret or the command that fetches one.
# `maxTokens` ends in none of them.
_SECRET = r"[\w-]*(?:api[_-]?key|secret|password|token|authorization)"
_QUOTED_SECRET = re.compile(rf'("{_SECRET}"\s*:\s*)"(?:[^"\\]|\\.)*"', re.IGNORECASE)
_BARE_SECRET = re.compile(
    rf"^(\s*(?:-\s+)?{_SECRET}\s*:[ \t]+)\S.*$", re.IGNORECASE | re.MULTILINE
)


def redact(text: str) -> str:
    """`text` with the value of every key-holding member replaced, in JSON or YAML."""
    text = _QUOTED_SECRET.sub(r'\1"<redacted>"', text)
    return _BARE_SECRET.sub(r"\1<redacted>", text)


@app.command()
def show(
    consumers: ConsumerArgument = None,
    config: ConfigOption = None,
    color: Annotated[
        bool | None,
        typer.Option(
            "--color/--no-color",
            help="Color the text even through a pipe, or never; on a terminal by default.",
        ),
    ] = None,
    pager: Annotated[
        bool,
        typer.Option(
            "--pager/--no-pager", help="On a terminal, page the text through $PAGER."
        ),
    ] = True,
) -> None:
    """Print each consumer's files as they are now, with every key redacted.

    Asks no provider and writes nothing.
    """
    index = _load(config)
    chosen = _chosen(index, consumers)
    screen = (
        out
        if color is None
        else Console(highlight=False, soft_wrap=True, force_terminal=color)
    )
    # A pager is started only for someone who is there to page: a pipe gets the text.
    if pager and screen.is_terminal and sys.stdout.isatty():
        with screen.pager(styles=True):
            _show_files(screen, index, chosen)
    else:
        _show_files(screen, index, chosen)


def _show_files(screen: Console, index: Index, chosen: list[str]) -> None:
    for name in chosen:
        consumer = CONSUMERS[index.consumers[name].kind](name, index.consumers[name])
        files = consumer.files()
        count = "1 file" if len(files) == 1 else f"{len(files)} files"
        screen.rule(
            f"[bold cyan]{escape(name)}[/bold cyan]  [dim]{count}[/dim]",
            align="left",
            characters="━",
            style="cyan",
        )
        screen.print()
        for path in files:
            screen.print(f"[bold]{escape(name)}[/bold]  {escape(str(path))}")
            try:
                text = redact(path.read_text())
            except FileNotFoundError:
                screen.print("  [dim]no such file[/dim]")
            except (OSError, UnicodeDecodeError) as error:
                screen.print(f"  [red]unreadable:[/red] {escape(str(error))}")
            else:
                if screen.is_terminal:
                    lexer = "yaml" if path.suffix in (".yml", ".yaml") else "json"
                    screen.print(
                        Syntax(
                            text, lexer, theme="ansi_dark", background_color="default"
                        )
                    )
                else:
                    screen.print(escape(text), end="" if text.endswith("\n") else "\n")
            screen.print()
