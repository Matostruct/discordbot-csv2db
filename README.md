# AI DB Normalizer (Discord Bot)

> CI: Replace `<owner>/<repo>` below with your GitHub repo path.

![CI](https://github.com/<owner>/<repo>/actions/workflows/ci.yml/badge.svg)

Upload a `.csv` in a session channel and the bot returns:
- `schema.mmd` (Mermaid ER diagram)
- `schema.sql` (SQL DDL)

## Local Setup (Windows)

### 1) Create/Use the virtual environment

This repo already contains a `.venv/` folder, but you must **activate it** (or call its Python directly) so you don’t use your global Python.

PowerShell (recommended):

```powershell
cd "c:\Users\matio\Documents\5. Semester\Continues Delivery\ai_db_normalizer"

# If activation is blocked:
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass

.\.venv\Scripts\Activate.ps1
python -V
python -m pip install -r requirements.txt
```

No-activation alternative (always works):

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m bot.main
```

### 2) Configure environment variables

Create `.env` (do not commit it) based on `.env.example`:

- `DISCORD_TOKEN=...`
- `OPENAI_API_KEY=...`
- `OPENAI_MODEL=gpt-5.2`

## Discord Developer Portal Setup (IMPORTANT)

In Discord, the thing you create is an **Application**. A **Bot user** must be added to that application, and you must invite the bot with the right OAuth scopes.

1) Go to https://discord.com/developers/applications
2) Select your Application
3) Go to **Bot** (left sidebar)
4) Click **Add Bot**
5) Optional but recommended:
   - Enable **Message Content Intent** (Privileged Gateway Intents)

### Invite the bot to your server

1) Go to **OAuth2 → URL Generator**
2) Scopes:
   - `bot`
   - `applications.commands`
3) Bot Permissions (minimum recommended):
   - Send Messages
   - Read Message History
   - Attach Files
   - Embed Links
   - Manage Channels (needed for `/newchat` to create channels)
4) Copy the generated URL and open it in your browser
5) Choose your server and authorize

If you previously invited only the **app** (e.g. `applications.commands` without `bot`), just re-invite using the URL above including the `bot` scope.

## Run the bot

From an activated `.venv`:

```powershell
python -m bot.main
```

## Docker

### Build & run

```powershell
docker build -t ai-db-normalizer:local .
docker run --rm \
   -e DISCORD_TOKEN="$env:DISCORD_TOKEN" \
   -e OPENAI_API_KEY="$env:OPENAI_API_KEY" \
   -e OPENAI_MODEL="$env:OPENAI_MODEL" \
   ai-db-normalizer:local
```

### Docker Compose

```powershell
docker compose up --build
```

This uses `docker-compose.yml` and reads env vars from your shell (or a local `.env`).

## CI/CD (GitHub Actions)

- [CI workflow](.github/workflows/ci.yml) runs `black`, `flake8`, `bandit`, `pytest` on PRs and pushes to `main`.
- [Docker publish workflow](.github/workflows/docker-publish.yml) builds and publishes an image to GHCR on push to `main`.
- Runtime secrets are not needed for CI, but to actually run the bot you must provide `DISCORD_TOKEN` and `OPENAI_API_KEY`.

## Commands

- `/ping` → checks the bot is alive
- `/newchat` → creates a `chat-YYYY-MM-DD-HH-MM` channel; upload a `.csv` there to generate outputs

## Tests

```powershell
pytest
```
