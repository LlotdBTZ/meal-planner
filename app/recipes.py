"""Recipes, ingredients, this week's meals, and grocery-list ticks."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from app.db import transaction

DAYS: tuple[str, ...] = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)

SECTIONS: tuple[str, ...] = (
    "Produce",
    "Meat & Seafood",
    "Dairy & Eggs",
    "Bakery",
    "Pantry",
    "Spices",
    "Frozen",
    "Other",
)


@dataclass
class Ingredient:
    item: str
    quantity: float | None = None
    unit: str | None = None
    note: str | None = None
    section: str = "Other"
    raw_text: str | None = None
    id: int | None = None
    position: int = 0


@dataclass
class Recipe:
    name: str
    ingredients: list[Ingredient] = field(default_factory=list)
    servings: int | None = None
    source_url: str | None = None
    platform: str | None = None
    thumbnail_path: str | None = None
    notes: str | None = None
    steps: list[str] | None = None
    id: int | None = None
    created_at: str | None = None
    updated_at: str | None = None


@dataclass
class RecipeSummary:
    id: int
    name: str
    thumbnail_path: str | None
    in_week: bool
    created_at: str
    servings: int | None = None
    ingredient_count: int = 0


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def _clean_section(section: str | None) -> str:
    return section if section in SECTIONS else "Other"


def _recipe_values(recipe: Recipe) -> dict:
    name = (recipe.name or "").strip()
    if not name:
        raise ValueError("Recipe name is required")
    return {
        "name": name,
        "servings": recipe.servings,
        "source_url": recipe.source_url,
        "platform": recipe.platform,
        "thumbnail_path": recipe.thumbnail_path,
        "notes": recipe.notes,
        "steps": json.dumps(recipe.steps) if recipe.steps is not None else None,
    }


def _insert_ingredients(
    conn: sqlite3.Connection, recipe_id: int, ingredients: list[Ingredient]
) -> None:
    conn.executemany(
        """INSERT INTO ingredients
           (recipe_id, position, quantity, unit, item, note, section, raw_text)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            (
                recipe_id,
                pos,
                ing.quantity,
                ing.unit,
                ing.item.strip(),
                ing.note,
                _clean_section(ing.section),
                ing.raw_text,
            )
            for pos, ing in enumerate(ingredients)
        ],
    )


def create_recipe(conn: sqlite3.Connection, recipe: Recipe) -> int:
    values = _recipe_values(recipe)
    now = _now()
    with transaction(conn):
        cur = conn.execute(
            """INSERT INTO recipes
               (name, servings, source_url, platform, thumbnail_path, notes, steps,
                created_at, updated_at)
               VALUES (:name, :servings, :source_url, :platform, :thumbnail_path, :notes,
                       :steps, :now, :now)""",
            {**values, "now": now},
        )
        recipe_id = cur.lastrowid
        if recipe_id is None:  # never happens for a plain INSERT; keeps the type honest
            raise RuntimeError("SQLite did not return the new recipe's id")
        _insert_ingredients(conn, recipe_id, recipe.ingredients)
    return recipe_id


def _ingredients_for(conn: sqlite3.Connection, recipe_id: int) -> list[Ingredient]:
    rows = conn.execute(
        "SELECT * FROM ingredients WHERE recipe_id = ? ORDER BY position", (recipe_id,)
    )
    return [
        Ingredient(
            id=r["id"],
            position=r["position"],
            quantity=r["quantity"],
            unit=r["unit"],
            item=r["item"],
            note=r["note"],
            section=r["section"],
            raw_text=r["raw_text"],
        )
        for r in rows
    ]


def _row_to_recipe(conn: sqlite3.Connection, row: sqlite3.Row) -> Recipe:
    return Recipe(
        id=row["id"],
        name=row["name"],
        servings=row["servings"],
        source_url=row["source_url"],
        platform=row["platform"],
        thumbnail_path=row["thumbnail_path"],
        notes=row["notes"],
        steps=json.loads(row["steps"]) if row["steps"] is not None else None,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        ingredients=_ingredients_for(conn, row["id"]),
    )


def get_recipe(conn: sqlite3.Connection, recipe_id: int) -> Recipe | None:
    row = conn.execute("SELECT * FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
    return _row_to_recipe(conn, row) if row else None


def list_recipes(conn: sqlite3.Connection, search: str | None = None) -> list[RecipeSummary]:
    sql = """SELECT r.id, r.name, r.thumbnail_path, r.created_at, r.servings,
                    (w.recipe_id IS NOT NULL) AS in_week,
                    (SELECT COUNT(*) FROM ingredients i WHERE i.recipe_id = r.id)
                        AS ingredient_count
             FROM recipes r LEFT JOIN week_selection w ON w.recipe_id = r.id"""
    params: list = []
    if search and search.strip():
        escaped = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        sql += " WHERE r.name LIKE ? ESCAPE '\\'"
        params.append(f"%{escaped}%")
    sql += " ORDER BY r.created_at DESC, r.id DESC"
    return [
        RecipeSummary(
            id=r["id"],
            name=r["name"],
            thumbnail_path=r["thumbnail_path"],
            in_week=bool(r["in_week"]),
            created_at=r["created_at"],
            servings=r["servings"],
            ingredient_count=r["ingredient_count"],
        )
        for r in conn.execute(sql, params)
    ]


def update_recipe(conn: sqlite3.Connection, recipe_id: int, recipe: Recipe) -> bool:
    values = _recipe_values(recipe)
    with transaction(conn):
        cur = conn.execute(
            """UPDATE recipes SET name = :name, servings = :servings,
                   source_url = :source_url, platform = :platform,
                   thumbnail_path = :thumbnail_path, notes = :notes, steps = :steps,
                   updated_at = :now
               WHERE id = :id""",
            {**values, "now": _now(), "id": recipe_id},
        )
        if cur.rowcount == 0:
            return False
        conn.execute("DELETE FROM ingredients WHERE recipe_id = ?", (recipe_id,))
        _insert_ingredients(conn, recipe_id, recipe.ingredients)
    return True


def delete_recipe(conn: sqlite3.Connection, recipe_id: int) -> bool:
    cur = conn.execute("DELETE FROM recipes WHERE id = ?", (recipe_id,))
    return cur.rowcount > 0


# --- This week -------------------------------------------------------------


def add_to_week(conn: sqlite3.Connection, recipe_id: int) -> bool:
    if not conn.execute("SELECT 1 FROM recipes WHERE id = ?", (recipe_id,)).fetchone():
        return False
    cutoff = (datetime.now(UTC) - REMEMBER_DAY_FOR).isoformat(timespec="microseconds")
    with transaction(conn):
        # back on the day it had when it was taken off this week (in the last week), if any
        conn.execute(
            "INSERT OR IGNORE INTO week_selection (recipe_id, added_at, day) VALUES (?, ?,"
            " (SELECT day FROM week_removed_days WHERE recipe_id = ? AND removed_at >= ?))",
            (recipe_id, _now(), recipe_id, cutoff),
        )
        conn.execute("DELETE FROM week_removed_days WHERE recipe_id = ?", (recipe_id,))
    return True


def remove_from_week(conn: sqlite3.Connection, recipe_id: int) -> None:
    """Take a meal off this week, remembering its day (if it has one) for add_to_week.
    Taking off a meal that isn't in the week (a repeated post) changes nothing."""
    with transaction(conn):
        row = conn.execute(
            "SELECT day FROM week_selection WHERE recipe_id = ?", (recipe_id,)
        ).fetchone()
        if row is None:
            return
        conn.execute("DELETE FROM week_removed_days WHERE recipe_id = ?", (recipe_id,))
        if row["day"] is not None:
            _remember_day(conn, recipe_id, row["day"], _now())
        conn.execute("DELETE FROM week_selection WHERE recipe_id = ?", (recipe_id,))


def _remember_day(conn: sqlite3.Connection, recipe_id: int, day: int, removed_at: str) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO week_removed_days (recipe_id, day, removed_at)"
        " SELECT id, ?, ? FROM recipes WHERE id = ?",
        (day, removed_at, recipe_id),
    )


def week_recipe_ids(conn: sqlite3.Connection) -> list[int]:
    return list(week_days(conn))


def week_days(conn: sqlite3.Connection) -> dict[int, int | None]:
    """Each chosen meal's day (0 = Monday … 6 = Sunday, None = no day yet), in week
    order: by day, then meals with no day yet, each in the order they were added."""
    rows = conn.execute(
        "SELECT recipe_id, day FROM week_selection ORDER BY day IS NULL, day, added_at, recipe_id"
    )
    return {r["recipe_id"]: r["day"] for r in rows}


def set_week_day(conn: sqlite3.Connection, recipe_id: int, day: int | None) -> bool:
    """Put a chosen meal on a day, or none. False if the meal isn't in this week."""
    if day is not None and day not in range(len(DAYS)):
        raise ValueError(f"day must be 0-6, not {day}")
    cur = conn.execute("UPDATE week_selection SET day = ? WHERE recipe_id = ?", (day, recipe_id))
    return cur.rowcount > 0


# How long a removed meal's day is remembered for adding it back: this week.
REMEMBER_DAY_FOR = timedelta(days=7)


def week_entries(conn: sqlite3.Connection) -> list[tuple[int, int | None]]:
    """Each chosen meal and its day, in the order added, from one query, so a page
    built from it sees one consistent week."""
    rows = conn.execute("SELECT recipe_id, day FROM week_selection ORDER BY added_at, recipe_id")
    return [(r["recipe_id"], r["day"]) for r in rows]


def week_recipes(conn: sqlite3.Connection) -> list[Recipe]:
    return [r for rid in week_recipe_ids(conn) if (r := get_recipe(conn, rid))]


def week_snapshot(
    conn: sqlite3.Connection, recipe_ids: list[int] | None = None, with_checks: bool = False
) -> dict[str, list]:
    """What Undo needs to put the week back: the chosen meals (all, or just
    `recipe_ids`) as [id, added_at], so they keep their place; their days as [id, day]
    (meals with a day only); and the ticks.

    Days have their own key, and meals stay two values, so the previous release can
    still read the token after an automatic rollback (it ignores "days")."""
    rows = conn.execute("SELECT recipe_id, added_at, day FROM week_selection ORDER BY added_at")
    chosen = [r for r in rows if recipe_ids is None or r["recipe_id"] in recipe_ids]
    snapshot: dict[str, list] = {
        "meals": [[r["recipe_id"], r["added_at"]] for r in chosen],
        "days": [[r["recipe_id"], r["day"]] for r in chosen if r["day"] is not None],
        "checked": [],
    }
    if with_checks:  # clearing the week: the ticks and remembered days go too
        snapshot["checked"] = sorted(checked_items(conn))
        removed = conn.execute(
            "SELECT recipe_id, day, removed_at FROM week_removed_days ORDER BY recipe_id"
        )
        snapshot["removed_days"] = [[r["recipe_id"], r["day"], r["removed_at"]] for r in removed]
    return snapshot


def restore_week(
    conn: sqlite3.Connection,
    meals: list[tuple[int, str]],
    checked: list[str],
    days: dict[int, int] | None = None,
    removed_days: dict[int, tuple[int, str]] | None = None,
) -> None:
    """Undo: put meals back at their old place and day (from `days`; none if missing),
    re-tick items, and remember again the days of meals taken off before a clear
    (`removed_days`: id -> (day, removed_at), so their 7 days don't restart), unless
    they're back in the week. Recipes deleted since are skipped."""
    days = days or {}
    with transaction(conn):
        for recipe_id, (day, removed_at) in (removed_days or {}).items():
            in_week = conn.execute(
                "SELECT 1 FROM week_selection WHERE recipe_id = ?", (recipe_id,)
            ).fetchone()
            if not in_week:
                _remember_day(conn, recipe_id, day, removed_at)
        for recipe_id, added_at in meals:
            conn.execute(
                "INSERT OR IGNORE INTO week_selection (recipe_id, added_at, day)"
                " SELECT id, ?, ? FROM recipes WHERE id = ?",
                (added_at, days.get(recipe_id), recipe_id),
            )
            conn.execute("DELETE FROM week_removed_days WHERE recipe_id = ?", (recipe_id,))
            if recipe_id in days:  # re-added since (another tab): give it its day back
                conn.execute(
                    "UPDATE week_selection SET day = ? WHERE recipe_id = ? AND day IS NULL",
                    (days[recipe_id], recipe_id),
                )
        for key in checked:
            set_checked(conn, key, True)


def clear_week(conn: sqlite3.Connection) -> None:
    with transaction(conn):
        conn.execute("DELETE FROM week_selection")
        conn.execute("DELETE FROM week_removed_days")
        conn.execute("DELETE FROM list_checks")


# --- "Already have it" ticks on the grocery list ----------------------------


def set_checked(conn: sqlite3.Connection, item_key: str, checked: bool) -> None:
    if checked:
        conn.execute("INSERT OR IGNORE INTO list_checks (item_key) VALUES (?)", (item_key,))
    else:
        conn.execute("DELETE FROM list_checks WHERE item_key = ?", (item_key,))


def checked_items(conn: sqlite3.Connection) -> set[str]:
    return {r["item_key"] for r in conn.execute("SELECT item_key FROM list_checks")}
