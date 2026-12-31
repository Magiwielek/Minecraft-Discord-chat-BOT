# Minecraft (AMP) + Discord Bridge

A small Discord bot that connects a Minecraft server managed by **AMP** to a Discord channel.

## Compatibility

- Minecraft Java Edition servers managed by AMP
- Tested on Minecraft Java Edition 1.20.1 (Forge)
- Should work on most Java versions that support `tellraw` and standard AMP console entries (roughly 1.12–1.20.4), but only 1.20.1 is tested
- Not supported: Bedrock Edition
- Newer versions (1.21+) are untested

## Features

- `!status` — shows server state, players online, session runtime and idle shutdown countdown
``` example
📊 Status: 🟢 Online (till shutdown 29m 59s)
👥 Players online: 0
🕗 Runtime: 0s
```
- `!start` — starts the server (optionally limited to an admin role)
```example
▶️ Starting...
🚀 Started
```
- `!break` — delays an idle shutdown by `BREAK_MINUTES`
```   
⏳ Shutdown delayed by 15 minutes.
```
- `!help` — shows the command menu
``` example
❓ !help
📊 !status - Shows players online and session runtime
▶️ !start - Starts the server
⏳ !break - Delays turning off by 15 minutes
```
## Relay message example photos

<img width="406" height="244" alt="Discord" src="https://github.com/user-attachments/assets/7ab16bcb-15be-45be-8f53-88f6a29f07c4" />

<img width="304" height="66" alt="Minecfraft" src="https://github.com/user-attachments/assets/0d168a6a-5eb9-4999-8266-e4a63df0c9b8" />

<img width="632" height="147" alt="image" src="https://github.com/user-attachments/assets/2e20c77f-f810-468b-a266-8a567bd70cae" />

## All the things it can relay
- Relays Minecraft chat, joins/leaves, deaths, advancements and commands to Discord
- Relays Discord messages into Minecraft chat as `[Discord]<name>message`
- Uploads each Minecraft player's skin head as a Discord application emoji
- Shows the server status as the bot's Discord activity status
- Optional idle auto-shutdown: warns, saves the world, stops the server and posts a summary
- All user-facing messages, emojis and console log lines are editable in `.env`

## Requirements

- Python 3.11+ (tested with 3.11 and 3.12)
- An AMP instance with API access
- A Discord bot application (bot token, Message Content intent enabled)

## Setup on a Linux server over SSH

1. SSH into your server from your computer:

   ```bash
   ssh YOUR_USER@YOUR_SERVER
   ```

2. Install Python, the venv module and git (Debian/Ubuntu):

   ```bash
   sudo apt update
   sudo apt install -y python3 python3-venv python3-pip git
   python3 --version
   ```

3. Put the project on the server, for example in `~/mc-discord-bot`.

   From your own computer (PowerShell / terminal), copy the folder with `scp`:

   ```bash
   scp -r mc-discord-bot-template YOUR_USER@YOUR_SERVER:~/mc-discord-bot
   ```

   Or clone your GitHub repository directly on the server:

   ```bash
   git clone https://github.com/Magiwielek/Minecraft-Discord-chat-BOT.git ~/mc-discord-bot
   ```

4. On the server, create the virtual environment and install dependencies:

   ```bash
   cd ~/mc-discord-bot
   python3 -m venv venv
   venv/bin/pip install --upgrade pip
   venv/bin/pip install -r requirements.txt
   ```

5. Create your local configuration file:

   ```bash
   cp .env.example .env
   nano .env
   ```

   Replace every placeholder in parentheses, for example:

   ```env
   DISCORD_TOKEN=your-bot-token
   ADMIN_ROLE_ID=123456789012345678
   CHAT_CHANNEL_ID=123456789012345678
   AMP_URL=http://127.0.0.1:8084/
   AMP_USER=your-amp-user
   AMP_PASSWORD=your-amp-password
   ```

   Save with `Ctrl+O`, Enter, then `Ctrl+X`.

   Tips:
   - `ADMIN_ROLE_ID=0` disables the admin role check, so everyone can use `!start`.
   - `TURN_OFF_IF_NO_PLAYERS=0` disables idle auto-shutdown completely.
   - `IDLE_MINUTES` is how long the server stays empty before shutting down.
   - `BREAK_MINUTES` is how much `!break` adds to the timer.

6. Test the AMP and Minecraft connection without starting the bot:

   ```bash
   venv/bin/python bot.py --check
   ```

7. Start the bot in the foreground for a quick test:

   ```bash
   venv/bin/python bot.py
   ```

   Press `Ctrl+C` to stop it, then set it up as a service below so it keeps running.

Use `venv/bin/python bot.py` (or activate the venv with `source venv/bin/activate`) instead of plain `python3 bot.py`. Dependencies are installed inside `venv`, not system-wide.

## Customizing messages and emojis

Everything the bot sends to Discord is controlled by `MSG_*`, `STATE_*`, `ADVANCEMENT_*` and `LOG_*` lines in `.env`.

- Put message text in double quotes. Use `\n` for a new line.
- Paste real Unicode emojis directly, for example `💾 Saving world...` or `🟡 Starting…`.
- Custom/server emojis use Discord's format: `<:name:emoji_id>`.
- `{placeholders}` are filled in by the bot. Each setting in `.env` has a comment listing its placeholders.
- Delete a line from `.env` to fall back to the default built into `bot.py`.

Example: changing `!status`:

```env
MSG_STATUS_ONLINE="📊 Status: {state}{shutdown_suffix}\n👥 Players online: {online}\n🕗 Runtime: {runtime}"
```

## Configuration notes

- Never commit `.env` — it contains your bot token and AMP password. Only `.env.example` belongs in git.
- `bot.py` reads `.env` from the same folder as the script. It supports UTF-8 and UTF-16 `.env` files.
- The bot needs the Discord **Message Content** intent enabled in the Developer Portal.

## Run automatically with systemd (Linux server)

On the server, create the service file:

```bash
sudo nano /etc/systemd/system/mc-discord-bot.service
```

Paste this, replacing `YOUR_USER` with your Linux username (the project is expected in `/home/YOUR_USER/mc-discord-bot`):

```ini
[Unit]
Description=Minecraft Discord Bot
After=network-online.target
Wants=network-online.target

[Service]
User=YOUR_USER
WorkingDirectory=/home/YOUR_USER/mc-discord-bot
ExecStart=/home/YOUR_USER/mc-discord-bot/venv/bin/python -u bot.py
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

Save with `Ctrl+O`, Enter, then `Ctrl+X`, and enable it:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now mc-discord-bot
journalctl -u mc-discord-bot -n 30 --no-pager
```

Useful service commands:

```bash
sudo systemctl restart mc-discord-bot   # restart after editing bot.py or .env
sudo systemctl stop mc-discord-bot      # stop the bot
journalctl -u mc-discord-bot -f         # follow live logs (Ctrl+C to exit)
```
