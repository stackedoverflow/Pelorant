"""A stand-in that answers one release rightly and cites its source, for tests only.

It sits between the gateway and the real model layer and passes everything through. For one
release's generate calls it keeps the stub's call record and swaps the text for a sentence built
from the passage in the prompt that holds the fact. It proves the machinery from citations to
promotion. It says nothing about how good any model is.
"""

import json
import re
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import httpx

_PASSAGE = re.compile(r"<<passage (\d+) (\S+) [^\n]*>>\n(.*?)\n<<end \1 \2>>", re.DOTALL)


@dataclass
class StandIn:
    url: str = ""
    upstream: str = ""
    # The release it answers for is the one that asks for this many output tokens.
    output: int = 199
    fact: str = "18 weeks"
    answered: int = 0

    def before(self, models: str) -> str:
        """Given to `stack`: the address the gateway calls."""
        self.upstream = models
        return self.url

    def answer(self, asked: dict[str, Any]) -> str | None:
        if asked.get("max_output_tokens") != self.output:
            return None
        prompt = "\n".join(m["content"] for m in asked["messages"])
        for number, _, body in _PASSAGE.findall(prompt):
            if self.fact in body:
                return f"{self.fact} [{number}]."
        return None


def _rewritten(events: bytes, said: str) -> bytes:
    out = []
    spoken = False
    for event in events.decode().split("\n\n"):
        lines = event.split("\n")
        name = next((x.removeprefix("event:").strip() for x in lines if x.startswith("event:")), "")
        if name == "delta":
            if spoken:
                continue
            spoken = True
            event = f"event: delta\ndata: {json.dumps({'text': said})}"
        elif name == "done":
            data = json.loads("".join(x.removeprefix("data:") for x in lines if x.startswith("data:")))
            event = f"event: done\ndata: {json.dumps({**data, 'text': said})}"
        out.append(event)
    return "\n\n".join(out).encode()


@contextmanager
def standing_in() -> Iterator[StandIn]:
    made = StandIn()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            pass

        def _pass_on(self) -> None:
            sent = self.rfile.read(int(self.headers.get("content-length") or 0))
            kept = {k: v for k, v in self.headers.items() if k.lower() not in ("host", "content-length")}
            reply = httpx.request(
                self.command, made.upstream + self.path, headers=kept, content=sent, timeout=60
            )
            body = reply.content
            asked = self.path == "/v1/generate" and reply.status_code == 200
            if asked and (said := made.answer(json.loads(sent))) is not None:
                body = _rewritten(body, said)
                made.answered += 1
            self.send_response(reply.status_code)
            self.send_header("content-type", reply.headers.get("content-type", "application/json"))
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = _pass_on

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    made.url = f"http://127.0.0.1:{server.server_port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield made
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
