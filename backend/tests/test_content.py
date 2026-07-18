from app.agents.content import as_text


def test_plain_string_passes_through():
    assert as_text("hello") == "hello"


def test_none_becomes_empty_string():
    assert as_text(None) == ""


def test_text_blocks_are_joined():
    blocks = [{"type": "text", "text": "Bonjour"}, {"type": "text", "text": " monde"}]
    assert as_text(blocks) == "Bonjour monde"


def test_thinking_blocks_are_dropped():
    """Raw chain-of-thought must never reach customer-visible output."""
    blocks = [
        {"type": "thinking", "thinking": "Let me reason step by step..."},
        {"type": "text", "text": "Paris"},
    ]
    assert as_text(blocks) == "Paris"


def test_thinking_only_response_yields_empty_not_a_dict_repr():
    """The exact glm-5.2 failure: str() would have produced "[{'type':...".
    Verified live -- scaleway/glm-5.2 returns LIST/thinking."""
    blocks = [{"type": "thinking", "thinking": "reasoning only"}]
    result = as_text(blocks)
    assert result == ""
    assert "type" not in result and "{" not in result


def test_bare_strings_inside_a_list_are_kept():
    assert as_text(["a", "b"]) == "ab"


def test_unknown_block_shape_does_not_crash():
    assert as_text([{"unexpected": "shape"}]) == ""


def test_concatenation_that_used_to_raise_typeerror():
    """deep_research.py:698 did `full_response.content + token`. With list
    content that is TypeError; through as_text it is string concatenation."""
    content = [{"type": "text", "text": "partial"}]
    assert as_text(content) + "-more" == "partial-more"
