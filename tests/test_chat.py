from ai.chat import MAX_CONTEXT_CHARS, MAX_HISTORY, build_system_prompt, to_contents, trim_history


def convo(n: int) -> list[dict]:
    return [
        {"role": "user" if i % 2 == 0 else "assistant", "content": f"tin {i}"}
        for i in range(n)
    ]


def test_trim_limits_length_and_starts_with_user():
    msgs = convo(15)
    kept = trim_history(msgs)
    assert len(kept) <= MAX_HISTORY
    assert kept[0]["role"] == "user"
    assert kept[-1] == msgs[-1]


def test_trim_drops_empty_messages():
    msgs = [{"role": "user", "content": "  "}, {"role": "user", "content": "Câu hỏi"}]
    assert trim_history(msgs) == [{"role": "user", "content": "Câu hỏi"}]


def test_system_prompt_without_context_has_no_document():
    assert "<tai_lieu>" not in build_system_prompt(None)
    assert "<tai_lieu>" not in build_system_prompt("   ")


def test_system_prompt_includes_context():
    assert "nội dung slide" in build_system_prompt("nội dung slide")


def test_context_is_truncated():
    prompt = build_system_prompt("x" * (MAX_CONTEXT_CHARS + 500))
    assert prompt.count("x") == MAX_CONTEXT_CHARS


def test_to_contents_maps_assistant_to_model_role():
    contents = to_contents(convo(2))
    assert [c.role for c in contents] == ["user", "model"]