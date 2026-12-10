"""A local stand-in for Anthropic's API, so that the real Claude Code runs without a login, a cost or a network."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Any

ANSWER = "Understood, said the fake model."


class FakeAnthropic:
    """Gives every message the same answer, and keeps the conversations it was sent."""

    def __init__(self):
        self.conversations: list[str] = []
        """The messages of each request, as JSON."""
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(self.conversations))
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        Thread(target=self._server.serve_forever, daemon=True).start()

    def conversation_with(self, text: str) -> str | None:
        """Return the messages of the first request that contains a text."""
        return next((conversation for conversation in self.conversations if text in conversation), None)

    def stop(self):
        self._server.shutdown()
        self._server.server_close()


def _handler(conversations: list[str]) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_HEAD(self):
            self._reply("application/json", "")

        def do_GET(self):
            self._reply("application/json", "{}")

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            if self.path.split("?")[0] != "/v1/messages":
                self._reply("application/json", json.dumps({"input_tokens": 1}))
                return
            conversations.append(json.dumps(request["messages"]))
            if request.get("stream"):
                events = _stream(request["model"])
                self._reply("text/event-stream",
                            "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events))
            else:
                message = _message(request["model"], [{"type": "text", "text": ANSWER}], "end_turn")
                self._reply("application/json", json.dumps(message))

        def log_message(self, *_args: object):
            """Keep the requests out of the test output."""

        def _reply(self, content_type: str, body: str):
            data = body.encode()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return Handler


def _message(model: str, content: list[dict[str, Any]], stop_reason: str | None) -> dict[str, Any]:
    return {"id": "msg_fake", "type": "message", "role": "assistant", "model": model, "content": content,
            "stop_reason": stop_reason, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}


def _stream(model: str) -> list[dict[str, Any]]:
    return [
        {"type": "message_start", "message": _message(model, [], None)},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": ANSWER}},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
         "usage": {"output_tokens": 1}},
        {"type": "message_stop"},
    ]
