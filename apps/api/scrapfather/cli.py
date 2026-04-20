"""CLI shortcut: run the whole crew from the terminal without the web UI.

    uv run python -m scrapfather.cli research "history of the espresso machine"
    uv run python -m scrapfather.cli vacuum --days 30
"""

from __future__ import annotations

import sys

import typer
from rich.console import Console
from rich.markdown import Markdown

from scrapfather.config import get_settings
from scrapfather.crew.crew import run_crew
from scrapfather.db import repo

app = typer.Typer(help="ScrapFather CLI", add_completion=False)
console = Console()


@app.command()
def research(
    topic: str = typer.Argument(..., help="The topic to research."),
    max_sources: int = typer.Option(10, help="Override MAX_SOURCES_PER_JOB for this run."),
) -> None:
    """Run a full research job and print the resulting Markdown."""
    s = get_settings()
    s.max_sources_per_job = max_sources
    repo.init_db()

    job_id = repo.create_job(topic)
    console.print(f"[bold gold1]The Don[/] has given you job [cyan]{job_id}[/].\n")

    def emit(kind: str, agent: str, payload: dict) -> None:
        repo.append_event(job_id, agent, kind, payload)
        color = {
            "consigliere": "bright_blue",
            "soldato": "red",
            "ghostwriter": "magenta",
            "system": "yellow",
        }.get(agent, "white")
        if kind == "status":
            console.print(f"[{color}][{agent}][/] {payload.get('msg', '')}")
        elif kind == "tool_call":
            console.print(
                f"[{color}][{agent}][/] -> {payload.get('tool')}({payload.get('query') or payload.get('url') or ''})"
            )
        elif kind == "tool_result":
            console.print(f"[{color}][{agent}][/] <- {payload}")
        else:
            console.print(f"[{color}][{agent}][/] {kind}")

    try:
        result = run_crew(job_id=job_id, topic=topic, emit=emit)
    except Exception as exc:  # noqa: BLE001
        console.print(f"[bold red]Crew failed:[/] {exc}")
        sys.exit(1)

    console.rule("[bold gold1]Dossier")
    console.print(Markdown(result.markdown))


@app.command()
def vacuum(days: int = typer.Option(30, help="Delete jobs older than this many days.")) -> None:
    """Purge old jobs, their sources, chunks, events, and raw files."""
    repo.init_db()
    n = repo.vacuum_old_jobs(days)
    console.print(f"Deleted [bold]{n}[/] jobs older than {days} days.")


if __name__ == "__main__":
    app()
