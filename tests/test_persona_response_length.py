from backend.persona.renderer import render_persona_instruction


def test_response_length_prompt_caps_are_explicit():
    short = render_persona_instruction({"response_length": "short"})
    balanced = render_persona_instruction({"response_length": "balanced"})
    detailed = render_persona_instruction({"response_length": "detailed"})

    assert "Respond in up to 50 words." in short
    assert "Respond in up to 100 words." in balanced
    assert "Respond in up to 200 words." in detailed
