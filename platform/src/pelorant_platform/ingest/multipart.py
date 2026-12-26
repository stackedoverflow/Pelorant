"""Reads a `multipart/form-data` upload, up to a size limit."""

import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from pelorant_platform.core.errors import Invalid
from pelorant_platform.parse.sniff import MAX_BYTES

_OVERHEAD = 64 * 1024  # room for the other fields and the part headers


@dataclass
class Form:
    fields: dict[str, list[str]] = field(default_factory=dict)
    filename: str = ""
    file: bytes | None = None

    def first(self, name: str) -> str | None:
        values = self.fields.get(name)
        return values[0].strip() or None if values else None


class TooLarge(Invalid):
    status = 413
    code = "too_large"
    message = "The file is over 50 MB. Split it or make it smaller."


async def read_form(content_type: str, stream: AsyncIterator[bytes]) -> Form:
    boundary = re.search(
        r'^multipart/form-data;.*\bboundary="?([\w\'()+,\-./:=? ]{1,70}?)"?\s*(;|$)', content_type
    )
    if boundary is None:
        raise Invalid("Send the file as multipart/form-data.")
    body = bytearray(b"\r\n")
    async for part in stream:
        body += part
        if len(body) > MAX_BYTES + _OVERHEAD:
            raise TooLarge
    marker = b"\r\n--" + boundary[1].encode()
    pieces = bytes(body).split(marker)
    # Nothing but a closing marker may end the body, or the upload was cut short.
    if len(pieces) < 3 or not pieces[-1].startswith(b"--"):
        raise Invalid("The upload arrived incomplete. Send it again.")
    form = Form()
    for piece in pieces[1:-1]:
        headers, gap, value = piece.partition(b"\r\n\r\n")
        disposition = re.search(rb"(?im)^content-disposition:\s*form-data;(.*)$", headers)
        if not gap or disposition is None:
            raise Invalid("The upload isn't well formed.")
        params = dict(re.findall(rb'(\w+)="([^"]*)"', disposition[1]))
        name = params.get(b"name", b"").decode("utf-8", "replace")
        if name == "file":
            form.file, form.filename = value, params.get(b"filename", b"").decode("utf-8", "replace")
        elif len(value) <= 4_000 and len(form.fields) <= 16:
            form.fields.setdefault(name, []).append(value.decode("utf-8", "replace"))
        else:
            raise Invalid("A field is too long.")
    return form
