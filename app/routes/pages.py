"""HTML pages: recipes, add, review, recipe view/edit, and this week."""

from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from itsdangerous import BadSignature

from app import jobs, recipes
from app.auth import get_auth, require_login, safe_next
from app.deps import Db
from app.editor import parse_editor_form, safe_thumbnail
from app.extraction.platforms import MAX_SHARE_TEXT, platform_hosts
from app.grocery import combine_meals
from app.listtext import plan_text, to_notes_text
from app.recipes import Recipe
from app.templating import templates

router = APIRouter(dependencies=[Depends(require_login)])


def render(
    request: Request,
    conn: sqlite3.Connection,
    template: str,
    context: dict[str, Any],
    status: int = 200,
) -> Response:
    context = {
        "week_count": len(recipes.week_recipe_ids(conn)),
        "path": request.url.path,
        **context,
    }
    return templates.TemplateResponse(request, template, context, status_code=status)


def _is_fetch(request: Request) -> bool:
    return request.headers.get("x-requested-with") == "fetch"


def back(request: Request, default: str = "/") -> Response:
    """After a form POST: 204 for fetch() callers, otherwise redirect back."""
    if _is_fetch(request):
        return Response(status_code=204)
    return RedirectResponse(safe_next(request.query_params.get("next") or default), 303)


def _recipe_or_404(conn: sqlite3.Connection, recipe_id: int) -> Recipe:
    recipe = recipes.get_recipe(conn, recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Recipe not found")
    return recipe


# --- Recipes ---------------------------------------------------------------


@router.get("/")
def home(request: Request, conn: Db, q: str = "") -> Response:
    # All recipes go on the page (search filters them as you type); `matches` are the
    # ones a search in the address keeps showing.
    items = recipes.list_recipes(conn)
    q = q.strip()
    matches = {r.id for r in recipes.list_recipes(conn, search=q)} if q else set()
    return render(request, conn, "home.html", {"recipes": items, "q": q, "matches": matches})


@router.get("/thumbs/{name}")
def thumbnail(request: Request, name: str) -> Response:
    safe = safe_thumbnail(name)
    path = request.app.state.settings.thumbnails_dir / safe if safe else None
    if not path or not path.is_file():
        raise HTTPException(status_code=404)
    return FileResponse(path, headers={"Cache-Control": "private, max-age=31536000, immutable"})


@router.get("/recipe/{recipe_id}")
def recipe_view(request: Request, conn: Db, recipe_id: int) -> Response:
    recipe = _recipe_or_404(conn, recipe_id)
    in_week = recipe_id in recipes.week_recipe_ids(conn)
    return render(request, conn, "recipe.html", {"recipe": recipe, "in_week": in_week})


@router.get("/recipe/{recipe_id}/edit")
def recipe_edit(request: Request, conn: Db, recipe_id: int) -> Response:
    recipe = _recipe_or_404(conn, recipe_id)
    return render(
        request,
        conn,
        "editor.html",
        {"recipe": recipe, "action": f"/recipe/{recipe_id}/edit", "mode": "edit", "errors": []},
    )


@router.post("/recipe/{recipe_id}/edit")
async def recipe_edit_save(request: Request, conn: Db, recipe_id: int) -> Response:
    existing = _recipe_or_404(conn, recipe_id)
    async with request.form() as form:  # closes any uploaded files
        result = parse_editor_form(form)
    # source details aren't editable; keep what was saved (and the id, for Cancel)
    result.recipe.id = recipe_id
    result.recipe.source_url = existing.source_url
    result.recipe.platform = existing.platform
    result.recipe.thumbnail_path = existing.thumbnail_path
    result.recipe.steps = existing.steps
    if result.errors:
        return render(
            request,
            conn,
            "editor.html",
            {
                "recipe": result.recipe,
                "action": f"/recipe/{recipe_id}/edit",
                "mode": "edit",
                "errors": result.errors,
            },
            status=400,
        )
    recipes.update_recipe(conn, recipe_id, result.recipe)
    return RedirectResponse(f"/recipe/{recipe_id}", 303)


@router.post("/recipe/{recipe_id}/delete")
def recipe_delete(request: Request, conn: Db, recipe_id: int) -> Response:
    recipe = _recipe_or_404(conn, recipe_id)
    recipes.delete_recipe(conn, recipe_id)
    thumb = safe_thumbnail(recipe.thumbnail_path)
    # Older releases could save one review twice, giving two recipes one file.
    if thumb and not recipes.thumbnail_in_use(conn, thumb):
        (request.app.state.settings.thumbnails_dir / thumb).unlink(missing_ok=True)
    return RedirectResponse("/", 303)


# --- Add and review ----------------------------------------------------------


# What the Add page's label calls a link to each platform (design 6.2.1). Other
# links are "Web page"; anything that isn't a single link is "Recipe text".
LINK_LABELS = {
    "tiktok": "TikTok video",
    "instagram": "Instagram post",
    "youtube": "YouTube video",
}


# Where a request came from, by the browser's Sec-Fetch-Site header: "none" is the
# Shortcut or a typed address, "same-origin" is this app (e.g. after logging in).
_STARTS_ITSELF = {"none", "same-origin"}


@router.get("/add")
def add(request: Request, conn: Db, url: str = "") -> Response:
    # The label reads fetch.py's domain list from the page, so it can't drift.
    link_kinds = [
        {"label": LINK_LABELS[platform], "domains": domains}
        for platform, domains in platform_hosts().items()
    ]
    source = url.strip()
    # A link from another website only fills in the box: otherwise any site could
    # make the Pi fetch an address of its choosing and spend Claude credits.
    autostart = bool(source) and request.headers.get("sec-fetch-site") in _STARTS_ITSELF
    context = {
        "source": source,
        "autostart": autostart,
        "confirm_source": bool(source) and not autostart,
        "link_kinds": link_kinds,
        "share_text_max": MAX_SHARE_TEXT,
    }
    return render(request, conn, "add.html", context)


def _already_saved(conn: sqlite3.Connection, job: jobs.Job | None) -> Response | None:
    """For a review that was saved already: go to that recipe (home if it's deleted)."""
    if job is None or job.saved_recipe_id is None:
        return None
    exists = recipes.get_recipe(conn, job.saved_recipe_id) is not None
    return RedirectResponse(f"/recipe/{job.saved_recipe_id}" if exists else "/", 303)


@router.get("/review/{job_id}")
def review(request: Request, conn: Db, job_id: int) -> Response:
    job = jobs.get_job(conn, job_id)
    if saved := _already_saved(conn, job):
        return saved
    if job is None or job.status != "done" or job.result is None:
        return RedirectResponse("/add", 303)
    draft = job.result
    recipe = Recipe(
        name=draft.name,
        servings=draft.servings,
        ingredients=draft.ingredients,
        source_url=draft.source_url,
        platform=draft.platform,
        thumbnail_path=draft.thumbnail_path,
        steps=draft.steps or None,
    )
    return render(
        request,
        conn,
        "editor.html",
        {
            "recipe": recipe,
            "action": f"/review/{job_id}",
            "mode": "review",
            "warnings": draft.warnings,
            "errors": [],
        },
    )


@router.post("/review/{job_id}")
async def review_save(request: Request, conn: Db, job_id: int) -> Response:
    async with request.form() as form:  # closes any uploaded files
        result = parse_editor_form(form)
    # No awaits from here on, so a double tap's second request can't slip in between
    # this check and mark_saved.
    job = jobs.get_job(conn, job_id)
    if saved := _already_saved(conn, job):
        return saved
    if result.errors:
        return render(
            request,
            conn,
            "editor.html",
            {
                "recipe": result.recipe,
                "action": f"/review/{job_id}",
                "mode": "review",
                "errors": result.errors,
            },
            status=400,
        )
    recipe_id = recipes.create_recipe(conn, result.recipe)
    if job is not None:
        jobs.mark_saved(conn, job_id, recipe_id)
    return RedirectResponse(f"/recipe/{recipe_id}", 303)


# --- This week ---------------------------------------------------------------


# --- Undo for removing a meal and clearing the week (design 6.1) ------------------------
# The change happens straight away; the redirect back to This week carries a signed,
# short-lived token holding what was removed, and its Undo button posts it back.

UNDO_MAX_AGE = 10 * 60  # seconds


def _undo_redirect(request: Request, snapshot: dict[str, list], message: str) -> Response:
    token = get_auth(request).undo_serializer.dumps({"s": snapshot, "m": message})
    return RedirectResponse(f"/week?undo={token}", 303)


def _read_undo(request: Request, token: str) -> dict[str, Any] | None:
    """The token's contents if it's genuine, recent and well-formed, else None."""
    try:
        data = get_auth(request).undo_serializer.loads(token, max_age=UNDO_MAX_AGE)
        meals = [(int(rid), str(added)) for rid, added in data["s"]["meals"]]
        # [recipe_id, day] pairs; tokens from before days have none
        days = {int(rid): _parse_day(day) for rid, day in data["s"].get("days", [])}
        checked = [str(key)[:200] for key in data["s"]["checked"]]
        return {
            "meals": meals,
            "days": {rid: day for rid, day in days.items() if day is not None},
            "checked": checked,
            "message": str(data["m"]),
        }
    except (BadSignature, KeyError, TypeError, ValueError):
        return None


def _parse_day(value: Any) -> int | None:
    """A day from a form or Undo token: "" or None for no day, else 0 (Monday) to 6."""
    if value is None or value == "":
        return None
    text = str(value)
    if text not in _DAY_VALUES:  # exactly what the picker sends: not " 3", "03" or "٣"
        raise ValueError(f"not a day: {text!r}")
    return int(text)


_DAY_VALUES = {str(i) for i in range(len(recipes.DAYS))}


@router.post("/week/undo")
def week_undo(request: Request, conn: Db, token: str = Form("")) -> Response:
    undo = _read_undo(request, token)
    if undo is None:
        return RedirectResponse("/week?undo_failed=1", 303)
    recipes.restore_week(conn, undo["meals"], undo["checked"], undo["days"])
    return RedirectResponse("/week", 303)


@router.get("/week")
def week(
    request: Request, conn: Db, undo: str = "", undo_failed: str = "", day_failed: str = ""
) -> Response:
    undo_notice = _read_undo(request, undo) if undo else None
    if undo_notice:
        undo_notice["token"] = undo
    # Days and order come from one query, so every meal shown has both. A recipe
    # deleted meanwhile (get_recipe is None) is left out.
    entries = recipes.week_entries(conn)  # (id, day) in the order added
    by_id = {rid: r for rid, _ in entries if (r := recipes.get_recipe(conn, rid))}
    entries = [(rid, day) for rid, day in entries if rid in by_id]
    # where each meal sorts within its day, so app.js can put a moved meal in its place
    rank = {rid: i for i, (rid, _) in enumerate(entries)}
    # The list is combined in the order meals were added, so picking a day (which
    # app.js does without a reload) never changes it.
    lines = combine_meals([by_id[rid] for rid, _ in entries])
    checked = recipes.checked_items(conn)
    sections: dict[str, list] = {}
    for line in lines:
        sections.setdefault(line.section, []).append(line)
    # Every day has a group (hidden while empty) so app.js can move a meal into it.
    day_groups: list[dict[str, Any]] = [
        {"key": str(i), "name": name, "short": name[:3], "meals": []}
        for i, name in enumerate(recipes.DAYS)
    ] + [{"key": "", "name": "No day yet", "short": "No day", "meals": []}]
    # week order: by day, then no day yet (sorted() keeps the added order within a day)
    planned = sorted(
        ((by_id[rid], day) for rid, day in entries),
        key=lambda entry: len(recipes.DAYS) if entry[1] is None else entry[1],
    )
    meals = [m for m, _ in planned]
    for m, day in planned:
        day_groups[len(recipes.DAYS) if day is None else day]["meals"].append((m, day))
    plan = plan_text((m.name, day) for m, day in planned)
    return render(
        request,
        conn,
        "week.html",
        {
            "meals": meals,
            "day_groups": day_groups,
            "day_names": recipes.DAYS,
            "rank": rank,
            "sections": sections,
            "checked": checked,
            "plan_text": plan,
            "notes_text": to_notes_text(lines, checked, plan),
            # which meals need each item, once there's more than one meal to tell apart
            "show_sources": len(meals) > 1,
            "undo": undo_notice,
            "undo_failed": bool(undo_failed),
            "day_failed": DAY_FAILED.get(day_failed, ""),
        },
    )


@router.post("/week/add/{recipe_id}")
def week_add(request: Request, conn: Db, recipe_id: int) -> Response:
    if not recipes.add_to_week(conn, recipe_id):
        raise HTTPException(status_code=404, detail="Recipe not found")
    return back(request)


# Shown on This week (without JS) when a day couldn't be set.
DAY_FAILED = {
    "gone": "Couldn't set that day. The meal may have been taken off this week.",
    "bad": "Couldn't set that day. Pick one from the list and try again.",
}


@router.post("/week/day/{recipe_id}")
def week_day(request: Request, conn: Db, recipe_id: int, day: str = Form("")) -> Response:
    """Put a chosen meal on a day of the week, or on no day (design 6.1). A day that
    can't be set is 400/404 for app.js, and a plain message on This week without it."""
    try:
        parsed = _parse_day(day)
        saved = recipes.set_week_day(conn, recipe_id, parsed)
        status = 200 if saved else 404
    except ValueError:
        status = 400
    if status == 200:
        return back(request, "/week")
    if _is_fetch(request):
        return Response(status_code=status)
    return RedirectResponse(f"/week?day_failed={'gone' if status == 404 else 'bad'}", 303)


@router.post("/week/remove/{recipe_id}")
def week_remove(request: Request, conn: Db, recipe_id: int) -> Response:
    snapshot = recipes.week_snapshot(conn, [recipe_id])
    recipes.remove_from_week(conn, recipe_id)
    # Undo on This week only: on Recipes the + toggles, so tapping it again undoes.
    from_week = safe_next(request.query_params.get("next") or "/") == "/week"
    if not from_week or not snapshot["meals"] or _is_fetch(request):
        return back(request)
    recipe = recipes.get_recipe(conn, recipe_id)
    name = recipe.name if recipe else "the meal"
    return _undo_redirect(request, snapshot, f"Removed {name}.")


@router.post("/week/clear")
def week_clear(request: Request, conn: Db) -> Response:
    snapshot = recipes.week_snapshot(conn, with_checks=True)
    recipes.clear_week(conn)
    if not (snapshot["meals"] or snapshot["checked"]) or _is_fetch(request):
        return back(request, "/week")
    return _undo_redirect(request, snapshot, "Cleared the week.")


@router.post("/week/check")
def week_check(
    request: Request, conn: Db, item_key: str = Form(...), checked: str = Form("")
) -> Response:
    recipes.set_checked(conn, item_key[:200], checked in ("1", "on", "true"))
    return back(request, "/week")
