from backend.persona.renderer import render_persona_instruction


def test_response_length_prompt_caps_are_explicit():
    short = render_persona_instruction({"response_length": "short"})
    balanced = render_persona_instruction({"response_length": "balanced"})
    detailed = render_persona_instruction({"response_length": "detailed"})

    assert "never more than 50" in short
    assert "never more than 100" in balanced
    assert "never more than 180" in detailed
