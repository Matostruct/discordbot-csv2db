# AI DB Normalizer - TechDemo: Continuous Delivery Integration

![CI/CD Status](https://img.shields.io/github/actions/workflow/status/matostruct/discordbot-csv2db/ci.yml?branch=main&label=CI%2FCD)
[![Tests](https://img.shields.io/badge/tests-98%20passing-brightgreen)](tests/)
[![Coverage](https://img.shields.io/badge/coverage-37%25-green)](tests/)
[![Docker](https://img.shields.io/badge/docker-ghcr.io-blue)](https://ghcr.io/matostruct/discordbot-csv2db)

## Table of Contents
1. [Introduction](#introduction)
2. [Objective](#objective)
3. [Getting Started](#getting-started)
   - [Prerequisites](#prerequisites)
   - [Installation](#installation)
4. [Usage](#usage)
   - [Local Development](#local-development)
   - [Docker](#docker)
   - [Discord Bot Commands](#discord-bot-commands)
5. [Tech Stack](#tech-stack)
6. [Testing](#testing)
7. [Continuous Delivery Workflow](#continuous-delivery-workflow)
8. [Deployment Strategies](#deployment-strategies)
9. [Security & Configuration Management](#security--configuration-management)
10. [Checklist](#checklist)
11. [License](#license)
12. [Contact](#contact)

## Introduction
This repository serves as the **TechDemo for the Continuous Delivery (CD) course**. It demonstrates the integration of modern CD principles into a real-world Discord bot application that normalizes CSV data into structured database schemas using AI.

**Core Functionality:**
- Upload a `.csv` file in a Discord channel
- Bot analyzes and normalizes the data structure
- Returns:
  - `schema.mmd` - Mermaid ER diagram for visualization
  - `schema.sql` - SQL DDL statements for database creation
  - `erd.png` - Visual entity-relationship diagram

This project focuses on **applying CD practices** rather than building new software from scratch, emphasizing automated builds, comprehensive testing, containerization, and deployment automation.

## Objective
The main objective is to demonstrate a complete Continuous Delivery pipeline by:
- **Automated Builds**: Build automation with every commit
- **Automated Testing**: Unit, integration, and security testing
- **Containerization**: Docker-based deployment with multi-stage builds
- **Continuous Deployment**: Automated image publishing to GitHub Container Registry (GHCR)
- **Security**: Integrated security scanning (Bandit) and secret management
- **Code Quality**: Automated linting and formatting checks (Ruff)

## Getting Started

### Prerequisites
Ensure the following are installed:
- **Python 3.11+**: Primary runtime
- **Git**: Version control
- **Docker** (optional): For containerized deployment
- **Discord Account**: For bot token generation
- **OpenAI API Key**: For AI-powered normalization

### Installation

#### 1. Clone the Repository
```bash
git clone https://github.com/matostruct/discordbot-csv2db.git
cd discordbot-csv2db
```

#### 2. Set Up Python Virtual Environment

**PowerShell (Windows):**
```powershell
pip install -r requirements.txt
```

**Bash (Linux/macOS):**
```bash
python -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

#### 3. Configure Environment Variables

Create a `.env` file in the project root (never commit this file):

```env
DISCORD_TOKEN=your_discord_bot_token
OPENAI_API_KEY=your_openai_api_key
OPENAI_MODEL=gpt-5.2
```

#### 4. Discord Bot Setup

1. Go to [Discord Developer Portal](https://discord.com/developers/applications)
2. Create a **New Application** or select an existing one
3. Navigate to **Bot** → Add Bot
4. Enable **Message Content Intent** (under Privileged Gateway Intents)
5. Copy the **Bot Token** → Add to `.env` as `DISCORD_TOKEN`

**Invite the Bot to Your Server:**
1. Go to **OAuth2** → **URL Generator**
2. Select scopes: `bot`, `applications.commands`
3. Bot Permissions:
   - Send Messages
   - Read Message History
   - Attach Files
   - Embed Links
   - Manage Channels (for `/newchat`)
4. Copy the generated URL and authorize in your server
([Generate URL](https://discord.com/channels/1463980886658650259/1463980887459889387/1463999022506447031))

## Usage

### Local Development

```bash
# Activate virtual environment first
python -m bot.main
```

### Docker

#### Pull from GitHub Container Registry (Public)
```bash
docker pull ghcr.io/matostruct/discordbot-csv2db:latest
docker run --rm \
  -e DISCORD_TOKEN="your_token" \
  -e OPENAI_API_KEY="your_key" \
  -e OPENAI_MODEL="gpt-4" \
  ghcr.io/matostruct/discordbot-csv2db:latest
```

#### Build Locally
```bash
docker build -t ai-db-normalizer:local .
docker run --rm \
  -e DISCORD_TOKEN="$DISCORD_TOKEN" \
  -e OPENAI_API_KEY="$OPENAI_API_KEY" \
  -e OPENAI_MODEL="$OPENAI_MODEL" \
  ai-db-normalizer:local
#### Run with .env File
If you have a `.env` file with your environment variables, you can use it directly:

```bash
# Using --env-file flag
docker run --rm --env-file .env ghcr.io/matostruct/discordbot-csv2db:latest

# Or with locally built image
docker run --rm --env-file .env ai-db-normalizer:local
```

Your `.env` file should contain:
```env
DISCORD_TOKEN=your_discord_bot_token
OPENAI_API_KEY=your_openai_api_key
OPENAI_MODEL=gpt-5.2
```

```
#### Docker Compose
```bash
docker compose up --build
```

This reads environment variables from your local `.env` file or shell environment.

### Discord Bot Commands

- `/ping` → Health check - verifies bot is online
- `/newchat` → Creates a new chat channel (`chat-YYYY-MM-DD-HH-MM`)
- **Upload CSV** → In a chat channel, upload a `.csv` file to trigger normalization

## Tech Stack

| Component | Technology | Purpose |
|-----------|-----------|---------|
| **Language** | Python 3.11 | Primary runtime |
| **Framework** | discord.py | Discord bot framework |
| **AI Integration** | OpenAI API | CSV normalization and schema generation |
| **Containerization** | Docker, Docker Compose | Deployment packaging |
| **CI/CD** | GitHub Actions | Automated pipeline |
| **Testing** | pytest | Unit and integration testing |
| **Linting** | Ruff | Code quality and formatting |
| **Security** | Bandit | Static security analysis |
| **Registry** | GitHub Container Registry (GHCR) | Docker image hosting |

## Testing

This project implements comprehensive automated testing:

[![Tests](https://img.shields.io/badge/tests-98%20passing-brightgreen)](tests/)
[![Coverage](https://img.shields.io/badge/coverage-37%25-green)](https://github.com/matostruct/discordbot-csv2db)

### Run Tests Locally
```bash
# Activate virtual environment first
pytest

# With coverage report
pytest --cov=bot --cov-report=term-missing
```

### Test Structure
- **Unit Tests**: `tests/test_*.py` - Validate individual components
- **Integration Tests**: `tests/test_integration.py` - Verify end-to-end workflows
- **Intent Parsing Tests**: `tests/test_intent_parsing.py` - OpenAI interaction validation
- **Handler Tests**: `tests/test_handlers.py` - Intent classification and diagram utilities
- **Config Tests**: `tests/test_config.py` - Configuration loading and validation
- **OpenAI Service Tests**: `tests/test_openai_service.py` - AI integration and error handling

### Test Coverage by Module
| Module | Coverage | Tests |
|--------|----------|-------|
| `bot/config.py` | 100% | 5 |
| `bot/context.py` | 100% | 3 |
| `bot/services/csv_service.py` | 94% | 16 |
| `bot/services/openai_service.py` | 96% | 12 |
| `bot/services/image_service.py` | 88% | 3 |
| `bot/handlers.py` | 28% | 27 |
| `bot/main.py` | 39% | 1 |
| `bot/services/insert_from_csv_service.py` | 10% | - |
| **Overall** | **37%** | **98** |

Tests are automatically executed in the CI pipeline on every push and pull request.

## Continuous Delivery Workflow

Our CD pipeline is fully automated through [GitHub Actions](.github/workflows/ci.yml):

### Pipeline Stages

```mermaid
graph LR
    A[Push/PR] --> B[Lint & Format]
    B --> C[Security Scan]
    C --> D[Run Tests]
    D --> E{Branch?}
    E -->|main/tag| F[Build Docker Image]
    F --> G[Push to GHCR]
    E -->|other| H[End]
    G --> I[Create Release]
```

### 1. **Lint & Test Job**
- **Trigger**: Every push and pull request
- **Steps**:
  - Python setup with dependency caching
  - Install dependencies
  - Ruff linting and format checking
  - Bandit security scanning
  - pytest execution

### 2. **Docker Job**
- **Trigger**: Push to `main` or version tags (`v*.*.*`)
- **Steps**:
  - Docker Buildx setup
  - GHCR authentication
  - Metadata extraction (tags: `latest`, `sha-<commit>`, `v*.*.*`)
  - Build and push multi-platform image
  - Layer caching with GitHub Actions cache

### 3. **Release Job**
- **Trigger**: Version tags (`v*.*.*`)
- **Steps**:
  - Create GitHub Release
  - Auto-generate release notes
  - Include Docker pull command

### Automated Versioning
- **Commits to `main`**: Tagged as `latest` and `sha-<commit>`
- **Git tags**: Tagged as version number (e.g., `v1.0.1`)

### Image Pull Command
```bash
docker pull ghcr.io/matostruct/discordbot-csv2db:latest
# or specific version
docker pull ghcr.io/matostruct/discordbot-csv2db:v1.0.1
```

## Deployment Strategies

This project currently implements:
- **Rolling Update**: New commits to `main` update the `latest` tag
- **Versioned Releases**: Semantic versioning via Git tags
- **Immutable Tags**: SHA-based tags for specific commits

**Future Considerations:**
- Blue/Green deployments for zero-downtime updates
- Canary releases for gradual rollouts

## Security & Configuration Management

### Secrets Management
- **GitHub Secrets**: Store `DISCORD_TOKEN`, `OPENAI_API_KEY`
- **Environment Variables**: Runtime configuration via `.env` (never committed)
- **`.gitignore`**: Excludes `.env`, `__pycache__`, `.venv`

### Security Scanning
- **Bandit**: Automated security vulnerability detection in Python code
- **Dependency Scanning**: GitHub Dependabot for vulnerability alerts

### Secure Practices
- No hardcoded credentials
- Minimal Docker image using `python:3.11-slim`
- Non-root user in Docker container
- Read-only environment variables

## Checklist

For a comprehensive list of CD integration requirements, see [CHECKLIST.md](./CHECKLIST.md).

**Key Achievements:**
- ✅ Automated builds and tests
- ✅ Docker containerization with multi-stage builds
- ✅ GitHub Actions CI/CD pipeline
- ✅ GHCR integration with automatic versioning
- ✅ Security scanning (Bandit)
- ✅ Code quality automation (Ruff)
- ✅ Secrets management
- ✅ Pipeline status badges

## License

This project is licensed under the MIT License.

## Contact

For inquiries or issues:
- **Instructor**: [michael.ulm@fh-joanneum.at](mailto:michael.ulm@fh-joanneum.at)
- **Repository**: [matostruct/discordbot-csv2db](https://github.com/matostruct/discordbot-csv2db)
