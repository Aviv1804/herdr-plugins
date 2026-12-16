"""A local stand-in for Anthropic's API, so that the real Claude Code runs without a login, a cost or a network."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Any

ANSWER = "Understood, said the fake model."


class FakeAnthropic:
    """A fake Anthropic API that records conversations and always answers the same."""

    def __init__(self):
        self.answer = ANSWER
        self.conversations: list[str] = []
        """The messages of each request, as JSON."""
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        Thread(target=self._server.serve_forever, daemon=True).start()

    def conversation_with(self, text: str) -> str | None:
        """Return the messages of the first request that contains a text."""
        return next((conversation for conversation in self.conversations if text in conversation), None)

    def stop(self):
        self._server.shutdown()
        self._server.server_close()

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        """Return the class that the HTTP server creates for each request. It only does the HTTP part."""
        respond = self._respond

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_HEAD(self):
                self._reply("application/json", "")

            def do_GET(self):
                self._reply("application/json", "{}")

            def do_POST(self):
                request = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                self._reply(*respond(self.path.split("?")[0], request))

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

    def _respond(self, path: str, request: dict[str, Any]) -> tuple[str, str]:
        """Return the content type and body that answer a POST, and keep the conversation if it has one."""
        if path != "/v1/messages":
            return "application/json", json.dumps({"input_tokens": 1})
        self.conversations.append(json.dumps(request["messages"]))
        if request.get("stream"):
            events = self._stream(request["model"])
            return "text/event-stream", "".join(
                f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events)
        message = self._message(request["model"], [{"type": "text", "text": self.answer}], "end_turn")
        return "application/json", json.dumps(message)

    def _stream(self, model: str) -> list[dict[str, Any]]:
        """Return the events that send the answer as a stream."""
        return [
            {"type": "message_start", "message": self._message(model, [], None)},
            {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": self.answer}},
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
             "usage": {"output_tokens": 1}},
            {"type": "message_stop"},
        ]

    @staticmethod
    def _message(model: str, content: list[dict[str, Any]], stop_reason: str | None) -> dict[str, Any]:
        """Return a message object in the API's format."""
        return {"id": "msg_fake", "type": "message", "role": "assistant", "model": model, "content": content,
                "stop_reason": stop_reason, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}
