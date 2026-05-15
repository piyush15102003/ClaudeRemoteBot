# Claude Remote

Remote approval and visibility gateway for [Claude Code](https://docs.anthropic.com/en/docs/claude-code) via Telegram.

Sensitive commands block until you tap **Approve** or **Reject** on your phone. Everything else flows through silently — or with optional visibility notifications.

![Python](https://img.shields.io/badge/Python-3.10+-blue)
![License](https://img.shields.io/badge/License-MIT-green)

## What it does

When Claude Code is about to run a tool (shell command, file edit, etc.), this system intercepts it and:

- **Approval-required tools** (`rm`, `.env` access, `git push --force`, `DROP TABLE`, etc.) — sends a Telegram message with inline buttons and **blocks Claude Code** until you tap Approve or Reject
- **Visibility-only tools** (optional) — sends a fire-and-forget Telegram notification so you can see what's happening
- **Timeout** — if you don't respond in 5 minutes, the command is auto-rejected

All patterns are configurable via a simple YAML file with Python regexes.

## Architecture

```
Claude Code
    │
    ├── PreToolUse hook (async) ──► localhost:8787/hook/notify
    │                                    │
    │                              Telegram notification
    │                              (fire-and-forget, optional)
    │
    └── PermissionRequest hook ──► localhost:8787/hook/permission-request
                                         │
                                    Send ✅ / ❌ buttons
                                    Block until tap or timeout
                                         │
                                    Telegram Bot API
                                         │
                                      Your phone
                                         │
                                    Tap a button
                                         │
                                    Telegram webhook
                                         │
                              ngrok ──► localhost:8787/telegram-webhook
                                         │
                                    Resolve asyncio.Event
                                         │
                                    Return allow / deny
                                    to Claude Code
```

## Prerequisites

- **Python 3.10+**
- **ngrok** — free tier is fine (URL changes on restart, that's OK)
- **Telegram account** — to receive notifications and tap approval buttons

## Setup

### 1. Clone the repo

```bash
git clone https://github.com/piyush15102003/claudeRemote.git
cd claudeRemote
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Create a Telegram bot

1. Open Telegram and message [@BotFather](https://t.me/BotFather)
2. Send `/newbot` and follow the prompts — you'll get a **bot token**
3. Find your **chat ID**:
   - Search for `@userinfobot` on Telegram and send it any message
   - It replies with your user ID — that's your chat ID

### 4. Configure environment

```bash
cp .env.example .env
```

Edit `.env`:

```
TELEGRAM_BOT_TOKEN=123456789:ABCdef...       # from BotFather
TELEGRAM_CHAT_ID=987654321                    # from @userinfobot
TELEGRAM_WEBHOOK_SECRET=any-random-string     # you make this up
NGROK_API_URL=http://127.0.0.1:4040          # ngrok's local API
```

Generate a webhook secret:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### 5. Install ngrok

Download from [ngrok.com/download](https://ngrok.com/download), then:

```bash
ngrok config add-authtoken <your-token>
```

### 6. Launch

```powershell
.\start.ps1
```

This will:
- Start ngrok on port 8787 (or reuse an existing tunnel)
- Register the Telegram webhook with your bot
- Start the FastAPI server

### 7. Smoke test

In another terminal:

```powershell
# Windows PowerShell
Invoke-RestMethod -Uri http://localhost:8787/test-notify -Method Post

# Linux / macOS / Git Bash
curl -X POST http://localhost:8787/test-notify
```

You should receive a Telegram message. Then test the buttons:

```powershell
Invoke-RestMethod -Uri http://localhost:8787/test-buttons -Method Post
```

Tap Approve or Reject on your phone — check the server logs to confirm.

### 8. Wire up Claude Code

Add this to `~/.claude/settings.json` (or `.claude/settings.json` in your project):

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "",
        "hooks": [
          {
            "type": "command",
            "command": "python /path/to/claudeRemote/scripts/notify_hook.py",
            "timeout": 10,
            "async": true
          }
        ]
      }
    ],
    "PermissionRequest": [
      {
        "matcher": "",
        "hooks": [
          {
            "type": "command",
            "command": "python /path/to/claudeRemote/scripts/approval_hook.py",
            "timeout": 300
          }
        ]
      }
    ]
  }
}
```

Replace `/path/to/claudeRemote` with the actual path to your clone.

**Restart Claude Code** after saving settings.

## Configuration

Edit `config.yaml` to control behavior:

```yaml
# Regex patterns — tested against command strings / file paths
approval_required:
  - "^rm\\s"                              # rm commands
  - "\\.env"                              # .env file access
  - "git push --force"                    # force push
  - "git push.*--force"                   # force push (alt syntax)
  - "node_modules.*rm|rm.*node_modules"   # deleting node_modules
  - "DROP\\s+TABLE"                       # SQL drop
  - "DELETE\\s+FROM"                      # SQL delete
  - "TRUNCATE"                            # SQL truncate

visibility_only:
  - ".*"                                  # everything else

# Set to true to get Telegram notifications for ALL tool calls,
# not just approval-required ones.
visibility_notifications: false

settings:
  approval_timeout_seconds: 300           # 5 min timeout → auto-reject
  message_max_length: 500                 # truncate long args in messages
```

Patterns are Python regexes, tested case-insensitively. File operations targeting paths **outside the working directory** always require approval regardless of patterns.

## Endpoints

| Method | Path                       | Purpose                                        |
|--------|----------------------------|------------------------------------------------|
| GET    | `/health`                  | Health check                                   |
| POST   | `/test-notify`             | Send a test notification                       |
| POST   | `/test-buttons`            | Send a test message with Approve/Reject buttons|
| POST   | `/hook/notify`             | Visibility notification (async PreToolUse)     |
| POST   | `/hook/pre-tool-use`       | Combined visibility + approval (HTTP hook)     |
| POST   | `/hook/permission-request` | Approval gateway (PermissionRequest hook)      |
| POST   | `/telegram-webhook`        | Telegram button callback receiver              |

## How it works

1. **PreToolUse hook** (async) fires on every tool call → sends a visibility notification to Telegram (if enabled in config)
2. **PermissionRequest hook** fires when Claude Code would show its approval dialog → intercepts it and routes to Telegram
3. Server sends a message with **Approve / Reject** inline buttons
4. The HTTP response is held open, blocked on an `asyncio.Event`
5. You tap a button on Telegram → webhook fires → event resolves
6. Server returns `allow` or `deny` to Claude Code
7. If no response in 5 minutes → auto-reject

## Project structure

```
claudeRemote/
├── .env.example          # Template for secrets
├── config.yaml           # Approval rules and settings
├── requirements.txt      # Pinned Python dependencies
├── start.ps1             # Launcher (ngrok + webhook + server)
├── src/
│   ├── main.py           # FastAPI app — all endpoints
│   ├── config.py         # Loads .env + config.yaml
│   ├── telegram_client.py    # Telegram Bot API wrapper
│   ├── approval_manager.py   # Async approval queue + message formatting
│   ├── rules.py          # Regex pattern matching engine
│   └── models.py         # Pydantic models
├── scripts/
│   ├── notify_hook.py    # PreToolUse hook script (fire-and-forget)
│   └── approval_hook.py  # PermissionRequest hook script (blocking)
└── tests/
    └── test_rules.py     # Pattern matching tests
```

## Troubleshooting

**Hook not firing:** Restart Claude Code after editing `settings.json`. The session must be fresh to pick up new hooks.

**ngrok not detected:** Change `NGROK_API_URL` in `.env` to `http://127.0.0.1:4040` (instead of `localhost`).

**Empty getUpdates:** The webhook consumes updates. Delete the webhook first (`deleteWebhook`), then send your bot a message, then call `getUpdates`.

**Bot can't send messages:** Make sure `TELEGRAM_CHAT_ID` is your personal ID (from `@userinfobot`), not the bot's ID.

## Tech stack

- **FastAPI** + **uvicorn** — async HTTP server
- **python-telegram-bot** — Telegram Bot API
- **httpx** — HTTP client
- **pydantic** — request/response validation
- **PyYAML** — config parsing
- **python-dotenv** — secrets from `.env`

## Contributing

PRs welcome. To run tests:

```bash
pytest tests/ -v
```

## License

MIT
