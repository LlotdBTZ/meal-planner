"""Plain-text grocery list for pasting into iPhone Notes (design §6.6).

One "- item" line per item, grouped under plain section-name lines, in store-section
order, with a blank line between sections. Items ticked as "already have it" are
left out; empty sections are dropped.
Once a meal has a day, the week's plan ("Mon: Tacos") goes above the list (but not on
its own: with everything ticked there's nothing to copy).
In Notes: paste, select all, tap the checklist button.
"""

from __future__ import annotations

from collections.abc import Iterable

from app.grocery import ListLine
from app.recipes import DAYS, SECTIONS


def plan_text(meals: Iterable[tuple[str, int | None]]) -> str:
    """The week's plan from (meal name, day) pairs: one line per day, Monday first, then
    meals with no day yet. Empty until at least one meal has a day."""
    by_day: dict[int | None, list[str]] = {}
    for name, day in meals:
        by_day.setdefault(day, []).append(name)
    if not any(day is not None for day in by_day):
        return ""
    out = [
        f"{DAYS[day][:3]}: {', '.join(by_day[day])}"
        for day in sorted(d for d in by_day if d is not None)
    ]
    if None in by_day:
        out.append(f"No day: {', '.join(by_day[None])}")
    return "\n".join(out)


def to_notes_text(
    lines: Iterable[ListLine], checked: set[str] | None = None, plan: str = ""
) -> str:
    checked = checked or set()
    by_section: dict[str, list[str]] = {s: [] for s in SECTIONS}
    for line in lines:
        if line.key in checked:
            continue
        section = line.section if line.section in by_section else "Other"
        by_section[section].append(line.text)

    blocks = [
        "\n".join([section, *(f"- {text}" for text in texts)])
        for section, texts in by_section.items()
        if texts
    ]
    if not blocks:
        return ""  # nothing to buy: nothing to copy, not the plan alone
    return "\n\n".join(part for part in (plan, *blocks) if part)
