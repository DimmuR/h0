"""Scriptable stand-in for an OpenAI-compatible AI provider (Responses, Chat Completions, Ollama tags).

    python3 -I stub_ai.py <port> [<lanes dir>]      (lanes dir: default lanes/ next to this file)

Each checker gets its own lane (URL prefix, script and log), so several can share one stub:

    POST http://127.0.0.1:<port>/<lane>/v1/responses  (or /v1/chat/completions)
    <lanes dir>/<lane>/script.jsonl    one step per line, consumed in order (one step per request)
    <lanes dir>/<lane>/requests.jsonl  every request body received, with the step it got: evidence
                                       of what the model sees (prompt, tools offered, history)

A step is a JSON object:
    {"text": "..."}                                  plain answer
    {"tool_calls": [{"name": "...", "arguments": {...}}, ...]}   ask to call tools
    {"error": 401|403|429|500|503, "message": "..."} HTTP error
    {"sleep": 30, ...}                               wait before answering (then the rest)
    {"hang": true}                                   never answer (connection held open)
    {"cut": true, "text": "..."}                     stream cut mid-answer

When the script is empty: <lane>/default.json if present, else {"text": "Done."} after a tool
result, {"text": "Hello from the stub."} otherwise. Point the app's provider at
http://127.0.0.1:<port>/<lane>/v1 (OpenAI type) or http://127.0.0.1:<port>/<lane> (Ollama type),
model "stub-model". Tool names: read them from the first request in requests.jsonl.
"""

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LANES = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else Path(__file__).resolve().parent / "lanes"
LOCK = threading.Lock()
COUNTER = {"n": 0}


def next_id(prefix):
    with LOCK:
        COUNTER["n"] += 1
        return f"{prefix}_{COUNTER['n']}"


def lane_dir(lane):
    d = LANES / lane
    d.mkdir(parents=True, exist_ok=True)
    return d


def pop_step(lane, body):
    d = lane_dir(lane)
    script = d / "script.jsonl"
    with LOCK:
        lines = []
        if script.exists():
            lines = [line for line in script.read_text().splitlines() if line.strip()]
        if lines:
            step = json.loads(lines[0])
            tmp = script.with_suffix(".tmp")
            tmp.write_text("".join(line + "\n" for line in lines[1:]))
            tmp.replace(script)
            return step
    default = d / "default.json"
    if default.exists():
        return json.loads(default.read_text())
    items = body.get("input") or body.get("messages") or []
    last = items[-1] if isinstance(items, list) and items else {}
    if isinstance(last, dict) and last.get("type") == "function_call_output" or (
        isinstance(last, dict) and last.get("role") == "tool"
    ):
        return {"text": "Done."}
    return {"text": "Hello from the stub."}


def usage():
    return {
        "input_tokens": 10,
        "input_tokens_details": {"cached_tokens": 0},
        "output_tokens": 5,
        "output_tokens_details": {"reasoning_tokens": 0},
        "total_tokens": 15,
    }


def response_obj(status, output, model, with_usage=True):
    return {
        "id": next_id("resp"),
        "object": "response",
        "created_at": int(time.time()),
        "model": model,
        "status": status,
        "output": output,
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "usage": usage() if with_usage else None,
        "error": None,
        "incomplete_details": None,
        "instructions": None,
        "metadata": {},
        "temperature": 1.0,
        "top_p": 1.0,
        "text": {"format": {"type": "text"}},
    }


def output_items(step):
    items = []
    if step.get("text") is not None:
        items.append(
            {
                "id": next_id("msg"),
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [
                    {"type": "output_text", "text": step["text"], "annotations": []}
                ],
            }
        )
    for call in step.get("tool_calls", []):
        args = call.get("arguments", {})
        items.append(
            {
                "id": next_id("fc"),
                "type": "function_call",
                "call_id": next_id("call"),
                "name": call["name"],
                "arguments": args if isinstance(args, str) else json.dumps(args),
                "status": "completed",
            }
        )
    return items


def sse(event):
    return f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode()


def responses_events(step, model):
    items = output_items(step)
    events = [{"type": "response.created", "response": response_obj("in_progress", [], model, False)}]
    for i, item in enumerate(items):
        if item["type"] == "message":
            text = item["content"][0]["text"]
            events.append(
                {"type": "response.output_item.added", "output_index": i,
                 "item": dict(item, status="in_progress", content=[])}
            )
            part = {"type": "output_text", "text": "", "annotations": []}
            events.append({"type": "response.content_part.added", "item_id": item["id"],
                           "output_index": i, "content_index": 0, "part": part})
            words = text.split(" ")
            for j, w in enumerate(words):
                events.append({"type": "response.output_text.delta", "item_id": item["id"],
                               "output_index": i, "content_index": 0,
                               "delta": w + (" " if j < len(words) - 1 else ""), "logprobs": []})
            events.append({"type": "response.output_text.done", "item_id": item["id"],
                           "output_index": i, "content_index": 0, "text": text, "logprobs": []})
            events.append({"type": "response.content_part.done", "item_id": item["id"],
                           "output_index": i, "content_index": 0,
                           "part": item["content"][0]})
        else:
            events.append({"type": "response.output_item.added", "output_index": i,
                           "item": dict(item, arguments="", status="in_progress")})
            events.append({"type": "response.function_call_arguments.delta",
                           "item_id": item["id"], "output_index": i,
                           "delta": item["arguments"]})
            events.append({"type": "response.function_call_arguments.done",
                           "item_id": item["id"], "output_index": i,
                           "arguments": item["arguments"]})
        events.append({"type": "response.output_item.done", "output_index": i, "item": item})
    events.append({"type": "response.completed", "response": response_obj("completed", items, model)})
    for n, e in enumerate(events):
        e["sequence_number"] = n
    return events


def chat_payload(step, model, stream):
    calls = [
        {"id": next_id("call"), "type": "function",
         "function": {"name": c["name"],
                      "arguments": c["arguments"] if isinstance(c.get("arguments"), str)
                      else json.dumps(c.get("arguments", {}))}}
        for c in step.get("tool_calls", [])
    ]
    finish = "tool_calls" if calls else "stop"
    if not stream:
        msg = {"role": "assistant", "content": step.get("text")}
        if calls:
            msg["tool_calls"] = calls
        return json.dumps({"id": next_id("chatcmpl"), "object": "chat.completion",
                           "created": int(time.time()), "model": model,
                           "choices": [{"index": 0, "message": msg, "finish_reason": finish}],
                           "usage": {"prompt_tokens": 10, "completion_tokens": 5,
                                     "total_tokens": 15}}).encode()
    out = b""
    delta = {"role": "assistant", "content": step.get("text") or ""}
    if calls:
        delta["tool_calls"] = [dict(c, index=i) for i, c in enumerate(calls)]
    for d, f in ((delta, None), ({}, finish)):
        chunk = {"id": "chatcmpl-stub", "object": "chat.completion.chunk",
                 "created": int(time.time()), "model": model,
                 "choices": [{"index": 0, "delta": d, "finish_reason": f}]}
        out += f"data: {json.dumps(chunk)}\n\n".encode()
    out += b'data: {"id":"chatcmpl-stub","object":"chat.completion.chunk","choices":[],"usage":{"prompt_tokens":10,"completion_tokens":5,"total_tokens":15}}\n\ndata: [DONE]\n\n'
    return out


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _lane(self):
        parts = self.path.split("?")[0].strip("/").split("/")
        return parts[0] if parts and parts[0] not in ("v1", "") else "default"

    def _send(self, status, body, ctype):
        self.send_response(status)
        self.send_header("content-type", ctype)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        models = {"object": "list", "data": [{"id": "stub-model", "object": "model",
                                              "created": 0, "owned_by": "stub"}]}
        if self.path.rstrip("/").endswith("/api/tags"):
            models = {"models": [{"name": "stub-model", "model": "stub-model"}]}
        self._send(200, json.dumps(models).encode(), "application/json")

    def do_POST(self):
        length = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw)
        except ValueError:
            body = {}
        lane = self._lane()
        step = pop_step(lane, body)
        with LOCK, (lane_dir(lane) / "requests.jsonl").open("a") as f:
            f.write(json.dumps({"t": time.strftime("%H:%M:%S"), "path": self.path,
                                "step": step, "body": body}) + "\n")
        if step.get("sleep"):
            time.sleep(float(step["sleep"]))
        if step.get("hang"):
            time.sleep(3600)
            return
        if step.get("error"):
            status = int(step["error"])
            msg = step.get("message", "stub error")
            self._send(status, json.dumps({"error": {"message": msg, "type": "stub",
                                                     "code": str(status)}}).encode(),
                       "application/json")
            return
        model = body.get("model", "stub-model")
        stream = bool(body.get("stream"))
        if self.path.split("?")[0].endswith("/responses"):
            if not stream:
                items = output_items(step)
                self._send(200, json.dumps(response_obj("completed", items, model)).encode(),
                           "application/json")
                return
            data = b"".join(sse(e) for e in responses_events(step, model))
            if step.get("cut"):
                data = data[: max(1, len(data) // 2)]
                data = data[: data.rindex(b"event:")] if b"event:" in data else data
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.send_header("content-length", str(len(data) + 1000))
                self.end_headers()
                self.wfile.write(data)
                self.wfile.flush()
                self.close_connection = True
                return
            self._send(200, data, "text/event-stream")
        else:
            self._send(200, chat_payload(step, model, stream),
                       "text/event-stream" if stream else "application/json")


if __name__ == "__main__":
    port = int(sys.argv[1])
    LANES.mkdir(exist_ok=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
