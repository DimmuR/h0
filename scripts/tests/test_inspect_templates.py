import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request

import closed_files  # noqa: F401

TEMPLATES = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "skills", "h0-inspect", "templates")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_open(port):
    for _ in range(100):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise AssertionError(f"port {port} never opened")


def post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read())


class Stub(unittest.TestCase):
    def test_lane_script_is_consumed_in_order_and_every_request_logged(self):
        with tempfile.TemporaryDirectory() as d:
            port = free_port()
            lane = os.path.join(d, "engine")
            os.makedirs(lane)
            with open(os.path.join(lane, "script.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"tool_calls": [{"name": "list_rows", "arguments": {"table_id": 7}}]}) + "\n")
            proc = subprocess.Popen([sys.executable, "-I", os.path.join(TEMPLATES, "stub_ai.py"), str(port), d])
            try:
                wait_open(port)
                first = post(f"http://127.0.0.1:{port}/engine/v1/chat/completions", {"model": "stub-model", "messages": [{"role": "user", "content": "hi"}]})
                call = first["choices"][0]["message"]["tool_calls"][0]["function"]
                self.assertEqual((call["name"], json.loads(call["arguments"])), ("list_rows", {"table_id": 7}))
                second = post(f"http://127.0.0.1:{port}/engine/v1/responses", {"model": "stub-model", "input": [{"type": "function_call_output", "output": "[]"}]})
                self.assertEqual(second["output"][0]["content"][0]["text"], "Done.")
            finally:
                proc.terminate()
                proc.wait(timeout=5)
            with open(os.path.join(lane, "requests.jsonl"), encoding="utf-8") as f:
                logged = [json.loads(line) for line in f]
            self.assertEqual([r["path"] for r in logged], ["/engine/v1/chat/completions", "/engine/v1/responses"])
            self.assertEqual(logged[0]["body"]["messages"][0]["content"], "hi")


class Forward(unittest.TestCase):
    def test_bytes_reach_the_target_and_come_back(self):
        target, listen = free_port(), free_port()
        with socket.socket() as srv:
            srv.bind(("127.0.0.1", target))
            srv.listen(1)
            proc = subprocess.Popen([sys.executable, "-I", os.path.join(TEMPLATES, "forward.py"), str(listen), str(target)])
            try:
                wait_open(listen)
                srv.settimeout(5)
                probe, _ = srv.accept()
                probe.close()
                with socket.create_connection(("127.0.0.1", listen), timeout=5) as c:
                    c.sendall(b"HELO x\r\n")
                    conn, _ = srv.accept()
                    with conn:
                        self.assertEqual(conn.recv(100), b"HELO x\r\n")
                        conn.sendall(b"250 ok\r\n")
                        self.assertEqual(c.recv(100), b"250 ok\r\n")
            finally:
                proc.terminate()
                proc.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
