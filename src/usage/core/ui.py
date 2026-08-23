"""Terminal output.

Every stage answers three questions without being asked: what did it do, what
went wrong, and what to run next. All printing goes through here so those
answers look the same everywhere.

The rule that matters: nothing is dropped silently. Anything skipped or excluded
is shown with its reason, and a count that is suspicious - zero repos found, zero
symbols resolved - carries a note next to it rather than sitting there looking
like a normal result.
"""
from __future__ import annotations

import shutil
import sys

WIDTH = 62
_LABEL = 26


def _out(text: str = "") -> None:
    print(text, flush=True)


def header(stage: str, subject: str, aside: str = "") -> None:
    _out()
    line = f"{stage} · {subject}"
    if aside:
        pad = max(1, WIDTH - len(line) - len(aside))
        line += " " * pad + aside
    _out(line)


def row(label: str, value, note: str = "") -> None:
    """One line of a summary: label, dotted leader, number, optional reason."""
    value = str(value)
    # label + dots is a fixed width, so every value lands in the same column
    dots = "." * max(1, _LABEL - len(label))
    line = f"  {label} {dots} {value:>5}"
    if note:
        line += f"   {note}"
    _out(line)


def rule() -> None:
    _out("  " + "─" * (WIDTH - 14))


def percent(n: int, total: int) -> str:
    return f"{round(100 * n / total)}%" if total else "-"


def progress(i: int, total: int, subject: str, detail: str = "") -> None:
    """Live per-item line, rewritten in place when the terminal allows it.

    Piped output (a log file, CI) gets one line per item instead, because a
    carriage-return progress bar in a log file is unreadable.
    """
    counter = f"[{i:>{len(str(total))}}/{total}]"
    interactive = sys.stdout.isatty()
    if interactive:
        cols = shutil.get_terminal_size((100, 24)).columns
        line = f"  {counter} {subject}"
        if detail:
            line += f"  {detail}"
        print(f"\r{line[:cols - 1]:<{cols - 1}}", end="", flush=True)
        if i == total:
            print(f"\r{' ' * (cols - 1)}\r", end="", flush=True)
    elif i == total or i % 20 == 0:
        _out(f"  {counter} {subject}  {detail}".rstrip())


def note(text: str) -> None:
    _out(f"  {text}")


def warn(text: str) -> None:
    _out(f"  ! {text}")


def nothing_found(what: str, fix: str) -> None:
    """A zero that should not be zero. Loud, and says what to do about it."""
    _out()
    _out(f"  ! no {what}.")
    _out(f"    {fix}")


def next_step(command: str, wrote: str = "") -> None:
    _out()
    if wrote:
        _out(f"  → {wrote}      next: {command}")
    else:
        _out(f"  → next: {command}")
    _out()


def done(message: str) -> None:
    _out()
    _out(f"  {message}")
    _out()
