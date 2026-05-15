"""PermissionRequest hook — replaces Claude Code's approval dialog with Telegram.

Blocks until the user taps Approve/Reject on Telegram (or timeout).
"""
from __future__ import annotations

import json
import sys
import urllib.request
import urllib.error

SERVER_URL = "http://localhost:8787/hook/permission-request"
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
        # Server unreachable — fall back to normal Claude Code dialog.
        sys.exit(0)
    except Exception:
        sys.exit(0)


if __name__ == "__main__":
    main()
