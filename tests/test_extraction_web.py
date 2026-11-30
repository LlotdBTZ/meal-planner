import json

import httpx2
import pytest

from app.extraction import web
from app.extraction.schema import ExtractionError
from app.extraction.web import fetch_page, find_jsonld_recipe, parse_page

RECIPE = {
    "@type": "Recipe",
    "name": "Chicken Curry",
    "recipeYield": ["4", "4 servings"],
    "image": [{"url": "https://blog/img.jpg"}],
    "recipeIngredient": ["1 lb chicken thighs", "1 can coconut milk", "2 tbsp curry paste"],
    "recipeInstructions": [
        {"@type": "HowToStep", "text": "Brown the chicken."},
        {"@type": "HowToSection", "itemListElement": [{"text": "Add milk &amp; paste."}]},
    ],
}


def page(jsonld=None, body="<p>Hello</p>", og=None):
    head = ""
    if jsonld is not None:
        head += f'<script type="application/ld+json">{json.dumps(jsonld)}</script>'
    if og:
        head += f'<meta property="og:image" content="{og}">'
    return f"<html><head>{head}</head><body>{body}</body></html>"


def test_jsonld_recipe_becomes_clean_text():
    content = parse_page(page(RECIPE, body="<p>Long life story...</p>"))
    assert content.text == (
        "Recipe: Chicken Curry\n"
        "Yield: 4, 4 servings\n"
        "Ingredients:\n"
        "- 1 lb chicken thighs\n"
        "- 1 can coconut milk\n"
        "- 2 tbsp curry paste\n"
        "Instructions:\n"
        "- Brown the chicken.\n"
        "- Add milk & paste."
    )
    assert content.image_url == "https://blog/img.jpg"
    assert "life story" not in content.text


def test_jsonld_inside_graph_and_type_list():
    graph = {"@graph": [{"@type": "WebPage"}, {**RECIPE, "@type": ["Recipe", "Thing"]}]}
    assert find_jsonld_recipe([json.dumps(graph)])["name"] == "Chicken Curry"
    assert find_jsonld_recipe(["not json", json.dumps([RECIPE])])["name"] == "Chicken Curry"
    assert find_jsonld_recipe([json.dumps({"@type": "Article"})]) is None


def test_without_jsonld_uses_visible_text_and_og_image():
    html = page(
        body="<nav>Menu</nav><h1>Soup</h1><script>var x=1</script>"
        "<ul><li>2 cups stock</li><li>1 onion</li></ul><footer>(c)</footer>",
        og="https://blog/og.jpg",
    )
    content = parse_page(html)
    assert content.text == "Soup\n2 cups stock\n1 onion"
    assert content.image_url == "https://blog/og.jpg"
    assert content.truncated is False


def test_long_pages_are_truncated_and_flagged(monkeypatch):

    monkeypatch.setattr(web, "MAX_TEXT_CHARS", 10)
    content = parse_page(page(body="<p>" + "x" * 50 + "</p>"))
    assert len(content.text) == 10
    assert content.truncated is True


def client(handler):
    return httpx2.Client(transport=httpx2.MockTransport(handler))


def test_fetch_page():
    def handler(request):
        assert "meal-planner" in request.headers["user-agent"]
        return httpx2.Response(200, text=page(RECIPE), headers={"content-type": "text/html"})

    assert fetch_page("https://blog/x", client(handler)).text.startswith("Recipe: Chicken Curry")


@pytest.mark.parametrize(
    "response, message",
    [
        (httpx2.Response(404, headers={"content-type": "text/html"}), "error \\(404\\)"),
        (
            httpx2.Response(200, content=b"%PDF", headers={"content-type": "application/pdf"}),
            "isn't a web page",
        ),
    ],
)
def test_fetch_page_errors(response, message):
    with pytest.raises(ExtractionError, match=message):
        fetch_page("https://blog/x", client(lambda r: response))


def test_fetch_page_network_error():
    def handler(request):
        raise httpx2.ConnectError("down")

    with pytest.raises(ExtractionError, match="Couldn't load"):
        fetch_page("https://blog/x", client(handler))


def endless(sent):
    """A body that never ends; `sent` counts the chunks the client actually read."""

    def chunks():
        while True:
            sent.append(1)
            yield b"<p>" + b"x" * 1021 + b"</p>"

    return chunks()


def test_fetch_page_stops_reading_a_body_past_the_limit(monkeypatch):
    # Bug: the whole body was read into memory before its size was checked, so a huge
    # (or endless) page could run the Pi out of memory.
    monkeypatch.setattr(web, "MAX_PAGE_BYTES", 10 * 1024)
    sent: list[int] = []

    def handler(request):
        return httpx2.Response(200, content=endless(sent), headers={"content-type": "text/html"})

    with pytest.raises(ExtractionError, match="too large"):
        fetch_page("https://blog/x", client(handler))
    assert len(sent) <= 12


def test_fetch_page_refuses_a_declared_length_past_the_limit(monkeypatch):
    monkeypatch.setattr(web, "MAX_PAGE_BYTES", 10)
    sent: list[int] = []

    def handler(request):
        headers = {"content-type": "text/html", "content-length": "11"}
        return httpx2.Response(200, content=endless(sent), headers=headers)

    with pytest.raises(ExtractionError, match="too large"):
        fetch_page("https://blog/x", client(handler))
    assert sent == []


@pytest.mark.parametrize(
    "content_type", ["text/html; charset=iso-8859-1", "text/html; charset=not-a-charset"]
)
def test_fetch_page_decodes_the_declared_charset(content_type):
    body = "<p>Crème brûlée</p>".encode("latin-1" if "8859" in content_type else "utf-8")

    def handler(request):
        return httpx2.Response(200, content=body, headers={"content-type": content_type})

    assert fetch_page("https://blog/x", client(handler)).text == "Crème brûlée"


@pytest.mark.parametrize(
    "image, expected",
    [
        ("https://blog/a.jpg", "https://blog/a.jpg"),
        (["https://blog/a.jpg", "https://blog/b.jpg"], "https://blog/a.jpg"),
        ({"@type": "ImageObject", "url": "https://blog/a.jpg"}, "https://blog/a.jpg"),
        # Bug: a url given as a list came back as a list, which crashed saving the photo
        ({"@type": "ImageObject", "url": ["https://blog/a.jpg"]}, "https://blog/a.jpg"),
        ([{"url": "https://blog/a.jpg"}], "https://blog/a.jpg"),
        ({"@type": "ImageObject", "url": 7}, None),
        ([], None),
        ({}, None),
        (42, None),
    ],
)
def test_jsonld_image_is_always_a_string_or_none(image, expected):
    recipe = {"@type": "Recipe", "name": "Soup", "image": image, "recipeIngredient": ["salt"]}
    html = f'<script type="application/ld+json">{json.dumps(recipe)}</script>'
    assert parse_page(html).image_url == expected


def test_jsonld_ingredients_given_as_one_string_stay_one_line():
    # Bug: a string was walked letter by letter, one "- x" line per character.
    recipe = {"@type": "Recipe", "name": "Soup", "recipeIngredient": "2 eggs, 1 cup flour"}
    html = f'<script type="application/ld+json">{json.dumps(recipe)}</script>'
    assert parse_page(html).text == "Recipe: Soup\nIngredients:\n- 2 eggs, 1 cup flour"
