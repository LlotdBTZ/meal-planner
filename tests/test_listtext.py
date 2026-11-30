from app.grocery import ListLine
from app.listtext import plan_text, to_notes_text


def line(item, section, *amounts):
    return ListLine(key=item, item=item, section=section, amounts=list(amounts))


LINES = [
    line("beef chuck", "Meat & Seafood", "2 lb"),
    line("onion", "Produce", "1½"),
    line("salt", "Spices"),
    line("garlic", "Produce", "6 cloves"),
    line("mystery", "Not a section", "1"),
]


def test_format_matches_design():
    assert to_notes_text(LINES) == (
        "Produce\n"
        "- 1½ onion\n"
        "- 6 cloves garlic\n"
        "\n"
        "Meat & Seafood\n"
        "- 2 lb beef chuck\n"
        "\n"
        "Spices\n"
        "- salt\n"
        "\n"
        "Other\n"
        "- 1 mystery"
    )


def test_checked_items_are_left_out_and_empty_sections_dropped():
    text = to_notes_text(LINES, checked={"beef chuck", "salt", "onion"})
    assert text == "Produce\n- 6 cloves garlic\n\nOther\n- 1 mystery"


def test_lines_keep_their_order_within_a_section():
    lines = [line("b", "Produce", "1"), line("a", "Produce", "1")]
    assert to_notes_text(lines) == "Produce\n- 1 b\n- 1 a"


def test_nothing_to_buy():
    assert to_notes_text([]) == ""
    assert to_notes_text(LINES, checked={ln.key for ln in LINES}) == ""


def test_plan_lists_meals_by_day():
    meals = [("Tacos", 0), ("Curry", 0), ("Soup", 4), ("Pasta", None)]
    assert plan_text(meals) == "Mon: Tacos, Curry\nFri: Soup\nNo day: Pasta"


def test_no_plan_until_a_meal_has_a_day():
    assert plan_text([("Tacos", None), ("Soup", None)]) == ""
    assert plan_text([]) == ""


def test_plan_goes_above_the_list():
    lines = [line("onion", "Produce", "1")]
    assert to_notes_text(lines, plan="Mon: Tacos") == "Mon: Tacos\n\nProduce\n- 1 onion"
    # Bug: everything ticked copied the plan alone, so "Nothing to copy" never showed.
    # The plan only comes with a list.
    assert to_notes_text(lines, {"onion"}, plan="Mon: Tacos") == ""
