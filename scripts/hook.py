"""PreToolUse command hook for Claude Code.

Reads tool call JSON from stdin, POSTs it to the local Claude Remote
server, and prints the server's decision to stdout.
"""
from __future__ import annotations

import json
import sys
import urllib.request
import urllib.error

SERVER_URL = "http://localhost:8787/hook/pre-tool-use"
TIMEOUT_SECONDS = 300


def main() -> None:
    try:
        payload = sys.stdin.read()
    except Exception:
        sys.exit(0)

    if not payload.strip():
        sys.exit(0)

    try:
        req = urllib.request.Request(
            SERVER_URL,
            data=payload.encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            body = resp.read().decode("utf-8")
            print(body)
            sys.exit(0)
    except urllib.error.URLError:
        # Server unreachable — let the tool call proceed.
        sys.exit(0)
    except Exception:
        sys.exit(0)


if __name__ == "__main__":
    main()
