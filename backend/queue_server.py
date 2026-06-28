"""
queue_server.py
---------------
Lightweight message queue server that replaces RabbitMQ.
Uses Python's built-in http.server — zero extra installs needed.

Run this FIRST before any other service:
    python queue_server.py
"""

import json
import threading
from collections import deque
from http.server import BaseHTTPRequestHandler, HTTPServer

# Two queues: raw ECG windows, and extracted features
queues = {
    "ecg.raw":      deque(maxlen=100),
    "ecg.features": deque(maxlen=100),
}
locks = {k: threading.Lock() for k in queues}


class QueueHandler(BaseHTTPRequestHandler):

    def log_message(self, format, *args):
        pass  # silence default request logging

    def do_POST(self):
        # POST /publish/<queue_name>  — add a message
        if self.path.startswith("/publish/"):
            queue_name = self.path[len("/publish/"):]
            if queue_name not in queues:
                self._respond(404, {"error": "unknown queue"})
                return
            length = int(self.headers.get("Content-Length", 0))
            body   = self.rfile.read(length)
            with locks[queue_name]:
                queues[queue_name].append(body)
            self._respond(200, {"ok": True, "depth": len(queues[queue_name])})
        else:
            self._respond(404, {"error": "not found"})

    def do_GET(self):
        # GET /consume/<queue_name>  — pop one message (returns 204 if empty)
        if self.path.startswith("/consume/"):
            queue_name = self.path[len("/consume/"):]
            if queue_name not in queues:
                self._respond(404, {"error": "unknown queue"})
                return
            with locks[queue_name]:
                msg = queues[queue_name].popleft() if queues[queue_name] else None
            if msg is None:
                self.send_response(204)
                self.end_headers()
            else:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(msg)))
                self.end_headers()
                self.wfile.write(msg)

        # GET /status  — queue depths
        elif self.path == "/status":
            status = {k: len(v) for k, v in queues.items()}
            self._respond(200, status)
        else:
            self._respond(404, {"error": "not found"})

    def _respond(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    server = HTTPServer(("localhost", 5672), QueueHandler)
    print("=" * 45)
    print("  DynaCardio Queue Server running")
    print("  http://localhost:5672/status")
    print("  Queues: ecg.raw, ecg.features")
    print("  Press Ctrl+C to stop")
    print("=" * 45)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nQueue server stopped.")
