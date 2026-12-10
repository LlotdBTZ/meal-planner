import hashlib
import html
import json
import re

import pytest
from fastapi.testclient import TestClient

from app import db, jobs, recipes
from app.config import get_settings
from app.extraction.schema import RecipeDraft
from app.main import create_app
from app.recipes import Ingredient, Recipe
from app.templating import (
    STATIC_DIR,
    ingredient_amount,
    ingredient_line,
    qty_input,
    scaled_quantity,
    source_label,
)

THUMB = "0123456789abcdef0123456789abcdef.jpg"


def no_runner(source, on_stage, photos=()):
    raise AssertionError("not used")


@pytest.fixture
def settings(tmp_path):
    return get_settings({"DATA_DIR": str(tmp_path), "APP_PASSWORD": "pw", "SESSION_SECRET": "s"})


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings, runner=no_runner), follow_redirects=False) as c:
        c.post("/login", data={"password": "pw"})
        yield c


@pytest.fixture
def conn(settings, client):
    c = db.connect(settings.db_path)
    yield c
    c.close()


def make_recipe(conn, name="Birria Tacos", thumb=None, **kw):
    return recipes.create_recipe(
        conn,
        Recipe(
            name=name,
            servings=4,
            source_url="https://www.tiktok.com/@c/video/1",
            platform="tiktok",
            thumbnail_path=thumb,
            steps=["Braise the beef"],
            ingredients=[
                Ingredient(item="beef chuck", quantity=2, unit="lb", section="Meat & Seafood"),
                Ingredient(item="onion", quantity=0.5, note="diced", section="Produce"),
            ],
            **kw,
        ),
    )


def editor_form(**overrides):
    form = {
        "name": "Garlic Shrimp",
        "servings": "2",
        "qty": ["1", "1 1/2", ""],
        "unit": ["lb", "tbsp", ""],
        "item": ["Shrimp", "butter", ""],
        "note": ["peeled", "", ""],
        "section": ["Meat & Seafood", "Dairy & Eggs", "Other"],
        "raw": ["1 lb shrimp, peeled", "", ""],
        "notes": "",
    }
    form.update(overrides)
    return form


# --- filters -------------------------------------------------------------------


@pytest.mark.parametrize(
    "value, expected", [(None, ""), (2.0, "2"), (1.5, "1½"), (0.6, "0.6"), (1 / 3, "⅓")]
)
def test_qty_input(value, expected):
    assert qty_input(value) == expected


def test_ingredient_line():
    assert ingredient_line(Ingredient(item="onion", quantity=0.5, note="diced")) == "½ onion, diced"
    assert ingredient_line(Ingredient(item="beef", quantity=2, unit="lb")) == "2 lb beef"
    assert ingredient_line(Ingredient(item="salt")) == "salt"


def test_ingredient_amount():
    assert ingredient_amount(Ingredient(item="beef", quantity=2, unit="lb")) == "2 lb"
    assert ingredient_amount(Ingredient(item="onion", quantity=0.5)) == "½"
    assert ingredient_amount(Ingredient(item="salt", unit="pinch")) == "pinch"
    assert ingredient_amount(Ingredient(item="salt")) == ""


def test_ingredient_amount_scaled():
    beef = Ingredient(item="beef", quantity=2, unit="lb")
    assert ingredient_amount(beef, 0.5) == "1 lb"
    assert ingredient_amount(beef, 2) == "4 lb"
    onion = Ingredient(item="onion", quantity=1.5)
    assert ingredient_amount(onion, 0.5) == "¾"
    assert ingredient_amount(onion, 2) == "3"
    salt = Ingredient(item="salt", unit="pinch")
    assert ingredient_amount(salt, 2) == "pinch"


@pytest.mark.parametrize(
    ("value", "factor", "expected"),
    [
        (6, 0.5, "3"),
        (3, 0.5, "1½"),
        (1 / 3, 2, "⅔"),
        (1 / 3, 0.5, "0.17"),
        (1.3, 2, "2.6"),
        (0.1, 0.5, "0.05"),
    ],
)
def test_scaled_quantity(value, factor, expected):
    assert scaled_quantity(value, factor) == expected


@pytest.mark.parametrize(
    ("url", "platform", "expected"),
    [
        ("https://www.tiktok.com/@c/video/1", "tiktok", "TikTok"),
        ("https://www.instagram.com/reel/x", "instagram", "Instagram"),
        ("https://youtu.be/x", "youtube", "YouTube"),
        ("https://www.seriouseats.com/tacos", "web", "seriouseats.com"),
        ("https://Cooking.NYTimes.com/r/1", None, "cooking.nytimes.com"),
        ("not a url", "web", ""),
        (None, None, ""),
    ],
)
def test_source_label(url, platform, expected):
    assert source_label(Recipe(name="x", source_url=url, platform=platform)) == expected


# --- home ----------------------------------------------------------------------


def test_home_empty_state(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert "No recipes yet" in resp.text
    assert 'href="/add"' in resp.text


def _card(body, name):
    """The opening <li> of a recipe card, found by its search name."""
    pattern = rf'<li class="card[^"]*" data-recipe="\d+" data-search-name="{name}"[^>]*>'
    match = re.search(pattern, body)
    assert match, name
    return match.group(0)


@pytest.mark.parametrize("q", ["mac & cheese", "50% off #1", "a+b", "naïve"])
def test_week_toggle_without_js_comes_back_to_the_same_search(client, conn, q):
    # Bug: the search was encoded once inside next, so & and # in it split the address.
    rid = make_recipe(conn, name=q)
    body = client.get("/", params={"q": q}).text
    action = html.unescape(
        re.search(rf'<form method="post" action="(/week/add/{rid}[^"]*)"', body)[1]
    )
    resp = client.post(action)
    assert resp.status_code == 303
    back = client.get(resp.headers["location"])
    assert re.search(r'<input id="q"[^>]*value="([^"]*)"', back.text)[1] == html.escape(q)


def test_home_lists_recipes_and_searches(client, conn):
    make_recipe(conn, "Birria Tacos")
    make_recipe(conn, "Chicken Curry")
    body = client.get("/").text
    assert "hidden" not in _card(body, "Birria Tacos") + _card(body, "Chicken Curry")
    assert re.search(r"<div class=\"empty\" data-no-match hidden>", body)
    assert "data-search-input" in body
    # every card is on the page so typing can widen the search; non-matches are hidden
    # (design 6.1), which is also how the search looks without JavaScript
    body = client.get("/?q=curry").text
    assert "hidden" not in _card(body, "Chicken Curry")
    assert _card(body, "Birria Tacos").endswith(" hidden>")
    assert ">Results</h2>" in body
    assert re.search(r"<div class=\"empty\" data-no-match hidden>", body)
    body = client.get("/?q=zzz").text
    assert _card(body, "Birria Tacos").endswith(" hidden>")
    assert re.search(r"<div class=\"empty\" data-no-match>", body), "the no-match message shows"
    assert "No recipes match “zzz”" in body


def test_home_escapes_names(client, conn):
    make_recipe(conn, "<script>alert(1)</script>")
    body = client.get("/").text
    assert "<script>alert(1)" not in body
    assert "&lt;script&gt;" in body


def test_week_toggle_from_home(client, conn):
    rid = make_recipe(conn)
    resp = client.post(f"/week/add/{rid}?next=/")
    assert resp.status_code == 303 and resp.headers["location"] == "/"
    body = client.get("/").text
    assert "in-week" in body
    assert "data-week-count>1<" in body
    resp = client.post(f"/week/remove/{rid}", headers={"X-Requested-With": "fetch"})
    assert resp.status_code == 204
    assert recipes.week_recipe_ids(conn) == []


def test_week_add_unknown_recipe_404(client):
    assert client.post("/week/add/999").status_code == 404


def test_next_param_must_be_local(client, conn):
    rid = make_recipe(conn)
    resp = client.post(f"/week/add/{rid}?next=https://evil.example")
    assert resp.headers["location"] == "/"


# --- recipe view / edit / delete ------------------------------------------------


def test_recipe_view(client, conn):
    rid = make_recipe(conn)
    body = client.get(f"/recipe/{rid}").text
    assert "Birria Tacos" in body
    assert '<span class="ing-name">beef chuck</span>' in body
    assert '<span class="ing-name">onion<small>diced</small></span>' in body
    assert "2 ingredients" in body
    assert "serves 4" in body
    assert "From TikTok" in body
    # scaling: every amount and the servings carry their ½× and 2× versions
    assert 'data-half="1 lb" data-double="4 lb">2 lb<' in body
    assert 'data-half="¼" data-double="1">½<' in body
    assert 'data-half="serves 2" data-double="serves 8">serves 4<' in body
    assert "data-scale" in body and "data-cook-mode" in body
    # Cook Mode (design 6.1.1): hooks for JS, and the switch isn't hidden on http://
    assert "data-cook-area" in body
    assert 'data-cross-list="ingredients"' in body
    assert 'data-cross-list="steps"' in body and "data-steps" in body
    assert re.search(r"<button[^>]*data-cook-mode(?![^>]*hidden)[^>]*>", body)
    assert "keeping it awake needs the app's https:// address" in body
    assert 'href="https://www.tiktok.com/@c/video/1"' in body
    assert "Braise the beef" in body
    assert "Add to this week" in body


def test_recipe_delete_is_a_small_text_button_under_edit(client, conn):
    # Delete was a full-size button beside Edit, with equal weight. Now Edit is the
    # button and Delete a small red text button under it, still with a confirm.
    rid = make_recipe(conn, "Tacos")
    body = client.get(f"/recipe/{rid}").text
    actions = body.split('<div class="actions recipe-actions">', 1)[1].split("</div>", 1)[0]
    assert f'<a href="/recipe/{rid}/edit" class="button quiet wide">Edit recipe</a>' in actions
    assert '<button type="submit" class="delete-link">Delete recipe</button>' in actions
    assert actions.index("Edit recipe") < actions.index("Delete recipe")
    assert 'data-confirm="Delete Tacos? This can\'t be undone."' in actions


def test_recipe_missing_is_404(client):
    assert client.get("/recipe/999").status_code == 404
    assert client.get("/recipe/999/edit").status_code == 404


def test_edit_form_prefilled(client, conn):
    rid = make_recipe(conn)
    body = client.get(f"/recipe/{rid}/edit").text
    assert 'value="Birria Tacos"' in body
    assert 'value="½"' in body
    assert "<option selected>Meat &amp; Seafood</option>" in body
    # one-line rows on phones (design 6.1.2): each row's line reads like the recipe page
    assert re.search(r'<button type="button" class="row-summary" data-row-summary', body)
    assert '<span class="row-line" data-row-line>2 lb beef chuck</span>' in body
    assert '<span class="row-line" data-row-line>½ onion, diced</span>' in body
    assert '<span class="row-section" data-row-section>Meat &amp; Seafood</span>' in body
    assert body.count("data-ing-row") == 3  # two rows and the template for new ones
    assert '<span class="row-line empty" data-row-line>No ingredient name</span>' in body
    assert re.search(r"<div[^>]*data-undo[^>]*hidden", body)


def test_edit_saves_and_keeps_source(client, conn):
    rid = make_recipe(conn, thumb=THUMB)
    resp = client.post(
        f"/recipe/{rid}/edit",
        data=editor_form(source_url="https://evil", thumbnail_path="../../etc/passwd"),
    )
    assert resp.status_code == 303 and resp.headers["location"] == f"/recipe/{rid}"
    r = recipes.get_recipe(conn, rid)
    assert r.name == "Garlic Shrimp" and r.servings == 2
    assert [(i.item, i.quantity, i.unit, i.note, i.section) for i in r.ingredients] == [
        ("shrimp", 1.0, "lb", "peeled", "Meat & Seafood"),
        ("butter", 1.5, "tbsp", None, "Dairy & Eggs"),
    ]
    assert r.source_url == "https://www.tiktok.com/@c/video/1"
    assert r.thumbnail_path == THUMB
    assert r.steps == ["Braise the beef"]


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"name": "  "}, "Give the recipe a name"),
        ({"servings": "lots"}, "whole number"),
        # Bug: isdigit() is true for these, but int() can't read them (a 500)
        ({"servings": "²"}, "whole number"),
        ({"servings": "٣"}, "whole number"),
        ({"item": ["", "", ""]}, "at least one ingredient"),
        ({"qty": ["a few", "", ""]}, "isn&#39;t an amount"),
        ({"qty": ["inf", "", ""]}, "isn&#39;t an amount"),
        ({"qty": ["1e308", "", ""]}, "isn&#39;t an amount"),
        ({"item": ["Shrimp", "", ""], "qty": ["1", "2", ""]}, "Row 2 has an amount"),
    ],
)
def test_edit_validation_errors_keep_input(client, conn, overrides, message):
    rid = make_recipe(conn)
    resp = client.post(f"/recipe/{rid}/edit", data=editor_form(**overrides))
    assert resp.status_code == 400
    assert message in resp.text
    # Bug: the re-shown form's Cancel went to /recipe/None, an error page
    assert f'<a href="/recipe/{rid}" class="button quiet">Cancel</a>' in resp.text
    assert recipes.get_recipe(conn, rid).name == "Birria Tacos"


def test_notes_keep_their_line_breaks(client, conn):
    # Bug: notes went through the one-line cleanup, so line breaks became spaces.
    rid = make_recipe(conn)
    notes = "  Marinate   overnight. \r\nServe with rice\r\n\r\n\r\n\r\nLeftovers freeze well  "
    client.post(f"/recipe/{rid}/edit", data=editor_form(notes=notes))
    saved = recipes.get_recipe(conn, rid).notes
    assert saved == "Marinate overnight.\nServe with rice\n\nLeftovers freeze well"
    assert (
        '<p class="notes">Marinate overnight.\nServe with rice' in client.get(f"/recipe/{rid}").text
    )
    client.post(f"/recipe/{rid}/edit", data=editor_form(notes=" \r\n \n "))
    assert recipes.get_recipe(conn, rid).notes is None


def test_delete_recipe_and_thumbnail(client, conn, settings):
    settings.thumbnails_dir.mkdir(parents=True, exist_ok=True)
    (settings.thumbnails_dir / THUMB).write_bytes(b"jpg")
    rid = make_recipe(conn, thumb=THUMB)
    resp = client.post(f"/recipe/{rid}/delete")
    assert resp.status_code == 303 and resp.headers["location"] == "/"
    assert recipes.get_recipe(conn, rid) is None
    assert not (settings.thumbnails_dir / THUMB).exists()


def test_delete_keeps_a_thumbnail_another_recipe_uses(client, conn, settings):
    settings.thumbnails_dir.mkdir(parents=True, exist_ok=True)
    (settings.thumbnails_dir / THUMB).write_bytes(b"jpg")
    first, second = make_recipe(conn, thumb=THUMB), make_recipe(conn, thumb=THUMB)
    client.post(f"/recipe/{first}/delete")
    assert (settings.thumbnails_dir / THUMB).exists()
    assert client.get(f"/thumbs/{THUMB}").status_code == 200
    client.post(f"/recipe/{second}/delete")
    assert not (settings.thumbnails_dir / THUMB).exists()


# --- thumbnails ------------------------------------------------------------------


def test_thumbnail_served_only_for_safe_names(client, settings):
    settings.thumbnails_dir.mkdir(parents=True, exist_ok=True)
    (settings.thumbnails_dir / THUMB).write_bytes(b"jpg")
    resp = client.get(f"/thumbs/{THUMB}")
    assert resp.status_code == 200 and resp.content == b"jpg"
    assert client.get("/thumbs/..%2F..%2Fmeal-planner.db").status_code == 404
    assert client.get("/thumbs/meal-planner.db").status_code == 404
    assert client.get("/thumbs/ffffffffffffffffffffffffffffffff.jpg").status_code == 404


def test_pages_require_login(settings):
    with TestClient(create_app(settings, runner=no_runner), follow_redirects=False) as c:
        for path in ["/", "/week", "/recipe/1", f"/thumbs/{THUMB}", "/review/1"]:
            assert c.get(path).status_code == 303, path
        assert c.post("/week/clear").status_code == 303


# --- add and review -----------------------------------------------------------------


def test_add_page(client):
    body = client.get("/add").text
    assert "data-add-form" in body and "data-autostart" not in body
    # The iPhone Shortcut opens the page directly (Sec-Fetch-Site: none)
    body = client.get(
        "/add?url=https%3A%2F%2Fwww.tiktok.com%2Fx", headers={"sec-fetch-site": "none"}
    ).text
    assert "data-autostart" in body
    assert "https://www.tiktok.com/x</textarea>" in body
    assert "data-confirm-source" not in body


@pytest.mark.parametrize("site", ["none", "same-origin"])
def test_add_link_opened_directly_or_from_the_app_starts(client, site):
    body = client.get("/add?url=https%3A%2F%2Fx.com%2Fr", headers={"sec-fetch-site": site}).text
    assert "data-autostart" in body


@pytest.mark.parametrize("site", ["cross-site", "same-site", None])
def test_add_link_from_another_site_waits_for_a_tap(client, site):
    # Bug: any website could link to /add?url=… and the job started straight away,
    # making the Pi fetch that address (even on the home network) and spend API calls.
    # Browsers that don't say where the link came from also wait for a tap.
    headers = {"sec-fetch-site": site} if site else {}
    body = client.get("/add?url=http%3A%2F%2F192.168.1.1%2Fadmin", headers=headers).text
    assert "data-autostart" not in body
    assert "http://192.168.1.1/admin</textarea>" in body
    assert "data-confirm-source" in body and "then tap Get recipe" in body


def test_add_page_photo_picker(client):
    # Photos of a recipe (design 6.2.3): a labelled, keyboard-reachable file input
    # (visually hidden, not display:none) that offers the camera and the library.
    body = client.get("/add").text
    tag = re.search(r"<input type=\"file\"[^>]*>", body).group(0)
    for attr in (
        'id="photos"',
        'name="photos"',
        'accept="image/*"',
        "multiple",
        'class="visually-hidden"',
        'aria-describedby="photo-count"',
    ):
        assert attr in tag
    assert "capture" not in tag and "hidden>" not in tag
    assert re.search(r'<label for="photos"[^>]*>\s*<svg aria-hidden="true"', body)
    assert 'id="photo-count" data-photo-count aria-live="polite"></p>' in body
    assert "data-photos-clear hidden>Remove photos</button>" in body
    # Its errors show by the picker (#161 review), not under Get recipe.
    assert '<p class="error photo-error" role="alert" data-photo-error hidden></p>' in body


def test_add_page_has_an_empty_progress_list(client):
    # app.js fills it with one step per stage while a recipe is fetched (design 6.1)
    body = client.get("/add").text
    assert '<ol class="progress-steps" data-progress-steps aria-live="polite"></ol>' in body
    assert re.search(r'<section class="progress" data-progress hidden', body)
    assert "data-progress-hint>Videos can take up to a minute.</p>" in body


def test_add_page_paste_button_and_link_label(client):
    body = client.get("/add").text
    # JS reveals Paste only where the clipboard can be read (HTTPS)
    assert re.search(r"<button[^>]*data-paste[^>]*hidden", body)
    # app.js finds Get recipe by type=submit (Paste comes first in the form)
    assert '<button type="submit" class="primary">Get recipe</button>' in body
    assert body.count('type="submit"') == 1
    assert re.search(r'data-source-kind[^>]*aria-live="polite"', body)
    # the share-text limit comes from platforms.py, like the domains (design 6.2.2)
    assert 'data-share-text-max="200"' in body
    kinds = re.search(r"data-link-kinds='([^']*)'", body)
    assert kinds
    parsed = json.loads(html.unescape(kinds.group(1)))
    assert {"label": "TikTok video", "domains": ["tiktok.com"]} in parsed
    assert {"label": "YouTube video", "domains": ["youtube.com", "youtu.be"]} in parsed


def test_every_platform_has_a_link_label():
    from app.extraction.platforms import platform_hosts
    from app.routes.pages import LINK_LABELS

    assert set(LINK_LABELS) == set(platform_hosts())


def done_job(conn, draft):
    jid = jobs.create_job(conn, "https://www.tiktok.com/x")
    conn.execute(
        "UPDATE extraction_jobs SET status='done', result_json=? WHERE id=?",
        (json.dumps(draft.to_dict()), jid),
    )
    return jid


DRAFT = RecipeDraft(
    found_recipe=True,
    name="Garlic Shrimp",
    servings=2,
    ingredients=[Ingredient(item="shrimp", quantity=1, unit="lb", raw_text="1lb shrimp!!")],
    steps=["Cook it"],
    warnings=["Amounts weren't given for salt"],
    source_url="https://www.tiktok.com/x",
    platform="tiktok",
    thumbnail_path=THUMB,
)


def test_review_shows_draft_and_warnings(client, conn):
    jid = done_job(conn, DRAFT)
    body = client.get(f"/review/{jid}").text
    assert "Check the recipe" in body
    assert 'value="Garlic Shrimp"' in body
    assert "Amounts weren&#39;t given for salt" in body
    assert "Originally: 1lb shrimp!!" in body
    assert f'value="{THUMB}"' in body


def test_review_unfinished_job_goes_back_to_add(client, conn):
    jid = jobs.create_job(conn, "x")
    assert client.get(f"/review/{jid}").headers["location"] == "/add"
    assert client.get("/review/999").headers["location"] == "/add"


def test_review_save_creates_recipe(client, conn):
    jid = done_job(conn, DRAFT)
    form = editor_form(
        source_url=DRAFT.source_url,
        platform="tiktok",
        thumbnail_path=THUMB,
        step=["Cook it"],
    )
    resp = client.post(f"/review/{jid}", data=form)
    assert resp.status_code == 303
    rid = int(resp.headers["location"].rsplit("/", 1)[1])
    r = recipes.get_recipe(conn, rid)
    assert r.name == "Garlic Shrimp"
    assert (r.source_url, r.platform, r.thumbnail_path, r.steps) == (
        DRAFT.source_url,
        "tiktok",
        THUMB,
        ["Cook it"],
    )
    assert r.ingredients[0].raw_text == "1 lb shrimp, peeled"


def test_review_saved_twice_makes_one_recipe(client, conn):
    # A double tap, or Back and Save again, must not make a copy sharing the thumbnail.
    jid = done_job(conn, DRAFT)
    form = editor_form(thumbnail_path=THUMB)
    first = client.post(f"/review/{jid}", data=form)
    again = client.post(f"/review/{jid}", data=editor_form(name="Changed"))
    assert again.status_code == 303
    assert again.headers["location"] == first.headers["location"]
    assert [r.name for r in recipes.list_recipes(conn)] == ["Garlic Shrimp"]
    # Back to the review page goes to the saved recipe, not a fresh copy of the draft
    assert client.get(f"/review/{jid}").headers["location"] == first.headers["location"]


def test_review_of_a_saved_then_deleted_recipe_goes_home(client, conn):
    jid = done_job(conn, DRAFT)
    location = client.post(f"/review/{jid}", data=editor_form()).headers["location"]
    client.post(f"{location}/delete")
    assert client.post(f"/review/{jid}", data=editor_form()).headers["location"] == "/"
    assert client.get(f"/review/{jid}").headers["location"] == "/"
    assert recipes.list_recipes(conn) == []


def test_review_save_rejects_unsafe_fields(client, conn):
    jid = done_job(conn, DRAFT)
    form = editor_form(source_url="javascript:alert(1)", platform="evil", thumbnail_path="../x.jpg")
    rid = int(client.post(f"/review/{jid}", data=form).headers["location"].rsplit("/", 1)[1])
    r = recipes.get_recipe(conn, rid)
    assert (r.source_url, r.platform, r.thumbnail_path) == (None, None, None)


def test_review_save_with_errors_rerenders(client, conn):
    jid = done_job(conn, DRAFT)
    resp = client.post(f"/review/{jid}", data=editor_form(name=""))
    assert resp.status_code == 400
    assert "Give the recipe a name" in resp.text
    assert recipes.list_recipes(conn) == []


# --- this week --------------------------------------------------------------------------


def test_week_empty_state(client):
    assert "No meals picked yet" in client.get("/week").text


def test_week_list_combines_and_ticks(client, conn):
    a = make_recipe(conn, "Tacos")
    b = recipes.create_recipe(
        conn,
        Recipe(
            name="Soup",
            ingredients=[
                Ingredient(item="onion", quantity=1, section="Produce"),
                Ingredient(item="salt", section="Spices"),
            ],
        ),
    )
    recipes.add_to_week(conn, a)
    recipes.add_to_week(conn, b)
    body = client.get("/week").text
    assert "1½ onion" in body
    assert "2 lb beef chuck" in body
    # sections in store order, each line under its own; app.js copies them in page order
    produce, meat, spices = (
        body.index(f'<h3 class="eyebrow">{s}</h3>')
        for s in ("Produce", "Meat &amp; Seafood", "Spices")
    )
    onion, beef, salt = (
        body.index(f'<span class="line">{t}</span>')
        for t in ("1½ onion", "2 lb beef chuck", "salt")
    )
    assert produce < onion < meat < beef < spices < salt

    resp = client.post("/week/check", data={"item_key": "salt", "checked": "1"})
    assert resp.status_code == 303
    body = client.get("/week").text
    # the ticked line stays on the page, ticked; app.js leaves it out of the copy
    assert body.count('aria-checked="true"') == 1

    client.post("/week/check", data={"item_key": "salt", "checked": ""})
    assert recipes.checked_items(conn) == set()


def test_week_shows_which_meals_need_each_item(client, conn):
    tacos = make_recipe(conn, "Tacos")  # 2 lb beef chuck, ½ onion (diced)
    recipes.add_to_week(conn, tacos)
    body = client.get("/week").text
    assert "line-from" not in body, "with one meal it's obvious"
    soup = recipes.create_recipe(
        conn, Recipe(name="Soup", ingredients=[Ingredient(item="onion", quantity=1)])
    )
    recipes.add_to_week(conn, soup)
    body = client.get("/week").text
    assert '<small class="line-from">Tacos, Soup</small>' in body  # onion: both meals
    assert '<small class="line-from">Tacos</small>' in body  # beef chuck: just Tacos
    # the line itself doesn't change: app.js copies .line, not the meal names
    assert '<span class="line">1½ onion</span>' in body


def test_week_share_and_copy_buttons(client, conn):
    recipes.add_to_week(conn, make_recipe(conn))
    body = client.get("/week").text
    # JS reveals Share only where the browser supports the Web Share API (HTTPS);
    # elsewhere the bar is unchanged: Copy list alone, as the primary button.
    assert re.search(r'<button type="button"[^>]*data-share[^>]*hidden', body)
    assert re.search(r'<button type="button" class="primary wide" data-copy>', body)
    assert body.index("data-share") < body.index("data-copy")
    # if copying fails, JS shows the text box (labelled for screen readers) and a
    # Select all button under it (design 6.6); both start hidden
    assert re.search(r'<textarea class="visually-hidden" data-notes-text[^>]*aria-label="', body)
    assert re.search(r'<button type="button"[^>]*data-select-all hidden>Select all</button>', body)
    assert body.index("data-notes-text") < body.index("data-select-all") < body.index("data-copy")


def test_fetch_posts_get_204(client, conn):
    # app.js counts only a 204 as saved (a redirect to /login also ends in a 200)
    rid = make_recipe(conn)
    fetch = {"X-Requested-With": "fetch"}
    assert client.post(f"/week/add/{rid}", headers=fetch).status_code == 204
    resp = client.post("/week/check", data={"item_key": "onion", "checked": "1"}, headers=fetch)
    assert resp.status_code == 204
    assert recipes.checked_items(conn) == {"onion"}


def test_fetch_post_when_logged_out_redirects_to_login(settings):
    with TestClient(create_app(settings, runner=no_runner), follow_redirects=False) as c:
        resp = c.post(
            "/week/check", data={"item_key": "onion"}, headers={"X-Requested-With": "fetch"}
        )
    assert resp.status_code == 303
    assert resp.headers["location"].startswith("/login?next=")


def test_clear_week(client, conn):
    rid = make_recipe(conn)
    recipes.add_to_week(conn, rid)
    recipes.set_checked(conn, "onion", True)
    resp = client.post("/week/clear?next=/week")
    assert resp.headers["location"].startswith("/week?undo=")  # back to This week, with Undo
    assert recipes.week_recipe_ids(conn) == [] and recipes.checked_items(conn) == set()
    assert recipes.get_recipe(conn, rid) is not None


# --- Undo for removing a meal and clearing the week (design 6.1) ----------------------


def _undo_token(body):
    match = re.search(r'<input type="hidden" name="token" value="([^"]+)">', body)
    assert match, "no Undo form on the page"
    return match.group(1)


def test_removing_a_meal_can_be_undone_in_place(client, conn):
    tacos, soup = make_recipe(conn, "Tacos"), make_recipe(conn, "Soup")
    recipes.add_to_week(conn, tacos)
    recipes.add_to_week(conn, soup)
    resp = client.post(f"/week/remove/{tacos}?next=/week")
    assert resp.status_code == 303
    assert resp.headers["location"].startswith("/week?undo=")
    assert recipes.week_recipe_ids(conn) == [soup]
    body = client.get(resp.headers["location"]).text
    assert "Removed Tacos." in body
    assert '<form method="post" action="/week/undo">' in body
    resp = client.post("/week/undo", data={"token": _undo_token(body)})
    assert resp.status_code == 303 and resp.headers["location"] == "/week"
    assert recipes.week_recipe_ids(conn) == [tacos, soup], "back in its old place"


def test_clearing_the_week_can_be_undone(client, conn):
    tacos, soup = make_recipe(conn, "Tacos"), make_recipe(conn, "Soup")
    recipes.add_to_week(conn, tacos)
    recipes.add_to_week(conn, soup)
    recipes.set_checked(conn, "onion", True)
    body = client.get("/week").text
    assert "data-confirm" not in body.split('class="clear-week"')[0].rsplit("<form", 1)[1]
    resp = client.post("/week/clear?next=/week")
    assert resp.headers["location"].startswith("/week?undo=")
    assert recipes.week_recipe_ids(conn) == [] and recipes.checked_items(conn) == set()
    body = client.get(resp.headers["location"]).text
    assert "Cleared the week." in body
    assert "No meals picked yet" in body  # the empty week shows, with Undo above it
    client.post("/week/undo", data={"token": _undo_token(body)})
    assert recipes.week_recipe_ids(conn) == [tacos, soup]
    assert recipes.checked_items(conn) == {"onion"}


def test_undo_skips_a_recipe_deleted_since(client, conn):
    tacos = make_recipe(conn, "Tacos")
    recipes.add_to_week(conn, tacos)
    resp = client.post(f"/week/remove/{tacos}?next=/week")
    token = _undo_token(client.get(resp.headers["location"]).text)
    recipes.delete_recipe(conn, tacos)
    assert client.post("/week/undo", data={"token": token}).status_code == 303
    assert recipes.week_recipe_ids(conn) == []


def test_a_bad_or_old_undo_says_so(client, conn, monkeypatch):
    tacos = make_recipe(conn, "Tacos")
    recipes.add_to_week(conn, tacos)
    resp = client.post(f"/week/remove/{tacos}?next=/week")
    token = _undo_token(client.get(resp.headers["location"]).text)
    for bad in ["not-a-token", token + "x"]:
        resp = client.post("/week/undo", data={"token": bad})
        assert resp.headers["location"] == "/week?undo_failed=1"
    monkeypatch.setattr("app.routes.pages.UNDO_MAX_AGE", -1)  # every token is too old
    resp = client.post("/week/undo", data={"token": token})
    assert resp.headers["location"] == "/week?undo_failed=1"
    assert recipes.week_recipe_ids(conn) == []
    assert "Too late to undo that." in client.get("/week?undo_failed=1").text
    # a bad token in the address just shows the page
    assert client.get("/week?undo=junk").status_code == 200


def test_removing_from_the_home_page_has_no_undo(client, conn):
    tacos = make_recipe(conn, "Tacos")
    recipes.add_to_week(conn, tacos)
    # the + on a card toggles; tapping it again is the undo
    resp = client.post(f"/week/remove/{tacos}?next=/")
    assert resp.headers["location"] == "/"


def test_static_assets(client):
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/style.css").status_code == 200


def asset_url(name):
    """The versioned URL pages should use: the file's content hash in ?v=."""
    digest = hashlib.sha256((STATIC_DIR / name).read_bytes()).hexdigest()[:12]
    return f"/static/{name}?v={digest}"


def test_pages_link_versioned_assets(client):
    # Bug: Safari kept a v0.1.0 style.css for days because the URL never changed and
    # nothing said to revalidate. Each release's files get new URLs now.
    for path in ["/", "/week", "/add", "/login"]:
        body = client.get(path).text
        assert f'<link rel="stylesheet" href="{asset_url("style.css")}">' in body, path
        assert f'<script src="{asset_url("app.js")}" defer></script>' in body, path
        assert '/static/style.css"' not in body and '/static/app.js"' not in body, path


def test_ingredient_fields_are_full_size_tap_targets():
    # Bug: the editor's ingredient fields were 40px, under the 44px --tap (CLAUDE.md).
    css = (STATIC_DIR / "style.css").read_text()
    rule = re.search(r"\.ing-row input, \.ing-row select \{([^}]*)\}", css)
    assert rule and "min-height" not in rule.group(1), "they keep the base min-height: var(--tap)"
    base = r"input, select, textarea, button, \.button \{[^}]*min-height: var\(--tap\)"
    assert re.search(base, css)


def test_every_ingredient_field_has_a_label(client, conn):
    # Bug: the fields had only aria-label; CLAUDE.md asks for a <label> on every input.
    rid = make_recipe(conn)
    body = client.get(f"/recipe/{rid}/edit").text
    rows = re.findall(r"<li class=\"ing-row[^\"]*\" data-ing-row>.*?</li>", body, re.S)
    assert len(rows) == 3  # two ingredients and the template for new ones
    names = {"qty": "Amount", "unit": "Unit", "item": "Ingredient", "note": "Note"}
    for row in rows:
        assert 'aria-label="Amount"' not in row
        for name, label in names.items():
            assert re.search(
                rf'<label class="{name}"><span class="visually-hidden">{label}</span>'
                rf'\s*<input name="{name}"',
                row,
            ), (name, row)
        assert re.search(
            r'<label class="section"><span class="visually-hidden">Store section</span>'
            r'\s*<select name="section"',
            row,
        )


def test_pages_animate_between_each_other_unless_reduced_motion():
    # design 6.10: cross-document view transitions, off with Reduce Motion
    css = (STATIC_DIR / "style.css").read_text()
    block = re.search(r"@media \(prefers-reduced-motion: no-preference\) \{(.*?)\n\}", css, re.S)
    assert block and "@view-transition { navigation: auto; }" in block.group(1)
    assert "@view-transition" not in css.replace(block.group(0), "")
    assert re.search(r"\.tabs \{[^}]*view-transition-name: tab-bar;", css)


def test_a_recipe_photo_glides_from_its_card(client, conn):
    rid = make_recipe(conn, "Tacos", thumb=THUMB)
    recipes.add_to_week(conn, rid)
    name = f'style="view-transition-name: photo-{rid}"'
    home = client.get("/").text
    assert re.search(rf'<img src="/thumbs/{THUMB}" alt="" loading="lazy" {name}>', home)
    assert re.search(
        rf'<img src="/thumbs/{THUMB}" alt="" loading="lazy" {name}>', client.get("/week").text
    )
    assert (
        f'<img class="recipe-photo" src="/thumbs/{THUMB}" alt="" {name}>'
        in client.get(f"/recipe/{rid}").text
    )


def test_phone_tab_labels_are_readable():
    # The phone tab bar's labels were 0.72rem (about 11.5px): too small to read easily.
    css = (STATIC_DIR / "style.css").read_text()
    rule = re.search(r"\n\.tabs a \{([^}]*)\}", css).group(1)
    size = float(re.search(r"font-size: ([\d.]+)rem", rule).group(1))
    assert size >= 0.8, size


def test_wide_layouts_need_height_too():
    # Bug: a phone on its side (about 844x390) is as wide as a small laptop, so it got
    # the laptop layout (top tab bar, two columns) with almost no room for content.
    # The laptop and desktop layouts need enough height as well; phones keep theirs.
    css = (STATIC_DIR / "style.css").read_text()
    queries = re.findall(r"@media ([^{]*min-width: (?:48|80)rem[^{]*)\{", css)
    assert len(queries) == 2, queries
    for query in queries:
        assert "min-height: 32rem" in query, query


def test_static_files_are_revalidated(client):
    # no-cache: the browser may keep a copy but must check with the Pi before using it
    resp = client.get(asset_url("style.css"))
    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "no-cache"
    again = client.get("/static/style.css", headers={"If-None-Match": resp.headers["etag"]})
    assert again.status_code == 304
    assert again.headers["cache-control"] == "no-cache"


# --- home-screen app ----------------------------------------------------------------


def test_manifest_and_icons_are_public(settings):
    # iOS and Android fetch these without the session cookie.
    with TestClient(create_app(settings, runner=no_runner), follow_redirects=False) as c:
        resp = c.get("/static/manifest.json")
        assert resp.status_code == 200
        manifest = json.loads(resp.content)
        assert manifest["start_url"] == "/" and manifest["display"] == "standalone"
        sizes = {icon["sizes"] for icon in manifest["icons"]}
        assert {"192x192", "512x512"} <= sizes
        for icon in manifest["icons"]:
            png = c.get(icon["src"])
            assert png.status_code == 200 and png.content[:8] == b"\x89PNG\r\n\x1a\n", icon
            assert png.headers["content-type"] == "image/png"
        touch = c.get("/static/icons/apple-touch-icon.png")
        assert touch.status_code == 200 and touch.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_pages_link_manifest_and_apple_tags(client):
    for path in ["/", "/week", "/add", "/login"]:
        body = client.get(path).text
        assert f'<link rel="manifest" href="{asset_url("manifest.json")}">' in body, path
        touch = asset_url("icons/apple-touch-icon.png")
        assert f'rel="apple-touch-icon" href="{touch}"' in body, path
        assert '<meta name="apple-mobile-web-app-capable" content="yes">' in body, path
        assert '<meta name="apple-mobile-web-app-title" content="Meals">' in body, path


def test_edit_ignores_file_uploads_in_text_fields(client, conn):
    # A crafted multipart form must give a normal response, not a 500.
    rid = make_recipe(conn)
    resp = client.post(
        f"/recipe/{rid}/edit",
        data=editor_form(),
        files={"step": ("x.txt", b"boil", "text/plain"), "name": ("n.txt", b"x", "text/plain")},
    )
    assert resp.status_code in (303, 400)


def test_recipe_layout_depends_on_photo(client, conn):
    # wider screens put the photo beside the details; only when there is one
    with_photo = make_recipe(conn, thumb=THUMB)
    without = make_recipe(conn, "Plain Toast")
    assert "has-photo" in client.get(f"/recipe/{with_photo}").text
    assert "has-photo" not in client.get(f"/recipe/{without}").text


# --- Days of the week (design 6.1) ---------------------------------------------------


def test_week_groups_meals_by_day(client, conn):
    tacos, soup, curry = (make_recipe(conn, n) for n in ("Tacos", "Soup", "Curry"))
    for rid in (tacos, soup, curry):
        recipes.add_to_week(conn, rid)
    body = client.get("/week").text
    # every meal has a day picker (labelled for screen readers), set to "No day" for now
    assert f'<label class="visually-hidden" for="day-{tacos}">Day for Tacos</label>' in body
    assert body.count('<option value="" selected>No day</option>') == 3

    recipes.set_week_day(conn, soup, 0)
    recipes.set_week_day(conn, tacos, 2)
    body = client.get("/week").text
    # only the days with meals show, in order, and meals with no day yet come last
    monday, wednesday, no_day = (
        body.index(f'<h3 class="day-head">{d}</h3>') for d in ("Monday", "Wednesday", "No day yet")
    )
    assert monday < body.index(">Soup<") < wednesday < body.index(">Tacos<") < no_day
    assert no_day < body.index(">Curry<")
    # empty days are hidden (app.js shows one when a meal moves into it)
    assert re.search(r'data-day-group="1" data-short="Tue" hidden>', body)
    assert not re.search(r'data-day-group="0" data-short="Mon" hidden>', body)
    assert '<option value="2" selected>Wed</option>' in body
    # Bug: the Set button was in <noscript>, so if app.js failed to run there was no
    # way to save a day. It's always there; app.js hides it.
    # named per meal for screen readers, like Remove
    set_tacos = '<button type="submit" class="quiet" data-day-set aria-label="Set day for Tacos">'
    assert set_tacos in body
    assert body.count("data-day-set ") == 3
    assert "<noscript>" not in body
    # each row says where it sorts within a day (order added), so app.js can place it
    assert re.search(rf'<li data-rank="0">\s*<a href="/recipe/{tacos}"', body)
    assert re.search(rf'<li data-rank="2">\s*<a href="/recipe/{curry}"', body)
    # app.js builds the copied text (plan included) from the page when Copy is tapped,
    # so the server leaves the box empty
    assert re.search(r"data-notes-text[^>]*readonly[^>]*></textarea>", body)


def test_set_a_meals_day(client, conn):
    tacos = make_recipe(conn, "Tacos")
    recipes.add_to_week(conn, tacos)
    resp = client.post(f"/week/day/{tacos}?next=/week", data={"day": "5"})
    assert resp.status_code == 303 and resp.headers["location"] == "/week"
    assert recipes.week_days(conn) == {tacos: 5}
    fetch = {"X-Requested-With": "fetch"}
    resp = client.post(f"/week/day/{tacos}", data={"day": ""}, headers=fetch)
    assert resp.status_code == 204
    assert recipes.week_days(conn) == {tacos: None}


def test_set_day_rejects_bad_input(client, conn):
    tacos = make_recipe(conn, "Tacos")
    fetch = {"X-Requested-With": "fetch"}
    # Bug: int() also took " 3", "+3", "03" and other scripts' digits ("٣")
    for bad in ("7", "-1", "Monday", "1.5", " 3", "+3", "03", "٣", "3 "):
        resp = client.post(f"/week/day/{tacos}", data={"day": bad}, headers=fetch)
        assert resp.status_code == 400
    # not in this week (or no such recipe)
    assert client.post(f"/week/day/{tacos}", data={"day": "1"}, headers=fetch).status_code == 404
    assert client.post("/week/day/999", data={"day": "1"}, headers=fetch).status_code == 404


def test_toggling_a_meal_off_and_on_from_recipes_starts_with_no_day(client, conn):
    tacos = make_recipe(conn, "Tacos")
    recipes.add_to_week(conn, tacos)
    recipes.set_week_day(conn, tacos, 2)
    client.post(f"/week/remove/{tacos}?next=/")
    client.post(f"/week/add/{tacos}?next=/")
    assert recipes.week_days(conn) == {tacos: None}


def test_day_picker_focus_is_visible():
    # Bug: `.meal-day select { border-color: transparent }` beat `select:focus`, leaving
    # only a faint halo on focus.
    css = (STATIC_DIR / "style.css").read_text()
    assert re.search(
        r"\.meal-day select:focus-visible\s*\{[^}]*outline: 3px solid var\(--focus\)", css
    )


def test_set_day_failure_without_js_is_a_plain_message(client, conn):
    # Bug: without JS, a meal removed in another tab showed the raw JSON error.
    tacos = make_recipe(conn, "Tacos")
    resp = client.post(f"/week/day/{tacos}?next=/week", data={"day": "1"})
    assert resp.status_code == 303 and resp.headers["location"] == "/week?day_failed=gone"
    recipes.add_to_week(conn, tacos)
    body = html.unescape(client.get("/week?day_failed=gone").text)
    assert "Couldn't set that day. The meal may have been taken off this week." in body
    # Bug: a bad day value said the meal had been taken off, though it's right there.
    resp = client.post(f"/week/day/{tacos}?next=/week", data={"day": "Monday"})
    assert resp.headers["location"] == "/week?day_failed=bad"
    body = html.unescape(client.get("/week?day_failed=bad").text)
    assert "Couldn't set that day. Pick one from the list and try again." in body
    assert "taken off" not in body


def test_days_dont_change_the_grocery_list(client, conn):
    # Bug: the list was combined in day order, so picking a day reordered which meals
    # need each item ("Soup, Tacos"), which app.js can't show until a reload.
    tacos = make_recipe(conn, "Tacos")
    soup = recipes.create_recipe(
        conn, Recipe(name="Soup", ingredients=[Ingredient(item="onion", quantity=1)])
    )
    recipes.add_to_week(conn, tacos)
    recipes.add_to_week(conn, soup)
    before = client.get("/week").text.split('class="week-list"')[1]
    recipes.set_week_day(conn, soup, 0)
    after = client.get("/week").text.split('class="week-list"')[1]
    assert '<small class="line-from">Tacos, Soup</small>' in after
    assert before.split("<textarea")[0] == after.split("<textarea")[0]


def test_undo_puts_a_meal_back_on_its_day(client, conn):
    tacos = make_recipe(conn, "Tacos")
    recipes.add_to_week(conn, tacos)
    recipes.set_week_day(conn, tacos, 6)
    resp = client.post(f"/week/remove/{tacos}?next=/week")
    client.post(
        "/week/undo", data={"token": _undo_token(client.get(resp.headers["location"]).text)}
    )
    assert recipes.week_days(conn) == {tacos: 6}


def test_undo_from_before_days_still_works(client, conn, settings):
    # a token made by the previous release holds [recipe_id, added_at] and no days
    tacos = make_recipe(conn, "Tacos")
    serializer = client.app.state.auth.undo_serializer
    token = serializer.dumps({"s": {"meals": [[tacos, "x"]], "checked": []}, "m": "Removed."})
    assert client.post("/week/undo", data={"token": token}).headers["location"] == "/week"
    assert recipes.week_days(conn) == {tacos: None}


def test_undo_token_is_readable_by_the_previous_release(client, conn):
    # After an automatic rollback the old code reads meals as `for rid, added in ...`.
    tacos = make_recipe(conn, "Tacos")
    recipes.add_to_week(conn, tacos)
    recipes.set_week_day(conn, tacos, 4)
    resp = client.post(f"/week/remove/{tacos}?next=/week")
    token = _undo_token(client.get(resp.headers["location"]).text)
    data = client.app.state.auth.undo_serializer.loads(token)
    assert [(int(rid), str(added)) for rid, added in data["s"]["meals"]]
    assert data["s"]["days"] == [[tacos, 4]]


def test_a_bad_day_in_an_undo_token_is_ignored(client, conn):
    tacos = make_recipe(conn, "Tacos")
    serializer = client.app.state.auth.undo_serializer
    s = {"meals": [[tacos, "x"]], "days": [[tacos, 9]], "checked": []}
    token = serializer.dumps({"s": s, "m": "Removed."})
    assert (
        client.post("/week/undo", data={"token": token}).headers["location"]
        == "/week?undo_failed=1"
    )
