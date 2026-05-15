$ErrorActionPreference = "Stop"

# ── Load .env ─────────────────────────────────────────────────────────

$envFile = Join-Path $PSScriptRoot ".env"
if (-not (Test-Path $envFile)) {
    Write-Error ".env not found.  Copy .env.example to .env and fill in your values."
    exit 1
}

Get-Content $envFile | ForEach-Object {
    if ($_ -match '^\s*([^#][^=]+)=(.*)$') {
        $name  = $Matches[1].Trim()
        $value = $Matches[2].Trim()
        [System.Environment]::SetEnvironmentVariable($name, $value, "Process")
    }
}

$BOT_TOKEN      = $env:TELEGRAM_BOT_TOKEN
$WEBHOOK_SECRET = $env:TELEGRAM_WEBHOOK_SECRET
$NGROK_API_URL  = if ($env:NGROK_API_URL) { $env:NGROK_API_URL } else { "http://localhost:4040" }

if (-not $BOT_TOKEN) {
    Write-Error "TELEGRAM_BOT_TOKEN is empty in .env"
    exit 1
}
if (-not $WEBHOOK_SECRET) {
    Write-Error "TELEGRAM_WEBHOOK_SECRET is empty in .env"
    exit 1
}

# ── Prerequisites ─────────────────────────────────────────────────────

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Error "python not found in PATH"
    exit 1
}
if (-not (Get-Command ngrok -ErrorAction SilentlyContinue)) {
    Write-Error "ngrok not found in PATH.  Install from https://ngrok.com/download"
    exit 1
}

# ── Port check ────────────────────────────────────────────────────────

$portInUse = Get-NetTCPConnection -LocalPort 8787 -ErrorAction SilentlyContinue
if ($portInUse) {
    Write-Error "Port 8787 is already in use.  Stop the existing process first."
    exit 1
}

# ── Start ngrok (if not already running) ──────────────────────────────

$ngrokRunning = $false
try {
    $null = Invoke-RestMethod -Uri "$NGROK_API_URL/api/tunnels" -TimeoutSec 2
    $ngrokRunning = $true
} catch {}

if (-not $ngrokRunning) {
    Write-Host "[*] Starting ngrok on port 8787..."
    Start-Process -FilePath "ngrok" -ArgumentList "http", "8787" -WindowStyle Minimized

    $retries = 0
    $maxRetries = 20
    while ($retries -lt $maxRetries) {
        Start-Sleep -Seconds 1
        try {
            $null = Invoke-RestMethod -Uri "$NGROK_API_URL/api/tunnels" -TimeoutSec 2
            break
        } catch {
            $retries++
        }
    }

    if ($retries -ge $maxRetries) {
        Write-Error "ngrok did not start.  Run 'ngrok config check' to verify your authtoken."
        exit 1
    }
    Write-Host "[+] ngrok started"
} else {
    Write-Host "[*] ngrok already running"
}

# ── Get ngrok public URL ──────────────────────────────────────────────

try {
    $tunnels   = Invoke-RestMethod -Uri "$NGROK_API_URL/api/tunnels"
    $publicUrl = ($tunnels.tunnels | Where-Object { $_.proto -eq "https" } |
                  Select-Object -First 1).public_url

    if (-not $publicUrl) {
        $publicUrl = $tunnels.tunnels[0].public_url
    }
} catch {
    Write-Error "Failed to read ngrok tunnels from $NGROK_API_URL"
    exit 1
}

if (-not $publicUrl) {
    Write-Error "No active ngrok tunnels found"
    exit 1
}

Write-Host "[+] ngrok URL: $publicUrl"

# ── Register Telegram webhook ─────────────────────────────────────────

$webhookUrl  = "$publicUrl/telegram-webhook"
$webhookBody = @{
    url             = $webhookUrl
    secret_token    = $WEBHOOK_SECRET
    allowed_updates = @("callback_query")
} | ConvertTo-Json

Write-Host "[*] Registering Telegram webhook: $webhookUrl"

try {
    $resp = Invoke-RestMethod `
        -Uri "https://api.telegram.org/bot$BOT_TOKEN/setWebhook" `
        -Method Post `
        -ContentType "application/json" `
        -Body $webhookBody

    if ($resp.ok) {
        Write-Host "[+] Telegram webhook registered"
    } else {
        Write-Error "Telegram setWebhook failed: $($resp.description)"
        exit 1
    }
} catch {
    Write-Error "Telegram setWebhook request failed: $_"
    exit 1
}

# ── Launch FastAPI ────────────────────────────────────────────────────

Write-Host ""
Write-Host "=================================================="
Write-Host "  Claude Remote is running"
Write-Host "  Local:   http://localhost:8787"
Write-Host "  Public:  $publicUrl"
Write-Host "  Webhook: $webhookUrl"
Write-Host "=================================================="
Write-Host ""
Write-Host "Smoke test:"
Write-Host "  curl -X POST http://localhost:8787/test-notify"
Write-Host ""

python -m uvicorn src.main:app --host 0.0.0.0 --port 8787
