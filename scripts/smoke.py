"""Smoke test: start the real server in a subprocess, check that it answers, and exercise
setup -> login -> project -> logout over real HTTP. Works the same on Windows, macOS and Linux.

Usage: python scripts/smoke.py [--data DIR]
"""
import argparse
import json
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from http.cookiejar import CookieJar


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data")
    args = ap.parse_args()
    port = free_port()
    with tempfile.TemporaryDirectory() as tmp:
        data = args.data or tmp
        proc = subprocess.Popen([sys.executable, "-m", "priorscope.cli", "--data", data, "serve",
                                 "--port", str(port)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        base = f"http://127.0.0.1:{port}"
        try:
            for _ in range(100):
                try:
                    if json.load(urllib.request.urlopen(base + "/api/health", timeout=1))["ok"]:
                        break
                except Exception:
                    if proc.poll() is not None:
                        print(proc.stdout.read())
                        print("FAIL: server exited early")
                        return 1
                    time.sleep(0.2)
            else:
                print("FAIL: server did not answer within 20 s")
                return 1
            jar = CookieJar()
            op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

            def call(method, path, body=None, csrf=None):
                req = urllib.request.Request(base + path, method=method,
                                             data=json.dumps(body).encode() if body is not None else None,
                                             headers={"Content-Type": "application/json", **({"X-CSRF-Token": csrf} if csrf else {})})
                return json.load(op.open(req, timeout=10))

            assert call("GET", "/api/auth/status")["needs_setup"] is True
            me = call("POST", "/api/auth/setup", {"username": "smoke", "password": "smoke-test-password"})
            p = call("POST", "/api/projects", {"name": "smoke"}, me["csrf"])
            assert [x["id"] for x in call("GET", "/api/projects")] == [p["id"]]
            call("POST", "/api/auth/logout", {}, me["csrf"])
            try:
                call("GET", "/api/projects")
                print("FAIL: signed-out request was accepted")
                return 1
            except urllib.error.HTTPError as e:
                assert e.code == 401
            print(f"OK: server answered on {base}; setup, login, project and logout work")
            return 0
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
