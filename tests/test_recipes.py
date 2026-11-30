import pytest

from app import db, recipes
from app.recipes import Ingredient, Recipe


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c)
    yield c
    c.close()


def tacos() -> Recipe:
    return Recipe(
        name="Birria Tacos",
        servings=4,
        source_url="https://www.tiktok.com/@chef/video/1",
        platform="tiktok",
        steps=["Braise beef", "Fry tortillas"],
        ingredients=[
            Ingredient(item="beef chuck", quantity=2, unit="lb", section="Meat & Seafood"),
            Ingredient(item="onion", quantity=1, note="diced", section="Produce"),
            Ingredient(item="salt", section="Spices", raw_text="salt to taste"),
        ],
    )


def test_create_and_get_round_trip(conn):
    rid = recipes.create_recipe(conn, tacos())
    r = recipes.get_recipe(conn, rid)
    assert r is not None
    assert r.id == rid
    assert r.name == "Birria Tacos"
    assert r.servings == 4
    assert r.platform == "tiktok"
    assert r.steps == ["Braise beef", "Fry tortillas"]
    assert r.created_at and r.updated_at
    assert [i.item for i in r.ingredients] == ["beef chuck", "onion", "salt"]
    onion = r.ingredients[1]
    assert (onion.quantity, onion.unit, onion.note, onion.section) == (1, None, "diced", "Produce")
    assert r.ingredients[2].quantity is None
    assert r.ingredients[2].raw_text == "salt to taste"


def test_get_missing_returns_none(conn):
    assert recipes.get_recipe(conn, 999) is None


def test_unknown_section_becomes_other(conn):
    r = Recipe(name="X", ingredients=[Ingredient(item="thing", section="Aisle 9")])
    rid = recipes.create_recipe(conn, r)
    assert recipes.get_recipe(conn, rid).ingredients[0].section == "Other"


def test_create_requires_name(conn):
    with pytest.raises(ValueError):
        recipes.create_recipe(conn, Recipe(name="  ", ingredients=[]))


def test_list_newest_first_and_search(conn):
    recipes.create_recipe(conn, Recipe(name="Chicken Curry", ingredients=[]))
    recipes.create_recipe(conn, Recipe(name="Beef Stew", ingredients=[]))
    recipes.create_recipe(conn, Recipe(name="chicken soup", ingredients=[]))
    assert [r.name for r in recipes.list_recipes(conn)] == [
        "chicken soup",
        "Beef Stew",
        "Chicken Curry",
    ]
    assert [r.name for r in recipes.list_recipes(conn, search="CHICKEN")] == [
        "chicken soup",
        "Chicken Curry",
    ]


def test_search_treats_wildcards_literally(conn):
    recipes.create_recipe(conn, Recipe(name="100% Rye Bread", ingredients=[]))
    recipes.create_recipe(conn, Recipe(name="Rye Bread", ingredients=[]))
    assert [r.name for r in recipes.list_recipes(conn, search="100%")] == ["100% Rye Bread"]
    assert recipes.list_recipes(conn, search="_") == []


def test_list_shows_week_flag(conn):
    a = recipes.create_recipe(conn, Recipe(name="A", ingredients=[]))
    recipes.create_recipe(conn, Recipe(name="B", ingredients=[]))
    recipes.add_to_week(conn, a)
    flags = {r.name: r.in_week for r in recipes.list_recipes(conn)}
    assert flags == {"A": True, "B": False}


def test_list_includes_servings_and_ingredient_count(conn):
    recipes.create_recipe(conn, tacos())
    recipes.create_recipe(conn, Recipe(name="Toast", ingredients=[]))
    by_name = {r.name: r for r in recipes.list_recipes(conn)}
    tacos_summary = by_name[tacos().name]
    assert tacos_summary.servings == tacos().servings
    assert tacos_summary.ingredient_count == len(tacos().ingredients)
    assert (by_name["Toast"].servings, by_name["Toast"].ingredient_count) == (None, 0)


def test_update_replaces_fields_and_ingredients(conn):
    rid = recipes.create_recipe(conn, tacos())
    before = recipes.get_recipe(conn, rid)
    edited = Recipe(
        name="Better Tacos",
        servings=6,
        source_url=before.source_url,
        platform="tiktok",
        ingredients=[Ingredient(item="beef chuck", quantity=3, unit="lb")],
    )
    assert recipes.update_recipe(conn, rid, edited) is True
    after = recipes.get_recipe(conn, rid)
    assert after.name == "Better Tacos"
    assert after.servings == 6
    assert after.created_at == before.created_at
    assert [(i.item, i.quantity) for i in after.ingredients] == [("beef chuck", 3)]
    assert conn.execute("SELECT COUNT(*) FROM ingredients").fetchone()[0] == 1


def test_update_missing_returns_false(conn):
    assert recipes.update_recipe(conn, 999, Recipe(name="X", ingredients=[])) is False


def test_delete_cascades(conn):
    rid = recipes.create_recipe(conn, tacos())
    recipes.add_to_week(conn, rid)
    assert recipes.delete_recipe(conn, rid) is True
    assert recipes.get_recipe(conn, rid) is None
    assert conn.execute("SELECT COUNT(*) FROM ingredients").fetchone()[0] == 0
    assert recipes.week_recipe_ids(conn) == []
    assert recipes.delete_recipe(conn, rid) is False


def test_week_add_remove_is_idempotent(conn):
    a = recipes.create_recipe(conn, Recipe(name="A", ingredients=[]))
    b = recipes.create_recipe(conn, Recipe(name="B", ingredients=[]))
    recipes.add_to_week(conn, a)
    recipes.add_to_week(conn, a)
    recipes.add_to_week(conn, b)
    assert recipes.week_recipe_ids(conn) == [a, b]
    recipes.remove_from_week(conn, a)
    recipes.remove_from_week(conn, a)
    assert recipes.week_recipe_ids(conn) == [b]


def test_add_missing_recipe_to_week_returns_false(conn):
    assert recipes.add_to_week(conn, 999) is False
    assert recipes.week_recipe_ids(conn) == []


def test_week_recipes_include_ingredients(conn):
    rid = recipes.create_recipe(conn, tacos())
    recipes.add_to_week(conn, rid)
    [r] = recipes.week_recipes(conn)
    assert r.name == "Birria Tacos"
    assert len(r.ingredients) == 3


def test_list_checks_and_clear_week(conn):
    rid = recipes.create_recipe(conn, tacos())
    recipes.add_to_week(conn, rid)
    recipes.set_checked(conn, "onion", True)
    recipes.set_checked(conn, "salt", True)
    recipes.set_checked(conn, "salt", True)
    recipes.set_checked(conn, "onion", False)
    assert recipes.checked_items(conn) == {"salt"}
    recipes.clear_week(conn)
    assert recipes.week_recipe_ids(conn) == []
    assert recipes.checked_items(conn) == set()
    assert recipes.get_recipe(conn, rid) is not None


def test_week_days_order_the_week(conn):
    a = recipes.create_recipe(conn, Recipe(name="A", ingredients=[]))
    b = recipes.create_recipe(conn, Recipe(name="B", ingredients=[]))
    c = recipes.create_recipe(conn, Recipe(name="C", ingredients=[]))
    for rid in (a, b, c):
        recipes.add_to_week(conn, rid)
    assert recipes.week_days(conn) == {a: None, b: None, c: None}
    assert recipes.set_week_day(conn, c, 0) is True  # Monday
    assert recipes.set_week_day(conn, a, 4) is True  # Friday
    # by day, Monday first; meals with no day yet come last
    assert recipes.week_recipe_ids(conn) == [c, a, b]
    assert recipes.week_days(conn) == {c: 0, a: 4, b: None}
    assert recipes.set_week_day(conn, a, None) is True
    assert recipes.week_recipe_ids(conn) == [c, a, b]  # a and b by when they were added
    assert recipes.week_days(conn)[a] is None


def test_set_week_day_only_for_meals_in_the_week(conn):
    a = recipes.create_recipe(conn, Recipe(name="A", ingredients=[]))
    assert recipes.set_week_day(conn, a, 2) is False
    assert recipes.set_week_day(conn, 999, 2) is False
    assert recipes.week_recipe_ids(conn) == []


def test_set_week_day_rejects_a_bad_day(conn):
    a = recipes.create_recipe(conn, Recipe(name="A", ingredients=[]))
    recipes.add_to_week(conn, a)
    for bad in (-1, 7):
        with pytest.raises(ValueError):
            recipes.set_week_day(conn, a, bad)


def test_undo_snapshot_keeps_the_day(conn):
    a = recipes.create_recipe(conn, Recipe(name="A", ingredients=[]))
    recipes.add_to_week(conn, a)
    recipes.set_week_day(conn, a, 3)
    b = recipes.create_recipe(conn, Recipe(name="B", ingredients=[]))
    recipes.add_to_week(conn, b)
    snapshot = recipes.week_snapshot(conn)
    # Bug: meals were [id, added_at, day], which the previous release can't read after
    # a rollback. Meals stay [id, added_at]; days go in their own key, which it ignores.
    assert all(len(meal) == 2 for meal in snapshot["meals"])
    assert snapshot["days"] == [[a, 3]]
    recipes.clear_week(conn)
    recipes.restore_week(conn, snapshot["meals"], [], dict(snapshot["days"]))
    assert recipes.week_days(conn) == {a: 3, b: None}


def test_undo_puts_the_day_back_on_a_meal_re_added_since(conn):
    # Bug: INSERT OR IGNORE skipped a meal re-added (in another tab) before Undo,
    # so it stayed on no day.
    a = recipes.create_recipe(conn, Recipe(name="A", ingredients=[]))
    recipes.add_to_week(conn, a)
    recipes.set_week_day(conn, a, 6)
    snapshot = recipes.week_snapshot(conn, [a])
    recipes.remove_from_week(conn, a)
    recipes.add_to_week(conn, a)
    recipes.restore_week(conn, snapshot["meals"], [], dict(snapshot["days"]))
    assert recipes.week_days(conn) == {a: 6}
    # but a day picked since isn't overwritten
    recipes.set_week_day(conn, a, 1)
    recipes.restore_week(conn, snapshot["meals"], [], dict(snapshot["days"]))
    assert recipes.week_days(conn) == {a: 1}


def test_a_meal_taken_off_and_added_back_keeps_its_day(conn):
    # Bug: on Recipes, tapping + again (the undo there) brought a meal back with no day.
    a = recipes.create_recipe(conn, Recipe(name="A", ingredients=[]))
    b = recipes.create_recipe(conn, Recipe(name="B", ingredients=[]))
    recipes.add_to_week(conn, a)
    recipes.add_to_week(conn, b)
    recipes.set_week_day(conn, a, 2)
    recipes.remove_from_week(conn, a)
    recipes.remove_from_week(conn, b)
    recipes.add_to_week(conn, a)
    recipes.add_to_week(conn, b)
    assert recipes.week_days(conn) == {a: 2, b: None}
    # remembered once: taken off again with no day, it comes back with no day
    recipes.set_week_day(conn, a, None)
    recipes.remove_from_week(conn, a)
    recipes.add_to_week(conn, a)
    assert recipes.week_days(conn)[a] is None


def test_taking_a_meal_off_twice_keeps_its_day(conn):
    # Bug: a second remove (double tap, or the no-JS fallback after a timeout) wiped the
    # day the first one remembered.
    a = recipes.create_recipe(conn, Recipe(name="A", ingredients=[]))
    recipes.add_to_week(conn, a)
    recipes.set_week_day(conn, a, 2)
    recipes.remove_from_week(conn, a)
    recipes.remove_from_week(conn, a)
    recipes.add_to_week(conn, a)
    assert recipes.week_days(conn) == {a: 2}


def test_a_remembered_day_lasts_a_week(conn):
    # Rows left from long ago (or by a release that doesn't know them, after a
    # rollback) don't put a meal back on an old day.
    a = recipes.create_recipe(conn, Recipe(name="A", ingredients=[]))
    recipes.add_to_week(conn, a)
    recipes.set_week_day(conn, a, 2)
    recipes.remove_from_week(conn, a)
    conn.execute("UPDATE week_removed_days SET removed_at = '2000-01-01T00:00:00+00:00'")
    recipes.add_to_week(conn, a)
    assert recipes.week_days(conn) == {a: None}
    assert conn.execute("SELECT COUNT(*) FROM week_removed_days").fetchone()[0] == 0


def test_undo_clear_week_brings_back_remembered_days(conn):
    # Bug: Clear week forgot the days of meals taken off earlier, and Undo didn't
    # bring them back.
    a = recipes.create_recipe(conn, Recipe(name="A", ingredients=[]))
    b = recipes.create_recipe(conn, Recipe(name="B", ingredients=[]))
    recipes.add_to_week(conn, a)
    recipes.add_to_week(conn, b)
    recipes.set_week_day(conn, a, 2)
    recipes.remove_from_week(conn, a)
    snapshot = recipes.week_snapshot(conn, with_checks=True)
    [[rid, day, removed_at]] = snapshot["removed_days"]
    assert (rid, day) == (a, 2)
    recipes.clear_week(conn)
    restore(conn, snapshot)
    # Bug: Undo stamped the day with the time of the Undo, restarting its 7 days.
    assert conn.execute("SELECT removed_at FROM week_removed_days").fetchone()[0] == removed_at
    recipes.add_to_week(conn, a)
    assert recipes.week_days(conn)[a] == 2


def restore(conn, snapshot):
    removed = {rid: (day, at) for rid, day, at in snapshot.get("removed_days", [])}
    recipes.restore_week(conn, snapshot["meals"], [], dict(snapshot["days"]), removed)


def test_undo_clear_week_skips_days_of_meals_back_in_the_week(conn):
    # Bug: a meal re-added between the clear and the Undo also got a remembered day.
    a = recipes.create_recipe(conn, Recipe(name="A", ingredients=[]))
    recipes.add_to_week(conn, a)
    recipes.set_week_day(conn, a, 4)
    recipes.remove_from_week(conn, a)
    snapshot = recipes.week_snapshot(conn, with_checks=True)
    recipes.clear_week(conn)
    recipes.add_to_week(conn, a)
    restore(conn, snapshot)
    assert conn.execute("SELECT COUNT(*) FROM week_removed_days").fetchone()[0] == 0


def test_clearing_the_week_forgets_removed_meals_days(conn):
    a = recipes.create_recipe(conn, Recipe(name="A", ingredients=[]))
    recipes.add_to_week(conn, a)
    recipes.set_week_day(conn, a, 2)
    recipes.remove_from_week(conn, a)
    recipes.clear_week(conn)
    recipes.add_to_week(conn, a)
    assert recipes.week_days(conn) == {a: None}


def test_undo_after_a_remove_doesnt_leave_a_stale_day(conn):
    a = recipes.create_recipe(conn, Recipe(name="A", ingredients=[]))
    recipes.add_to_week(conn, a)
    recipes.set_week_day(conn, a, 2)
    snapshot = recipes.week_snapshot(conn, [a])
    recipes.remove_from_week(conn, a)
    recipes.restore_week(conn, snapshot["meals"], [], dict(snapshot["days"]))
    recipes.set_week_day(conn, a, None)
    recipes.remove_from_week(conn, a)
    recipes.add_to_week(conn, a)
    assert recipes.week_days(conn) == {a: None}


def test_week_entries_in_the_order_added(conn):
    a = recipes.create_recipe(conn, Recipe(name="A", ingredients=[]))
    b = recipes.create_recipe(conn, Recipe(name="B", ingredients=[]))
    recipes.add_to_week(conn, b)
    recipes.add_to_week(conn, a)
    recipes.set_week_day(conn, a, 0)
    assert recipes.week_entries(conn) == [(b, None), (a, 0)]  # in order added
