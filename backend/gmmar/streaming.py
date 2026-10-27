"""Release a reply sentence by sentence while the model is still writing it.

The model writes a ``ResponseDraft`` as JSON, and the finished draft goes
through the checks in ``orchestrator._compose`` and may be regenerated. So
only text that those checks would keep is released early:

- only ``acknowledgment``, then ``main_response`` (the first two sections of
  ``compose_message``); suggestions and the question arrive with the final
  reply;
- only complete sentences;
- without self-introductions or "As an AI" caveats (``identity.py``) when
  this turn may not mention them, and without a greeting that would be
  dropped on its own;
- without questions in the acknowledgment, which ``limit_questions`` always
  removes. In the main response a question is dropped when questions are
  not allowed; when one is allowed, release stops at it, because which
  question survives is only known once the draft is complete;
- without a sentence the reply already said (``repetition.repeats_earlier``,
  the rule ``remove_repeats_within_reply`` applies). In Recommend only the
  acknowledgment is released: main-response sentences that restate a
  suggestion are removed, and the suggestions come later in the JSON.

The final, checked reply is always sent afterwards and replaces whatever was
released, so these rules only make that replacement rare and never decide
what is saved. Journaling replies are not streamed (see orchestrator).
"""

from collections.abc import Awaitable, Callable

from .identity import _GREETING_WORD, _SENTENCE_END, _clean_sentence
from .repetition import repeats_earlier


Emit = Callable[[str], Awaitable[None]]

_WHITESPACE = " \t\r\n"
_ESCAPES = {
    '"': '"',
    "\\": "\\",
    "/": "/",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
}


def _skip_whitespace(buffer: str, index: int) -> int:
    while index < len(buffer) and buffer[index] in _WHITESPACE:
        index += 1
    return index


def _read_string(buffer: str, index: int) -> tuple[str, int, bool]:
    """Decode a JSON string starting after its opening quote.

    Returns the text decoded so far, the index after it, and whether the
    closing quote was reached. An escape cut off by the end of the buffer is
    left for the next call.
    """
    out: list[str] = []
    while index < len(buffer):
        char = buffer[index]
        if char == '"':
            return "".join(out), index + 1, True
        if char != "\\":
            out.append(char)
            index += 1
            continue
        if index + 1 >= len(buffer):
            break
        code = buffer[index + 1]
        if code != "u":
            out.append(_ESCAPES.get(code, code))
            index += 2
            continue
        digits = buffer[index + 2:index + 6]
        if len(digits) < 4:
            break
        try:
            point = int(digits, 16)
        except ValueError:
            point = 0xFFFD
        index += 6
        if 0xD800 <= point < 0xDC00:
            # A high surrogate: wait for its low half ("😊").
            if len(buffer) < index + 6:
                index -= 6
                break
            low = buffer[index:index + 6]
            try:
                low_point = int(low[2:], 16) if low.startswith("\\u") else -1
            except ValueError:
                low_point = -1
            if 0xDC00 <= low_point < 0xE000:
                point = 0x10000 + ((point - 0xD800) << 10) + (low_point - 0xDC00)
                index += 6
            else:
                point = 0xFFFD
        out.append(chr(point))
    return "".join(out), index, False


def _skip_value(buffer: str, index: int) -> tuple[int, bool]:
    """Skip a non-string JSON value; returns the index after it and whether it ended."""
    depth = 0
    while index < len(buffer):
        char = buffer[index]
        if char == '"':
            _, index, complete = _read_string(buffer, index + 1)
            if not complete:
                return index, False
            continue
        if char in "[{":
            depth += 1
        elif char in "]}":
            if depth == 0:
                return index, True
            depth -= 1
        elif char == "," and depth == 0:
            return index, True
        index += 1
    return index, False


def partial_fields(buffer: str) -> dict[str, tuple[str | None, bool]]:
    """Read the top-level fields of a JSON object that may be cut off anywhere.

    Maps each field whose value has started to ``(text, complete)``: the
    string decoded so far (``None`` for a value that is not a string, such
    as ``null``) and whether the value has ended.
    """
    fields: dict[str, tuple[str | None, bool]] = {}
    index = _skip_whitespace(buffer, 0)
    if index >= len(buffer) or buffer[index] != "{":
        return fields
    index += 1
    while True:
        index = _skip_whitespace(buffer, index)
        if index >= len(buffer) or buffer[index] == "}":
            return fields
        if buffer[index] == ",":
            index += 1
            continue
        if buffer[index] != '"':
            return fields
        key, index, complete = _read_string(buffer, index + 1)
        if not complete:
            return fields
        index = _skip_whitespace(buffer, index)
        if index >= len(buffer) or buffer[index] != ":":
            return fields
        index = _skip_whitespace(buffer, index + 1)
        if index >= len(buffer):
            return fields
        if buffer[index] == '"':
            value, index, complete = _read_string(buffer, index + 1)
            fields[key] = (value, complete)
        else:
            index, complete = _skip_value(buffer, index)
            fields[key] = (None, complete)
        if not complete:
            return fields


class SentenceStream:
    """Turns the growing JSON of a draft into checked text for the user."""

    def __init__(
        self,
        *,
        emit: Emit,
        strip_identity: bool,
        questions_allowed: bool,
        stream_main_response: bool = True,
    ) -> None:
        self._emit = emit
        self._strip_identity = strip_identity
        self._questions_allowed = questions_allowed
        self._stream_main_response = stream_main_response
        # Sentences kept so far in this pass, for repeats_earlier.
        self._kept: list[str] = []
        self._sent = ""
        self._stopped = False

    @property
    def sent(self) -> str:
        """Everything released so far."""
        return self._sent

    async def feed(self, buffer: str) -> None:
        """Release whatever new text the draft so far allows."""
        if self._stopped:
            return
        text = self._releasable(partial_fields(buffer))
        if text == self._sent:
            return
        if not text.startswith(self._sent):
            # Another model started over after a failure: the final reply
            # will replace what was sent, so release nothing more.
            self._stopped = True
            return
        delta = text[len(self._sent):]
        self._sent = text
        await self._emit(delta)

    def _releasable(self, fields: dict[str, tuple[str | None, bool]]) -> str:
        sections: list[str] = []
        self._kept = []
        acknowledgment = fields.get("acknowledgment")
        if acknowledgment is None:
            # The acknowledgment comes first in the reply; until it is
            # known nothing after it can be released.
            return ""
        text, complete = acknowledgment
        released, stopped = self._release_field(
            text or "",
            complete=complete,
            stop_at_question=False,
        )
        if released:
            sections.append(released)
        main_response = fields.get("main_response")
        if complete and not stopped and main_response is not None and self._stream_main_response:
            text, complete = main_response
            released, _ = self._release_field(
                text or "",
                complete=complete,
                stop_at_question=self._questions_allowed,
            )
            if released:
                sections.append(released)
        return "\n\n".join(sections)

    def _release_field(
        self,
        text: str,
        *,
        complete: bool,
        stop_at_question: bool,
    ) -> tuple[str, bool]:
        """The releasable part of one field, and whether release stopped early."""
        paragraphs: list[str] = []
        kept_count = 0
        stopped = False
        lines = text.split("\n")
        for number, line in enumerate(lines):
            line_complete = complete or number < len(lines) - 1
            if not line.strip():
                if line_complete:
                    paragraphs.append("")
                continue
            sentences = _SENTENCE_END.split(line.strip())
            if not line_complete:
                # The last piece may still be growing.
                sentences = sentences[:-1]
            kept: list[str] = []
            for sentence in sentences:
                if self._strip_identity:
                    sentence = _clean_sentence(sentence)
                    if not sentence:
                        continue
                if sentence.rstrip().endswith("?"):
                    if stop_at_question:
                        stopped = True
                        break
                    # Never kept in the acknowledgment, nor when questions
                    # are not allowed.
                    continue
                if repeats_earlier(sentence, self._kept):
                    continue
                kept.append(sentence)
                self._kept.append(sentence)
            kept_count += len(kept)
            if kept:
                paragraphs.append(" ".join(kept))
            if stopped or not line_complete:
                break
        released = "\n".join(paragraphs).strip()
        if (
            self._strip_identity
            and kept_count == 1
            and _GREETING_WORD.match(released)
        ):
            # A lone "Hello!" is dropped from the final reply; hold it until
            # something follows it. Until then it is not "already said".
            self._kept.pop()
            return "", stopped
        return released, stopped
