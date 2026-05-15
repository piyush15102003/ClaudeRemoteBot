"""PreToolUse hook — visibility-only, fire-and-forget.

Sends tool call info to the server for a Telegram notification.
Runs with async:true so output is ignored and Claude is not blocked.
"""
from __future__ import annotations

import json
import sys
import urllib.request

SERVER_URL = "http://localhost:8787/hook/notify"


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
        urllib.request.urlopen(req, timeout=10)
    except Exception:
        pass

    sys.exit(0)


if __name__ == "__main__":
    main()
