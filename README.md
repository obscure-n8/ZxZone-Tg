<div align="center">

# ZxZone

### Telegram Cloud Engine

**A configurable Telegram bot with task controls, cloud integration, media utilities, and owner-managed settings.**

<br>

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Telegram-26A5E4?style=for-the-badge&logo=telegram&logoColor=white)
![Deployment](https://img.shields.io/badge/Deploy-Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white)

<br>

[![GitHub Stars](https://img.shields.io/github/stars/obscure-n8/ZxZone-Tg?style=for-the-badge&logo=github&label=Stars)](https://github.com/obscure-n8/ZxZone-Tg/stargazers)
[![GitHub Forks](https://img.shields.io/github/forks/obscure-n8/ZxZone-Tg?style=for-the-badge&logo=github&label=Forks)](https://github.com/obscure-n8/ZxZone-Tg/network/members)

</div>

---

## Overview

**ZxZone** is a Telegram-based cloud engine designed around a simple control interface, configurable task handling, and owner-managed runtime options.

The project brings together:

- Telegram bot interaction and command handling
- Task status and cancellation controls
- User-specific preferences
- Owner-only configuration controls
- Cloud destination configuration
- Media and file utility integrations
- Runtime logging and system monitoring

The available features depend on the configuration and enabled components of the running instance.

## Feature Highlights

| Area | Description |
|---|---|
| Telegram Interface | Start screen, command menu, and interactive controls |
| Task Management | Task status interface and cancellation entry points |
| User Preferences | Individual preference panel |
| Owner Controls | Restricted owner panel for runtime configuration |
| Access Management | User/group authorization and admin management |
| Cloud Configuration | Cloud folder and index-related configuration |
| Media Utilities | Integrated media and file utility dependencies |
| Logging | Runtime log output and owner-accessible log retrieval |
| Deployment | Docker and worker-based deployment files included |

## Commands

The command suffix is configurable through `CMD_SUFFIX`. If a suffix is configured, append it to the command name.

| Command | Purpose | Access |
|---|---|---|
| `/start` | Open the bot start screen | Available users |
| `/help` | Display the command guide | Available users |
| `/ping` | Check response latency and uptime | Available users |
| `/leech` | Open the direct-transfer command handler | According to bot authorization |
| `/ytdlleech` | Open the supported media-link handler | According to bot authorization and feature settings |
| `/qbleech` | Open the advanced transfer handler | According to bot authorization and feature settings |
| `/mirror` | Upload a link or replied media to Google Drive | According to bot authorization and Drive configuration |
| `/stats` | Show installed package versions and task limits | According to bot authorization |
| `/usetting` | Open personal preferences | Authorized users |
| `/bsetting` | Open the owner control panel | Owner only |
| `/auth` | Authorize a user or chat | Owner only |
| `/unauth` | Remove a user or chat authorization | Owner only |
| `/addadmin` | Grant admin status to a user | Owner only |
| `/rmadmin` | Remove admin status from a user | Owner only |
| `/log` | Retrieve the runtime log when available | Owner only |
| `/cancel_TASKID` | Address a task cancellation request | Task/user permission checks apply |

> **Note:** The exact behavior of feature commands is controlled by the running configuration. Use the bot's `/help` response for the command menu currently registered by that instance.

## Settings Panels

### User Settings — `/usetting`

Opens the personal settings interface for the current Telegram user. Changes are stored per user where supported. The panel provides its own interactive controls and prompts; this README intentionally keeps the panel details inside the bot rather than duplicating every option here.

For Google Drive mirroring, set the destination **GDrive ID** under **Mirror Settings**. This folder ID does not grant Drive access by itself: uploads also require an OAuth `token.pickle`, configured service-account access, or an authenticated `rclone.conf` (with `rclone` installed).

### Owner Settings — `/bsetting`

Opens the owner-only control panel. It provides runtime feature controls and editable configuration values. Access is restricted to the configured owner. The panel itself displays the available controls and current values.

## Access Management

The owner can manage access from Telegram:

- `/auth` — authorize the replied-to user, supplied ID, or current chat.
- `/unauth` — remove authorization for the replied-to user, supplied ID, or current chat.
- `/addadmin` — promote a user by replying to them or supplying their numeric user ID.
- `/rmadmin` — remove admin status using the same targeting method.

Only the configured owner can use these management commands.

## Configuration

ZxZone reads configuration from `config.py` when present, otherwise it falls back to environment variables.

Sample templates are included as `config_sample.py` (for `config.py`) and `.env.example` (for environment variables). Values in `config.py` take priority over environment variables. Docker builds exclude `config.py`, so configure containers with environment variables.

### Required values

| Variable | Purpose |
|---|---|
| `BOT_TOKEN` | Telegram bot token |
| `API_ID` | Telegram application API ID |
| `API_HASH` | Telegram application API hash |
| `OWNER_ID` | Numeric Telegram ID of the owner |


`MONGO_URI` is optional. Without it, user preferences are stored in `user_files/user_settings.sqlite3`; owner-managed settings from `/bsetting` still require MongoDB. Keep `user_files/` on persistent storage to retain user preferences across restarts. Colab runtimes are temporary, so their local SQLite settings disappear when the runtime is reset. Other configuration values are grouped in `config_sample.py`. Configure only the integrations you intend to use.

**Important:** Never commit `config.py`, bot tokens, API hashes, database credentials, session strings, or provider API keys to a public repository. Store secrets in your deployment platform's protected environment settings.

## Run Locally

### 1. Get the source

```bash
git clone YOUR_REPOSITORY_URL
cd YOUR_REPOSITORY_DIRECTORY
```

### 2. Prepare Python

Use Python 3.11 or a compatible environment.

```bash
python -m venv venv
```

Activate the environment:

```bash
# Linux / macOS
source venv/bin/activate

# Windows PowerShell
venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

The project also relies on system utilities declared in the Docker image, including FFmpeg, MediaInfo, 7-Zip, aria2, and rclone.

### 4. Configure

Create `config.py` using `config_sample.py` as the reference. Add the required credentials and the settings needed for your deployment. Do not leave the sample template's initial configuration guard in place.

### 5. Start

```bash
python -m bot.main
```

Or use the included startup script on Linux:

```bash
bash start.sh
```

## Deployment

| Platform | Configuration | Start method |
|---|---|---|
| [VPS](#vps-deployment-docker-compose) | `.env` | Docker Compose |
| [Google Colab](#google-colab-deployment) | Colab Secrets | `python3 -m bot.main` |
| [Heroku](#heroku-deployment) | Config Vars | `heroku.yml` |

Run only one instance per bot token at a time.

## VPS Deployment (Docker Compose)

### 1. Install Docker

For Ubuntu or Debian, run as root (or prefix with `sudo`):

```bash
apt-get update && apt-get install -y git curl nano
curl -fsSL https://get.docker.com | sh
docker compose version
```

### 2. Get the source and configure

```bash
git clone https://github.com/obscure-n8/ZxZone-Tg.git zxzone
cd zxzone
cp .env.example .env
chmod 600 .env
nano .env
```

Fill in at least `API_ID`, `API_HASH`, `BOT_TOKEN` and `OWNER_ID`. Set `MONGO_URI` if settings should survive restarts.

### 3. Build and start

```bash
docker compose up -d --build
```

### Everyday commands

| Task | Command |
|---|---|
| Status | `docker compose ps` |
| Live console logs | `docker compose logs -f --tail=100 zxzone` |
| Bot log file | `tail -f data/logs/zxzone.log` |
| Restart | `docker compose restart zxzone` |
| Apply `.env` changes | `docker compose up -d` |
| Stop | `docker compose stop` |
| Start again | `docker compose start` |
| Remove the container (keeps `data/`) | `docker compose down` |

`docker compose restart` does not reload `.env`.

### Update the bot

```bash
git pull
docker compose up -d --build
```

Compose does not run `update.py`, so the code changes only when you pull and rebuild. To refresh the base image and system packages as well, run `docker compose build --pull --no-cache` before `docker compose up -d`.

### Persistent data

| Host path | Contents |
|---|---|
| `data/downloads/` | Working files for tasks |
| `data/logs/` | `zxzone.log` |
| `data/thumbnails/` | Custom user thumbnails |
| `data/user_files/` | Uploaded credentials, `rclone.conf`, and `user_settings.sqlite3` |

Back up `.env` and `data/` privately. Tasks do not resume after a restart, and an interrupted task can leave files behind. To clear them:

```bash
docker compose stop
rm -rf data/downloads/*
docker compose start
```

No ports are published. The qBittorrent WebUI listens only on `127.0.0.1` inside the container, and the bot starts and stops it as needed (`QBT_BINARY=zx_worker` is set by the image).

## Google Colab Deployment

> **Restriction:** Google's [Colab FAQ](https://research.google.com/colaboratory/faq.html) disallows torrents, peer-to-peer file sharing, file hosting and media serving on managed runtimes. Keep torrents disabled there, and check that your use of the bot is permitted. A VPS is the better choice for continuous use. Colab runtimes are temporary.

Add `API_ID`, `API_HASH`, `BOT_TOKEN`, `OWNER_ID` and (optionally) `MONGO_URI` in the Colab **Secrets** panel and enable notebook access for each. Then run these cells.

```python
!git clone https://github.com/obscure-n8/ZxZone-Tg.git zxzone
%cd zxzone
!apt-get -qq update && apt-get -qq install -y ffmpeg mediainfo libmagic1 p7zip-full aria2
!pip install -q -r requirements.txt
```

```python
import os
from google.colab import userdata

for key in ("API_ID", "API_HASH", "BOT_TOKEN", "OWNER_ID"):
    os.environ[key] = userdata.get(key)
try:
    os.environ["MONGO_URI"] = userdata.get("MONGO_URI")
except userdata.SecretNotFoundError:
    pass
os.environ["DISABLE_TORRENTS"] = "true"
```

```python
!python3 -m bot.main
```

Stop the cell to stop the bot. To update, run `!git pull` inside the project folder and start the last cell again. A setting saved in MongoDB through `/bsetting` overrides the environment value, so make sure torrents are not switched back on there.

User preferences, including the Google Drive folder ID set in `/usetting`, are kept in the runtime's local SQLite database when `MONGO_URI` is unset. Colab deletes that database when its runtime is reset; configure `MONGO_URI` if preferences must survive runtime resets.

## Heroku Deployment

Heroku builds the `Dockerfile` using `heroku.yml`. Review Heroku's Acceptable Use Policy for the features you enable.

> **Auto-sync:** The Heroku start command runs `update.py`, which replaces the running code with `SYNC_REPO_URL` / `SYNC_BRANCH`. If `SYNC_REPO_URL` is not set, it pulls `https://github.com/obscure-n8/ZxZone-Tg`, which can overwrite your own changes. Set it to your own repository.

```bash
heroku login
git clone YOUR_REPOSITORY_URL zxzone
cd zxzone
heroku create YOUR_APP_NAME
heroku stack:set container -a YOUR_APP_NAME
heroku config:set -a YOUR_APP_NAME \
  API_ID=... API_HASH=... BOT_TOKEN=... OWNER_ID=... MONGO_URI='...' \
  SYNC_REPO_URL=YOUR_PUBLIC_REPOSITORY_URL SYNC_BRANCH=main
git push heroku main
heroku ps:scale worker=1 -a YOUR_APP_NAME
```

| Task | Command |
|---|---|
| Logs | `heroku logs --tail -a YOUR_APP_NAME` |
| Restart | `heroku ps:restart -a YOUR_APP_NAME` |
| Stop | `heroku ps:scale worker=0 -a YOUR_APP_NAME` |
| Update | `git pull && git push heroku main` |

The Heroku filesystem is temporary: downloads, thumbnails, uploaded user files and logs are lost when the dyno restarts.

## Plain Docker (without Compose)

```bash
docker build -t zxzone .
docker run -d --name zxzone --init --restart unless-stopped --env-file .env zxzone
```

This form has no persistent volumes. Write values in `.env` without quotes when using `docker run`.

## Project Structure

```text
ZxZone-Tg-main/
├── bot/
│   ├── core/
│   ├── helper/
│   │   ├── common/
│   │   ├── downloaders/
│   │   ├── files/
│   │   ├── security/
│   │   ├── services/
│   │   ├── status/
│   │   ├── tasks/
│   │   └── uploaders/
│   ├── modules/
├── config_sample.py
├── .env.example
├── .dockerignore
├── docker-compose.yml
├── requirements.txt
├── Dockerfile
├── start.sh
├── Procfile
├── heroku.yml
└── update.py
```

## Logs & Troubleshooting

- **Bot does not start:** Verify the required Telegram credentials and database configuration.
- **Commands do not appear:** Restart the bot and check that command registration completed successfully.
- **A settings panel is unavailable:** Confirm that the command is being used by the correct account and that the account has the required access.
- **A task does not respond:** Check the runtime log and the task's current state before retrying.
- **An integration is unavailable:** Verify its configuration, credentials, and required system dependency.
- **Docker build fails:** Review the package installation output and confirm that the build has access to the required package sources.

The bot writes runtime output to `zxzone.log` (`data/logs/zxzone.log` with Docker Compose) and the process console.

## Security Notes

- Keep all credentials private.
- Restrict owner and admin access to trusted accounts.
- Do not expose private configuration files or session data.
- Use only content and services you are authorized to access.
- Back up important configuration and database data securely.

## Credits

<div align="center">

### Developed & Maintained by

# **Obscure-n8**

**ZxZone**

</div>

---

<div align="center">

*Built with focus, continuous development, and attention to detail.*

</div>
