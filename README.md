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

A sample configuration template is included as `config_sample.py`.

### Required values

| Variable | Purpose |
|---|---|
| `BOT_TOKEN` | Telegram bot token |
| `API_ID` | Telegram application API ID |
| `API_HASH` | Telegram application API hash |
| `OWNER_ID` | Numeric Telegram ID of the owner |


`MONGO_URI` is optional; without it, user and owner setting changes will not persist across restarts. Other configuration values are grouped in `config_sample.py`. Configure only the integrations you intend to use.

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

## Docker Deployment

The repository includes a `Dockerfile`.

```bash
docker build -t zxzone .
docker run -d \
  --name zxzone \
  --restart unless-stopped \
  --env-file .env \
  zxzone
```

Provide the required environment variables through a protected `.env` file or your hosting platform's secret manager. Do not publish that file.

## Project Structure

```text
ZxZone-Tg-main/
├── bot/
│   ├── core/
│   │   ├── config_manager.py
│   │   ├── db_manager.py
│   │   └── zx_client.py
│   ├── helper/
│   │   ├── media_utils.py
│   │   ├── security.py
│   │   ├── status_ui.py
│   │   └── utils.py
│   ├── modules/
│   │   ├── basic.py
│   │   ├── direct_leech.py
│   │   ├── advanced_leech.py
│   │   ├── user_settings.py
│   │   └── bot_settings.py
│   └── main.py
├── config_sample.py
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

The bot writes runtime output to `zxzone.log` and the process console.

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
