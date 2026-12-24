"""Speech to text for browsers that can't do it reliably themselves, such as Safari and Firefox.

Chrome and Edge turn speech into text in the browser. Elsewhere the page records the
student while they hold the button and sends the recording here. It is passed on to be
turned into text and then forgotten: nothing is written to disk.
"""

from __future__ import annotations

import base64
import binascii

MAX_BYTES = 3_000_000  # several minutes of compressed speech
KINDS = {"audio/webm": "webm", "audio/mp4": "mp4", "audio/ogg": "ogg", "audio/wav": "wav", "audio/mpeg": "mp3"}
PROBABLY_SILENCE = 0.6  # a second guard: the page already checks for silence before sending


async def transcribe(client, model: str, mime: str, data: str) -> str:
    kind = KINDS.get(mime.split(";")[0].strip().lower())
    if not kind or len(data) > MAX_BYTES * 4 / 3 + 4:
        raise ValueError("unsupported recording")
    try:
        audio = base64.b64decode(data, validate=True)
    except binascii.Error as exc:
        raise ValueError("unreadable recording") from exc
    answer = await client.audio.transcriptions.create(
        model=model, file=(f"speech.{kind}", audio), language="en", temperature=0, response_format="verbose_json", timeout=15
    )
    segments = getattr(answer, "segments", None)
    if segments is None:
        return answer.text.strip()
    return " ".join(s.text.strip() for s in segments if s.no_speech_prob < PROBABLY_SILENCE).strip()
