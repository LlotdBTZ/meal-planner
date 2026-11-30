"""Shared Jinja2 templates (autoescape on) and display filters."""

from __future__ import annotations

import hashlib
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit

from fastapi.templating import Jinja2Templates

from app.grocery import format_quantity
from app.recipes import SECTIONS, Ingredient, Recipe

TEMPLATES_DIR = Path(__file__).parent / "templates"
STATIC_DIR = Path(__file__).parent / "static"

templates = Jinja2Templates(directory=TEMPLATES_DIR)


@cache
def static_url(name: str) -> str:
    """'/static/style.css?v=3f9a…': the file's content hash makes a new URL whenever
    the file changes, so a browser never reuses an old release's copy. Files don't
    change while the app runs (a deploy restarts it), so the hash is computed once."""
    digest = hashlib.sha256((STATIC_DIR / name).read_bytes()).hexdigest()[:12]
    return f"/static/{name}?v={digest}"


_EXACT_FRACTIONS = (0.0, 0.125, 0.25, 1 / 3, 0.5, 2 / 3, 0.75)


def _is_nice_fraction(value: float) -> bool:
    frac = value % 1
    return any(abs(frac - f) < 1e-6 for f in _EXACT_FRACTIONS)


def qty_input(value: float | None) -> str:
    """A quantity for an editable field: "1½" when exact, else a plain decimal."""
    if value is None:
        return ""
    if _is_nice_fraction(value):
        return format_quantity(value)
    return f"{value:g}"


def scaled_quantity(value: float, factor: float) -> str:
    """`value` × `factor` for display: "1½" when exact, else at most 2 decimals."""
    scaled = value * factor
    if _is_nice_fraction(scaled):
        return format_quantity(scaled)
    return f"{round(scaled, 2):g}"


def ingredient_line(ing: Ingredient) -> str:
    """'2 lb beef chuck, cubed' for the recipe view."""
    parts = [qty_input(ing.quantity), ing.unit or "", ing.item]
    text = " ".join(p for p in parts if p)
    return f"{text}, {ing.note}" if ing.note else text


def ingredient_amount(ing: Ingredient, factor: float = 1) -> str:
    """'2 lb' for the amount column of the recipe view, scaled by `factor`; '' when unstated."""
    qty = scaled_quantity(ing.quantity, factor) if ing.quantity is not None else ""
    return " ".join(p for p in (qty, ing.unit or "") if p)


_PLATFORM_NAMES = {"tiktok": "TikTok", "instagram": "Instagram", "youtube": "YouTube"}


def source_label(recipe: Recipe) -> str:
    """Where a recipe came from: 'TikTok', or a site's host like 'seriouseats.com'."""
    if not recipe.source_url:
        return ""
    if recipe.platform in _PLATFORM_NAMES:
        return _PLATFORM_NAMES[recipe.platform]
    host = (urlsplit(recipe.source_url).hostname or "").lower()
    return host.removeprefix("www.")


templates.env.filters["qty_input"] = qty_input
templates.env.filters["ingredient_line"] = ingredient_line
templates.env.filters["ingredient_amount"] = ingredient_amount
templates.env.filters["source_label"] = source_label
templates.env.filters["scaled_quantity"] = scaled_quantity
templates.env.globals["SECTIONS"] = SECTIONS
templates.env.globals["static_url"] = static_url
