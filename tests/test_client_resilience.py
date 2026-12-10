#!/usr/bin/env python3
"""Resilience tests for the client bridge (no GIMP required).

Simulates a plug-in process that closes the connection before answering:

- a read-only command is retried once and succeeds;
- a mutating command is not retried and reports why.

Run: python3 tests/test_client_resilience.py
"""

import importlib.util
import json
import os
import socket
import sys
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "gimp_mcp_client", os.path.join(ROOT, "gimp_mcp_client.py"))
client = importlib.util.module_from_spec(spec)
spec.loader.exec_module(client)
# Keep the test fast even if a FIN is missed: the retry must not wait 90s.
client.SOCKET_TIMEOUT = 5


class FlakyBridge:
    """Accepts connections; the first one closes without a reply."""

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.port = self.sock.getsockname()[1]
        self.requests = []
        self._fail_next = True
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                handle = conn.makefile("rw", encoding="utf-8")
                line = handle.readline()
                if not line:
                    continue
                self.requests.append(json.loads(line))
                if self._fail_next:
                    self._fail_next = False
                    handle.close()
                    conn.shutdown(socket.SHUT_RDWR)
                    continue  # close without a response
                handle.write(json.dumps({"status": "success",
                                         "result": {"answered": True}}) + "\n")
                handle.flush()

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def main():
    failures = 0

    server = FlakyBridge()
    try:
        conn = client.GimpConnection("127.0.0.1", server.port)
        response = conn.send_command("image_list")
        ok = response == {"status": "success", "result": {"answered": True}}
        print(("ok   " if ok else "FAIL ") + "read-only command retried after a dropped connection",
              response)
        failures += 0 if ok else 1
        ok = len(server.requests) == 2
        print(("ok   " if ok else "FAIL ") + "server saw the retried request twice",
              len(server.requests))
        failures += 0 if ok else 1
        conn.close()
    finally:
        server.close()

    server = FlakyBridge()
    try:
        conn = client.GimpConnection("127.0.0.1", server.port)
        try:
            conn.send_command("fill")
        except ConnectionError as exc:
            message = str(exc)
            ok = "not retried" in message and "may have already executed" in message
            print(("ok   " if ok else "FAIL ") + "mutating command is not retried", message)
        else:
            ok = False
            print("FAIL mutating command unexpectedly succeeded")
        failures += 0 if ok else 1
        ok = len(server.requests) == 1
        print(("ok   " if ok else "FAIL ") + "server saw the mutating request once",
              len(server.requests))
        failures += 0 if ok else 1
        conn.close()
    finally:
        server.close()

    print(f"\n{'all client resilience checks passed' if failures == 0 else f'{failures} failures'}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
