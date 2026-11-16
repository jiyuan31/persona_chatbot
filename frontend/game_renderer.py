from typing import Any

import chainlit as cl


async def render_game_view(
    view: dict[str, Any],
    *,
    status: str = "active",
) -> dict[str, Any] | None:
    content_parts = []
    if view.get("progress_text"):
        content_parts.append(f"**{view['progress_text']}**")
    if view.get("title"):
        content_parts.append(f"## {view['title']}")
    # The last move's result now comes apart from the message: shown first, as
    # it was when the backend joined the two.
    if view.get("feedback"):
        content_parts.append(view["feedback"])
    content_parts.append(view["message"])

    elements = []
    view_type = view["type"]
    if view_type == "card_grid":
        card_options = [
            option
            for option in view.get("options", [])
            if option["id"] != "continue"
        ]
        for option in card_options:
            if option.get("image_url"):
                elements.append(
                    cl.Image(
                        name=option.get("description") or option["label"],
                        url=option["image_url"],
                        display="inline",
                    )
                )
        if elements:
            await cl.Message(
                content="  ".join(
                    option["label"] for option in card_options
                ),
                elements=elements,
            ).send()

        content = "\n\n".join(content_parts)
        if status == "paused":
            result = await cl.AskActionMessage(
                content=content,
                actions=[
                    cl.Action(
                        name="game_resume",
                        label="Resume",
                        payload={"type": "resume"},
                    ),
                    cl.Action(
                        name="game_end_paused",
                        label="End game",
                        payload={"type": "end"},
                    ),
                ],
                timeout=600,
            ).send()
            return result.get("payload") if result else None

        actions = [
            cl.Action(
                name="game_continue_matching",
                label=option["label"],
                payload={"type": "choose", "option_id": option["id"]},
            )
            for option in view.get("options", [])
            if option["id"] == "continue"
        ]
        if not actions:
            actions.extend(
                cl.Action(
                    name="game_choose_card",
                    label=option["label"],
                    payload={"type": "choose", "option_id": option["id"]},
                )
                for option in card_options
                if not (
                    option.get("description", "").startswith(
                        ("Selected.", "Matched.")
                    )
                )
            )
        if view.get("can_pause", True):
            actions.append(
                cl.Action(
                    name="game_pause",
                    label="Pause",
                    payload={"type": "pause"},
                )
            )
        if view.get("can_end", True):
            actions.append(
                cl.Action(
                    name="game_end",
                    label="End game",
                    payload={"type": "end"},
                )
            )
        result = await cl.AskActionMessage(
            content=content,
            actions=actions,
            timeout=600,
        ).send()
        return result.get("payload") if result else None

    if view.get("image_url"):
        elements.append(
            cl.Image(
                name=view.get("image_alt") or "Game image",
                url=view["image_url"],
                display="inline",
            )
        )
    for option in view.get("options", []):
        if option.get("image_url"):
            elements.append(
                cl.Image(
                    name=option.get("label") or option.get("id", "Choice image"),
                    url=option["image_url"],
                    display="inline",
                )
            )
    content = "\n\n".join(content_parts)
    content = "\n\n".join(content_parts)
    if view_type in {"message", "summary"}:
        await cl.Message(content=content, elements=elements).send()
        return None

    if elements:
        image_labels = [
            option["label"]
            for option in view.get("options", [])
            if option.get("image_url") and option.get("label")
        ]
        await cl.Message(
            content="\n".join(image_labels) or "Game image",
            elements=elements,
        ).send()

    if status == "paused":
        result = await cl.AskActionMessage(
            content=content,
            actions=[
                cl.Action(
                    name="game_resume",
                    label="Resume",
                    payload={"type": "resume"},
                ),
                cl.Action(
                    name="game_end_paused",
                    label="End game",
                    payload={"type": "end"},
                ),
            ],
            timeout=600,
        ).send()
        return result.get("payload") if result else None

    if view_type in {"choice", "image_choice"}:
        actions = [
            cl.Action(
                name="game_choose",
                label=option["label"],
                payload={
                    "type": "choose",
                    "option_id": option["id"],
                },
            )
            for option in view.get("options", [])
        ]
        if view.get("can_skip", True):
            actions.append(
                cl.Action(
                    name="game_skip",
                    label="Skip",
                    payload={"type": "skip"},
                )
            )
        if view.get("can_pause", True):
            actions.append(
                cl.Action(
                    name="game_pause",
                    label="Pause",
                    payload={"type": "pause"},
                )
            )
        if view.get("can_end", True):
            actions.append(
                cl.Action(
                    name="game_end",
                    label="End game",
                    payload={"type": "end"},
                )
            )
        result = await cl.AskActionMessage(
            content=content,
            actions=actions,
            timeout=600,
        ).send()
        return result.get("payload") if result else None

    if view_type == "text_input":
        result = await cl.AskUserMessage(
            content=content,
            timeout=600,
        ).send()
        if result is None:
            return None
        return {
            "type": "submit_text",
            "text": result.get("output", ""),
        }

    raise ValueError(f"Unsupported game view type: {view_type}")