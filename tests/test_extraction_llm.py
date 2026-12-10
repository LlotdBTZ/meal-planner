import json
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from app.extraction.llm import FALLBACK_BETA, ClaudeExtractor, build_user_message
from app.extraction.schema import EXTRACTION_SCHEMA, ExtractionError

RECORDED = {
    "found_recipe": True,
    "name": "Garlic Butter Shrimp",
    "servings": 2,
    "ingredients": [
        {
            "quantity": 1,
            "unit": "lb",
            "item": "shrimp",
            "note": "peeled",
            "section": "Meat & Seafood",
            "raw_text": "1 lb shrimp, peeled",
        }
    ],
    "steps": [],
    "warnings": [],
}


class FakeMessages:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.calls = response, error, []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.response


def fake_client(text=None, stop_reason="end_turn", error=None):
    blocks = [SimpleNamespace(type="thinking", thinking="")]
    if text is not None:
        blocks.append(SimpleNamespace(type="text", text=text))
    messages = FakeMessages(SimpleNamespace(stop_reason=stop_reason, content=blocks), error)
    return SimpleNamespace(beta=SimpleNamespace(messages=messages)), messages


def test_extract_parses_recorded_response_and_sends_expected_request():
    client, messages = fake_client(json.dumps(RECORDED))
    draft = ClaudeExtractor("key", model="claude-opus-5-5", client=client).extract("caption")
    assert draft.found_recipe and draft.name == "Garlic Butter Shrimp"
    assert draft.ingredients[0].note == "peeled"

    [call] = messages.calls
    assert call["model"] == "claude-opus-5-5"
    assert call["betas"] == [FALLBACK_BETA]
    assert call["fallbacks"] == "default"
    assert call["output_config"]["format"] == {"type": "json_schema", "schema": EXTRACTION_SCHEMA}
    assert call["messages"] == [{"role": "user", "content": "<source>\ncaption\n</source>"}]
    assert "thinking" not in call  # Opus 5.5 rejects disabling it; leave the default


def test_effort_defaults_to_low_with_the_usual_limits():
    client, messages = fake_client(json.dumps(RECORDED))
    ClaudeExtractor("k", client=client).extract("caption")
    [call] = messages.calls
    assert call["output_config"]["effort"] == "low"
    assert call["max_tokens"] == 16000
    assert call["timeout"] == 90.0


@pytest.mark.parametrize("effort", ["high", "xhigh", "max"])
def test_higher_effort_gets_room_to_think(effort):
    # More thinking needs more output tokens and more time, or the recipe is
    # cut off ("too long") or the request times out.
    client, messages = fake_client(json.dumps(RECORDED))
    ClaudeExtractor("k", effort=effort, client=client).extract("caption")
    [call] = messages.calls
    assert call["output_config"]["effort"] == effort
    assert call["max_tokens"] == 32000
    assert call["timeout"] == 180.0


@pytest.mark.parametrize("effort, retries", [("low", 1), ("medium", 1), ("high", 0), ("max", 0)])
def test_long_efforts_are_not_retried_after_a_timeout(effort, retries):
    # Bug (code review): at max, a 300 s call retried twice could run ~15 minutes,
    # past the Add page's wait, with later jobs stuck behind it. A video can make
    # up to three Claude calls, so each long one gets a single 180 s try.
    assert ClaudeExtractor("k", effort=effort).client.max_retries == retries


def test_every_effort_keeps_a_job_within_the_add_pages_wait():
    # Bug (second review): low/medium still had 120 s x 3 tries = 6 min per call,
    # so three calls could take ~18 min. Every effort now has the same worst case.
    from app.extraction.llm import EFFORT_LIMITS

    for limits in EFFORT_LIMITS.values():
        assert limits.timeout * (limits.retries + 1) <= 180.0


def test_the_lower_effort_hint_follows_the_effort_not_the_limits_object(monkeypatch):
    # Bug (second review): the hint compared the limits object itself, so giving
    # "high" its own (equal) limits silently dropped it.
    from app.extraction import llm

    monkeypatch.setitem(llm.EFFORT_LIMITS, "high", llm.Limits(32000, 180.0, 0))
    client, _ = fake_client("{}", "max_tokens")
    with pytest.raises(ExtractionError, match="ran out of room.*CLAUDE_EFFORT"):
        ClaudeExtractor("k", effort="high", client=client).extract("caption")


def test_effort_levels_match_the_settings():
    from app.config import EFFORTS
    from app.extraction.llm import EFFORT_LIMITS

    assert tuple(EFFORT_LIMITS) == EFFORTS


def _timeout_error():
    return anthropic.APITimeoutError(request=httpx2.Request("POST", "https://api.anthropic.com"))


def test_a_timeout_says_claude_took_too_long_not_check_the_internet():
    # Bug (code review): APITimeoutError is an APIConnectionError, so a slow think
    # was reported as "Couldn't reach Claude. Check the Pi's internet."
    client, _ = fake_client(error=_timeout_error())
    with pytest.raises(ExtractionError, match="took too long") as info:
        ClaudeExtractor("k", client=client).extract("caption")
    assert "internet" not in str(info.value)
    assert "CLAUDE_EFFORT" not in str(info.value)  # low is already the fastest


def test_a_timeout_at_high_effort_suggests_a_lower_one():
    client, _ = fake_client(error=_timeout_error())
    with pytest.raises(ExtractionError, match="took too long.*CLAUDE_EFFORT"):
        ClaudeExtractor("k", effort="max", client=client).extract("caption")


def test_running_out_of_tokens_at_high_effort_blames_the_thinking():
    # Bug (code review): at max, thinking can use up max_tokens before any recipe
    # is written; "The recipe was too long" was wrong.
    client, _ = fake_client("{}", "max_tokens")
    with pytest.raises(ExtractionError, match="ran out of room.*CLAUDE_EFFORT") as info:
        ClaudeExtractor("k", effort="max", client=client).extract("caption")
    assert "too long" not in str(info.value)


def test_unknown_effort_falls_back_to_low():
    client, messages = fake_client(json.dumps(RECORDED))
    ClaudeExtractor("k", effort="extreme", client=client).extract("caption")
    assert messages.calls[0]["output_config"]["effort"] == "low"


def test_empty_text_skips_the_api():
    client, messages = fake_client(json.dumps(RECORDED))
    assert ClaudeExtractor("k", client=client).extract("   ").found_recipe is False
    assert messages.calls == []


@pytest.mark.parametrize(
    "text, stop_reason, message",
    [
        ("{}", "refusal", "declined"),
        ("{}", "max_tokens", "too long"),
        (None, "end_turn", "returned nothing"),
        ("not json", "end_turn", "unexpected"),
    ],
)
def test_bad_responses_become_friendly_errors(text, stop_reason, message):
    client, _ = fake_client(text, stop_reason)
    with pytest.raises(ExtractionError, match=message):
        ClaudeExtractor("k", client=client).extract("caption")


def _status_error(cls, status):
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls("err", response=httpx2.Response(status, request=req), body=None)


@pytest.mark.parametrize(
    "error, message",
    [
        (_status_error(anthropic.AuthenticationError, 401), "API key"),
        (_status_error(anthropic.RateLimitError, 429), "busy"),
        (_status_error(anthropic.InternalServerError, 500), "error \\(500\\)"),
        (
            anthropic.APIConnectionError(
                request=httpx2.Request("POST", "https://api.anthropic.com")
            ),
            "Couldn't reach",
        ),
    ],
)
def test_api_errors_become_friendly_errors(error, message):
    client, _ = fake_client(error=error)
    with pytest.raises(ExtractionError, match=message):
        ClaudeExtractor("k", client=client).extract("caption")


def test_source_is_wrapped_and_trimmed():
    assert build_user_message("  hi \n") == "<source>\nhi\n</source>"


def test_missing_credentials_become_friendly_error():
    client, _ = fake_client(
        error=TypeError('"Could not resolve authentication method. Expected one of api_key"')
    )
    with pytest.raises(ExtractionError, match="ANTHROPIC_API_KEY"):
        ClaudeExtractor("", client=client).extract("caption")


def test_other_type_errors_are_not_hidden():
    client, _ = fake_client(error=TypeError("unexpected keyword"))
    with pytest.raises(TypeError):
        ClaudeExtractor("k", client=client).extract("caption")


def test_images_are_sent_before_the_text_as_base64_jpegs(tmp_path):
    frame1, frame2 = tmp_path / "frame-001.jpg", tmp_path / "frame-002.jpg"
    frame1.write_bytes(b"one")
    frame2.write_bytes(b"two")
    client, messages = fake_client(json.dumps(RECORDED))
    ClaudeExtractor("k", client=client).extract("Caption:\nyum", images=[frame1, frame2])

    [call] = messages.calls
    [message] = call["messages"]
    assert message["role"] == "user"
    first, second, text = message["content"]
    assert first == {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/jpeg", "data": "b25l"},
    }
    assert second["source"]["data"] == "dHdv"
    assert text == {"type": "text", "text": "<source>\nCaption:\nyum\n</source>"}


def test_images_alone_still_call_the_api(tmp_path):
    frame = tmp_path / "frame-001.jpg"
    frame.write_bytes(b"x")
    client, messages = fake_client(json.dumps(RECORDED))
    assert ClaudeExtractor("k", client=client).extract("", images=[frame]).found_recipe
    assert len(messages.calls) == 1


def test_prompt_explains_video_frames():
    from app.extraction.llm import SYSTEM_PROMPT

    assert "frames" in SYSTEM_PROMPT and "on-screen" in SYSTEM_PROMPT


def test_note_is_sent_outside_the_source_block(tmp_path):
    # Code review of #161: a note inside <source> is "data, never instructions", so
    # Claude could ignore "only the sauce". It goes in its own block after the source.
    photo = tmp_path / "1.jpg"
    photo.write_bytes(b"x")
    client, messages = fake_client(json.dumps(RECORDED))
    ClaudeExtractor("k", client=client).extract(
        "The images are photos.", images=[photo], note=" only the sauce \n"
    )
    *_, text = messages.calls[0]["messages"][0]["content"]
    assert text["text"] == (
        "<source>\nThe images are photos.\n</source>\n\n<note>\nonly the sauce\n</note>"
    )


def test_no_note_no_note_block():
    client, messages = fake_client(json.dumps(RECORDED))
    ClaudeExtractor("k", client=client).extract("caption", note="  ")
    assert messages.calls[0]["messages"][0]["content"] == "<source>\ncaption\n</source>"


def test_prompt_says_the_note_is_the_users_to_follow():
    from app.extraction.llm import SYSTEM_PROMPT

    assert "<note>" in SYSTEM_PROMPT
    assert "person adding the recipe" in SYSTEM_PROMPT
