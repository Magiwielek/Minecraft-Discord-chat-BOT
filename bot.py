#!/usr/bin/env python3
"""
Minecraft (AMP) + Discord bridge.
Commands: !help  !status  !start  !break
Usage:    python3 bot.py --check   (AMP check, stdlib only)
          python3 bot.py           (run the bot)
Tasks: console_poller, status_watcher, presence_updater, idle_watchdog.
All messages, emojis and settings are configurable in .env.
"""
import asyncio, io, json, os, re, socket, ssl, struct, sys, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone
# ===========================================================================
#  AMP self-check mode:  python3 bot.py --check   (stdlib only)
# ===========================================================================
def _env_text():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    try:
        raw = open(path, "rb").read()
    except OSError:
        return "", path
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace"), path
    return raw.decode("utf-8-sig", errors="replace"), path


def _load_env_file():
    text, _ = _env_text()
    try:
        for line in text.splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    except Exception as e:
        print("Could not read .env:", e)
def _http_post(url, endpoint, payload):
    req = urllib.request.Request(url.rstrip("/") + "/API/" + endpoint, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "text/javascript", "User-Agent": "amp-check/1.0"}, method="POST")
    ctx = ssl._create_unverified_context() if url.lower().startswith("https") else None
    with urllib.request.urlopen(req, timeout=20, context=ctx) as r:
        return json.loads(r.read().decode("utf-8", errors="replace"))
def _varint(n):
    out = b""
    n &= 0xFFFFFFFF
    while True:
        b = n & 0x7F
        n >>= 7
        if not n:
            return out + bytes([b])
        out += bytes([b | 0x80])
def _read_varint(sock):
    num = shift = 0
    while True:
        chunk = sock.recv(1)
        if not chunk:
            raise ConnectionError("connection closed while reading varint")
        b = chunk[0]
        num |= (b & 0x7F) << shift
        if not (b & 0x80):
            return num
        shift += 7
        if shift > 35:
            raise ValueError("varint too big")
def _mc_ping(host, port, timeout=4.0):
    with socket.create_connection((host, port), timeout=timeout) as s:
        host_b = host.encode("utf-8")
        payload = b"\x00" + _varint(763) + _varint(len(host_b)) + host_b + struct.pack(">H", port) + _varint(1)
        s.sendall(_varint(len(payload)) + payload + _varint(1) + b"\x00")
        _read_varint(s)
        if _read_varint(s) != 0:
            raise ValueError("unexpected packet id")
        length, data = _read_varint(s), b""
        while len(data) < length:
            chunk = s.recv(length - len(data))
            if not chunk:
                break
            data += chunk
        return json.loads(data.decode("utf-8", errors="replace"))
_STATE_NAMES = {0: "Stopped", 5: "PreStart", 7: "Configuring", 10: "Starting", 20: "Ready", 30: "Restarting",
                40: "Stopping", 45: "PreparingForSleep", 50: "Sleeping", 60: "Waiting", 70: "Installing", 75: "Updating",
                80: "AwaitingUserInput", 100: "Failed", 200: "Suspended", 250: "Maintenance", 999: "Indeterminate"}
def run_check():
    _load_env_file()
    url, user = (os.environ.get("AMP_URL") or "").strip(), os.environ.get("AMP_USER") or ""
    pw, token = os.environ.get("AMP_PASSWORD") or "", os.environ.get("AMP_TOKEN") or ""
    mc_host, mc_port = os.environ.get("MC_HOST", "127.0.0.1"), int(os.environ.get("MC_PORT", "25565"))
    print("=== AMP connection check ===")
    if not url or not user or not pw or pw == "PASTE_AMP_PASSWORD_HERE":
        print("MISSING: fill AMP_URL, AMP_USER, AMP_PASSWORD in .env next to this script."); raise SystemExit(2)
    print("AMP_URL :", url, "\nAMP_USER:", user, "\nAMP_PASS:", "*" * len(pw))
    try:
        login = _http_post(url, "Core/Login", {"username": user, "password": pw, "token": token, "rememberMe": False})
    except urllib.error.HTTPError as e:
        print(f"HTTP ERROR {e.code}: {e.reason}")
        try: print(e.read().decode("utf-8", "replace")[:500])
        except Exception: pass
        raise SystemExit(1)
    except Exception as e:
        print("CANNOT REACH AMP:", type(e).__name__, e)
        print("On the server, the instance API should be http://127.0.0.1:8084/ (check 'ss -ltnp')."); raise SystemExit(1)
    if not login.get("success"):
        print("LOGIN FAILED:", login.get("resultReason"), "| result =", login.get("result"))
        if login.get("result") == 40 or "twofactor" in str(login.get("resultReason", "")).lower():
            print("Hint: 2FA is enabled on this AMP account -> use a dedicated AMP user without 2FA.")
        raise SystemExit(1)
    sid = login["sessionID"]; print("LOGIN OK   (sessionID:", sid[:8] + "…", ")")
    try:
        r = _http_post(url, "Core/GetStatus", {"SESSIONID": sid}); raw = r.get("State", r.get("state"))
        print("STATUS OK  State =", _STATE_NAMES.get(raw, str(raw)) if isinstance(raw, int) else str(raw), "| Uptime =", r.get("Uptime", "?"))
    except Exception as e: print("GetStatus failed:", e)
    try:
        r = _http_post(url, "Core/GetModuleInfo", {"SESSIONID": sid})
        print("MODULE OK  ModuleName =", r.get("ModuleName"), "| SupportsSleep =", r.get("SupportsSleep"))
    except Exception as e: print("GetModuleInfo failed:", e)
    print(f"=== Minecraft ping {mc_host}:{mc_port} ===")
    try:
        info = _mc_ping(mc_host, mc_port); p = info.get("players") or {}
        print(f"MC PING OK version={(info.get('version') or {}).get('name', '?')} players={p.get('online')}/{p.get('max')}")
    except Exception as e:
        print("MC PING failed:", type(e).__name__, e)
        print("(Normal if the server is currently Stopped. If it IS running: check enable-status=true and MC_PORT.)")
    print("=== ALL DONE ===")
if "--check" in sys.argv[1:]:
    run_check()
    sys.exit(0)
# ===========================================================================
#  Bot mode
# ===========================================================================
import discord
from discord.ext import commands, tasks
from dotenv import load_dotenv
from ampapi.auth import BasicAuthProvider
from ampapi.modules import Minecraft
from mcstatus import JavaServer
load_dotenv(stream=io.StringIO(_env_text()[0]))
# --------------------------------------------------------------------------- config
TOKEN, AMP_URL = os.environ["DISCORD_TOKEN"], os.environ["AMP_URL"]
AMP_USER, AMP_PASSWORD = os.environ["AMP_USER"], os.environ["AMP_PASSWORD"]
ADMIN_ROLE_ID = int(os.environ.get("ADMIN_ROLE_ID") or 0)
CHAT_CHANNEL_ID = int(os.environ.get("CHAT_CHANNEL_ID") or 0)
MC_HOST, MC_PORT = os.environ.get("MC_HOST", "127.0.0.1"), int(os.environ.get("MC_PORT", "25565"))
IDLE_MINUTES = int(os.environ.get("IDLE_MINUTES", "15"))
TURN_OFF_IF_NO_PLAYERS = os.environ.get("TURN_OFF_IF_NO_PLAYERS", "1").strip().lower() in ("1", "true", "yes", "on")
BREAK_MINUTES = int(os.environ.get("BREAK_MINUTES", "15"))
IDLE_AFTER = timedelta(seconds=int(_s)) if (_s := os.environ.get("IDLE_SECONDS")) else timedelta(minutes=IDLE_MINUTES)
amp = Minecraft(BasicAuthProvider(panelUrl=AMP_URL, username=AMP_USER, password=AMP_PASSWORD))
# --------------------------------------------------------------------------- editable messages / emojis
# Emojis are stored as real unicode emojis in .env (custom ones as <:name:id>).
MSG = {
    "STATE_READY": "🟢 Online", "STATE_STOPPED": "🔴 Stopped",
    "STATE_STARTING": "🟡 Starting…", "STATE_STOPPING": "🟡 Stopping…",
    "STATE_RESTARTING": "🟡 Restarting…", "STATE_SLEEPING": "🌙 Sleeping",
    "STATE_PREPARING_FOR_SLEEP": "🌙 Preparing for sleep…", "STATE_INSTALLING": "🟡 Installing…",
    "STATE_UPDATING": "🟡 Updating…", "STATE_FAILED": "🔴 Failed", "STATE_OTHER": "🟡 {name}",
    "MSG_HELP": "❓ !help\n📊 !status - Shows players online and session runtime\n▶️ !start - Starts the server\n⏳ !break - Delays turning off by {break_minutes} minutes",
    "MSG_STATUS_ONLINE": "📊 Status: {state}{shutdown_suffix}\n👥 Players online: {online}\n🕗 Runtime: {runtime}",
    "MSG_STATUS_OFFLINE": "📊 Status: {state}\n👥 Players online: 0",
    "MSG_STATUS_SHUTDOWN_SUFFIX": " (till shutdown {countdown})", "MSG_RUNTIME_UNKNOWN": "unknown",
    "MSG_AMP_ERROR": "⚠️ AMP error: {error}", "MSG_ADMIN_ONLY": "❌ You need the admin role to do that.",
    "MSG_STARTING": "▶️ Starting...", "MSG_START_FAILED": "❌ Failed: {reason}",
    "MSG_BREAK_NONE": "ℹ️ There is no shutdown scheduled right now.",
    "MSG_BREAK_DELAYED": "⏳ Shutdown delayed by {break_minutes} minutes.",
    "MSG_IDLE_WARNING": "⚠️ Nobody online on the server, turning off in {mins_left} {unit}\n⏳ !break to delay the shutdown by {break_minutes} minutes",
    "WORD_MINUTE": "minute", "WORD_MINUTES": "minutes", "MSG_SAVING_WORLD": "💾 Saving world...",
    "MSG_SHUTDOWN_SUMMARY": "🔴 Server stopped\n🕗 Runtime = {runtime}\n🫂 Players this session:\n{players}\n▶️ If you want to turn on the server again please use !start",
    "MSG_SHUTDOWN_PLAYER": "- {player}", "MSG_SHUTDOWN_NO_PLAYERS": "- none", "MSG_SERVER_STARTED": "🚀 Started",
    "MSG_PRESENCE": "Status {state}{shutdown_suffix}", "MSG_PRESENCE_SHUTDOWN_SUFFIX": " ({countdown} till shutdown)",
    "MSG_PLAYER_CHAT": "{head} **{player}** {message}", "MSG_PLAYER_JOINED": "➡️ **{player}** joined the game",
    "MSG_PLAYER_LEFT": "⬅️ **{player}** left the game",
    "MSG_COMMAND_USED": "⌨️ **{player}** used a command - {command}",
    "MSG_ADVANCEMENT": "{head} **{player}** {action} **[{title}]** 🏆",
    "ADVANCEMENT_MADE": "has made the advancement", "ADVANCEMENT_GOAL": "has reached the goal",
    "ADVANCEMENT_CHALLENGE": "has completed the challenge", "MSG_DEATH": "💀 {message}",
    "MC_DISCORD_PREFIX": "[Discord]", "MC_DISCORD_NAME_FORMAT": "<{name}>", "MC_DISCORD_TEXT_FORMAT": "{text}",
    "MC_DISCORD_ATTACHMENT": " [attachment]",
    "LOG_LOGGED_IN": "Logged in as {user}", "LOG_HEAD_LOAD_ERROR": "Could not load head emojis: {error}",
    "LOG_HEAD_RELOAD_ERROR": "Could not reload head emojis: {error}", "LOG_HEAD_EMOJI_ERROR": "Head emoji error: {name} {error}",
    "LOG_MC_RELAY_ERROR": "Discord->MC relay error: {error}", "LOG_UPDATES_ERROR": "AMP GetUpdates error: {error}",
    "LOG_SERVER_READY": "Server is ready -> announcing Started", "LOG_PRESENCE_ERROR": "Presence update error: {error}",
    "LOG_AMP_STATUS_ERROR": "AMP status error: {error}", "LOG_MC_PING_FAILED": "Minecraft ping failed: {error}",
    "LOG_PLAYER_JOINED": "Player joined — idle timer reset", "LOG_IDLE_COUNTDOWN": "0 players online — idle countdown ({minutes} min) started",
    "LOG_SAVE_ALL_FAILED": "save-all failed: {error}", "LOG_WORLD_SAVED": "World saved to disk.",
    "LOG_SAVE_TIMEOUT": "No 'Saved the game' in 120 s — stopping anyway (stop saves again).",
    "LOG_STOP_FAILED": "Stop call failed: {error}", "LOG_STOPPED_CLEANLY": "Idle timeout -> server stopped cleanly.",
    "LOG_STOP_TIMEOUT": "Server still not Stopped after 180 s — check the AMP console.",
}
STATE_TEXT = {"Ready": "STATE_READY", "Stopped": "STATE_STOPPED", "Starting": "STATE_STARTING", "Stopping": "STATE_STOPPING",
              "Restarting": "STATE_RESTARTING", "Sleeping": "STATE_SLEEPING", "PreparingForSleep": "STATE_PREPARING_FOR_SLEEP",
              "Installing": "STATE_INSTALLING", "Updating": "STATE_UPDATING", "Failed": "STATE_FAILED"}
ADV_ACTIONS = {"has made the advancement": "ADVANCEMENT_MADE", "has reached the goal": "ADVANCEMENT_GOAL",
               "has completed the challenge": "ADVANCEMENT_CHALLENGE"}
_VAR_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
def _raw(key, default=""):
    val = os.environ.get(key)
    return (default if val is None else val).replace("\\n", "\n")
def _fmt(key, default, fields):
    return _VAR_RE.sub(lambda m: str(fields[m.group(1)]) if m.group(1) in fields else m.group(0), _raw(key, default))
def M(key, **fields):
    return _fmt(key, MSG[key], fields)  # .env message -> placeholders filled
P = M  # alias used by the Minecraft in-game chat templates
def _color(key, default):
    return _raw(key, default).strip() or default
# --------------------------------------------------------------------------- helpers
JOIN_RE = re.compile(r"\b([A-Za-z0-9_]{1,16}) (joined|left) the game\b")
SAVE_RE = re.compile(r"Saved the (?:game|world)", re.IGNORECASE)
DEATH_RE = re.compile(r"^([A-Za-z0-9_]{1,16}) (?:was |got |died|drowned|burned|burnt|fell|froze|starved|suffocated|blew up|"
    r"hit the ground|tried to swim in lava|went up in flames|walked into |experienced kinetic energy|discovered |didn't want to live|withered away)")
ADV_RE = re.compile(r"^([A-Za-z0-9_]{1,16}) (has made the advancement|has reached the goal|has completed the challenge) \[(.+?)\]")
CMD_RE = re.compile(r"^([A-Za-z0-9_]{1,16}) (?:issued server command:|used (?:a )?command[:\-]) /?([A-Za-z0-9_]+)")
_save_done = asyncio.Event()
_idle_deadline = _prev_state = _session_started_at = _last_channel_id = _last_presence = None
_idle_warned = _stopping = _console_primed = False
_session_players = set()
def clean_line(s):
    return re.sub(r"§.", "", re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", s)).strip()
def fmt_td(td, countdown=False):
    total = max(0, int(td.total_seconds()))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m}m {s}s"
    return f"{m}m {s}s" if (m or countdown) else f"{s}s"
def state_text(name):
    return M(STATE_TEXT[name]) if name in STATE_TEXT else M("STATE_OTHER", name=name)
async def get_state():
    st = await asyncio.to_thread(lambda: amp.Core.GetStatus())
    return getattr(st.State, "name", str(st.State))
def players_info():
    st = JavaServer(MC_HOST, MC_PORT).status()
    names = [p.name for p in (st.players.sample or []) if getattr(p, "name", None) and p.name != "Anonymous Player"]
    return st.players.online, names
HEAD_EMOJIS, _head_lock = {}, asyncio.Lock()
def _download_head(name):
    with urllib.request.urlopen(f"https://api.mojang.com/users/profiles/minecraft/{name}", timeout=10) as r:
        uuid = json.loads(r.read().decode("utf-8"))["id"]
    with urllib.request.urlopen(f"https://minotar.net/helm/{uuid}/64.png", timeout=10) as r:
        return r.read()
async def load_head_emojis():
    for e in await bot.fetch_application_emojis():
        HEAD_EMOJIS[e.name] = str(e)
async def head_emoji(name):
    async with _head_lock:
        if name in HEAD_EMOJIS:
            return HEAD_EMOJIS[name]
        try:
            data = await asyncio.to_thread(_download_head, name)
            HEAD_EMOJIS[name] = str(await bot.create_application_emoji(name=name, image=data))
        except Exception as e:
            print(M("LOG_HEAD_EMOJI_ERROR", name=name, error=e))
            try: await load_head_emojis()
            except Exception as le: print(M("LOG_HEAD_RELOAD_ERROR", error=le))
        return HEAD_EMOJIS.get(name, "")
def is_admin(member):
    return ADMIN_ROLE_ID == 0 or (isinstance(member, discord.Member) and any(r.id == ADMIN_ROLE_ID for r in member.roles))
async def announce(text):
    cid = CHAT_CHANNEL_ID or _last_channel_id
    ch = bot.get_channel(cid) if cid else None
    if ch is not None:
        await ch.send(text)
async def status_message():
    state = await get_state()
    if state != "Ready":
        return M("MSG_STATUS_OFFLINE", state=state_text(state))
    try: online, _ = await asyncio.to_thread(players_info)
    except Exception: online = "?"
    runtime = fmt_td(datetime.now(timezone.utc) - _session_started_at) if _session_started_at else M("MSG_RUNTIME_UNKNOWN")
    suffix = ""
    if online == 0 and _idle_deadline is not None:
        suffix = M("MSG_STATUS_SHUTDOWN_SUFFIX", countdown=fmt_td(_idle_deadline - datetime.now(timezone.utc), True))
    return M("MSG_STATUS_ONLINE", state=state_text(state), shutdown_suffix=suffix, online=online, runtime=runtime)
# --------------------------------------------------------------------------- bot + commands
intents = discord.Intents.default()
intents.message_content = intents.members = True
bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)
@bot.event
async def on_ready():
    print(M("LOG_LOGGED_IN", user=bot.user))
    if not HEAD_EMOJIS:
        try: await load_head_emojis()
        except Exception as e: print(M("LOG_HEAD_LOAD_ERROR", error=e))
    for task in (console_poller, status_watcher, idle_watchdog, presence_updater):
        if not task.is_running():
            task.start()
@bot.command(name="help")
async def help_cmd(ctx):
    global _last_channel_id
    _last_channel_id = ctx.channel.id
    await ctx.send(f"```\n{M('MSG_HELP', break_minutes=BREAK_MINUTES)}\n```")
@bot.command(name="status")
async def status_cmd(ctx):
    global _last_channel_id
    _last_channel_id = ctx.channel.id
    try: await ctx.send(await status_message())
    except Exception as e: await ctx.send(M("MSG_AMP_ERROR", error=e))
@bot.command(name="start")
async def start_cmd(ctx):
    global _last_channel_id
    _last_channel_id = ctx.channel.id
    if not is_admin(ctx.author):
        return await ctx.send(M("MSG_ADMIN_ONLY"))
    try:
        state = await get_state()
        if state == "Ready":
            return await ctx.send(await status_message())
        await ctx.send(M("MSG_STARTING"))
        if state in ("Starting", "Installing", "Updating", "Restarting"):
            return
        res = await asyncio.to_thread(lambda: amp.api_call("Core/Start", {}))
        if isinstance(res, dict) and (res.get("Status") is False or res.get("success") is False):
            await ctx.send(M("MSG_START_FAILED", reason=res.get("Reason") or res.get("resultReason") or res))
    except Exception as e:
        await ctx.send(M("MSG_AMP_ERROR", error=e))
@bot.command(name="break")
async def break_cmd(ctx):
    global _last_channel_id, _idle_deadline, _idle_warned
    _last_channel_id = ctx.channel.id
    if _idle_deadline is None:
        return await ctx.send(M("MSG_BREAK_NONE"))
    _idle_deadline += timedelta(minutes=BREAK_MINUTES)
    _idle_warned = False
    await ctx.send(M("MSG_BREAK_DELAYED", break_minutes=BREAK_MINUTES))
    try: await ctx.send(await status_message())
    except Exception as e: await ctx.send(M("MSG_AMP_ERROR", error=e))
@bot.event
async def on_message(message):
    if message.author.bot or message.webhook_id is not None:
        return
    # Discord -> Minecraft relay (skip commands and slash-like text)
    if CHAT_CHANNEL_ID and message.channel.id == CHAT_CHANNEL_ID and not message.content.strip().startswith(("/", "!")):
        text = message.clean_content.replace("\n", " ").strip()[:400]
        if message.content.strip():
            if message.attachments:
                text += _raw("MC_DISCORD_ATTACHMENT", MSG["MC_DISCORD_ATTACHMENT"])
            try:
                if await get_state() == "Ready":
                    payload = json.dumps({"text": "", "extra": [
                        {"text": P("MC_DISCORD_PREFIX"), "color": _color("MC_DISCORD_PREFIX_COLOR", "light_purple")},
                        {"text": P("MC_DISCORD_NAME_FORMAT", name=message.author.display_name), "color": _color("MC_DISCORD_NAME_COLOR", "white")},
                        {"text": P("MC_DISCORD_TEXT_FORMAT", text=text), "color": _color("MC_DISCORD_TEXT_COLOR", "white")}]})
                    await asyncio.to_thread(lambda: amp.Core.SendConsoleMessage(f"tellraw @a {payload}"))
            except Exception as e:
                print(M("LOG_MC_RELAY_ERROR", error=e))
    await bot.process_commands(message)
# --------------------------------------------------------------------------- Minecraft -> Discord
@tasks.loop(seconds=2)
async def console_poller():
    global _console_primed
    try: updates = await asyncio.to_thread(lambda: amp.Core.GetUpdates())
    except Exception as e:
        print(M("LOG_UPDATES_ERROR", error=e)); return
    entries = (updates.get("ConsoleEntries") or []) if isinstance(updates, dict) else (getattr(updates, "ConsoleEntries", None) or [])
    if not _console_primed:
        _console_primed = True; return
    channel = bot.get_channel(CHAT_CHANNEL_ID) if CHAT_CHANNEL_ID else None
    for entry in entries:
        g = entry.get if isinstance(entry, dict) else lambda k: getattr(entry, k, "")
        contents, etype, source = g("Contents") or "", g("Type") or "", g("Source") or ""
        if etype == "Chat" and source:  # 1) player chat (AMP entries marked Chat)
            line = clean_line(str(contents))
            if line:
                _session_players.add(source)
                if channel is not None:
                    await channel.send(M("MSG_PLAYER_CHAT", head=await head_emoji(source), player=source, message=line).strip())
            continue
        if etype.lower() == "command" and source:  # 2) command entries, if AMP classifies them as such
            line = clean_line(str(contents)).lstrip("/")
            if line:
                _session_players.add(source)
                if channel is not None:
                    await channel.send(M("MSG_COMMAND_USED", player=source, command=line.split()[0].lower()))
            continue
        for raw in str(contents).splitlines():  # 3) console lines: saves, joins, commands, advancements, deaths
            line = clean_line(raw)
            if not line:
                continue
            if SAVE_RE.search(line):
                _save_done.set()
            elif m := JOIN_RE.search(line):
                if m.group(2) == "joined":
                    _session_players.add(m.group(1))
                if channel is not None:
                    await channel.send(M("MSG_PLAYER_JOINED" if m.group(2) == "joined" else "MSG_PLAYER_LEFT", player=m.group(1)))
            elif m := CMD_RE.search(line):
                _session_players.add(m.group(1))
                if channel is not None:
                    await channel.send(M("MSG_COMMAND_USED", player=m.group(1), command=m.group(2).lower()))
            elif m := ADV_RE.search(line):
                if channel is not None:
                    await channel.send(M("MSG_ADVANCEMENT", head=await head_emoji(m.group(1)), player=m.group(1), action=M(ADV_ACTIONS[m.group(2)]), title=m.group(3)).strip())
            elif DEATH_RE.search(line) and channel is not None:
                await channel.send(M("MSG_DEATH", message=line))
# --------------------------------------------------------------------------- state watcher ("Started")
@tasks.loop(seconds=5)
async def status_watcher():
    global _prev_state, _session_started_at, _session_players, _idle_deadline, _idle_warned
    try: cur = await get_state()
    except Exception: return
    if _prev_state is None:
        _prev_state = cur
        if cur == "Ready" and _session_started_at is None:
            _session_started_at = datetime.now(timezone.utc)
        return
    if cur == _prev_state:
        return
    prev, _prev_state = _prev_state, cur
    if cur == "Ready":
        _session_started_at, _session_players, _idle_deadline, _idle_warned = datetime.now(timezone.utc), set(), None, False
        print(M("LOG_SERVER_READY"))
        await announce(M("MSG_SERVER_STARTED"))
        await announce(await status_message())
    elif prev == "Ready":
        _idle_deadline, _idle_warned = None, False
# --------------------------------------------------------------------------- activity status
@tasks.loop(seconds=15)
async def presence_updater():
    global _last_presence
    try: state = await get_state()
    except Exception: return
    suffix = ""
    if state == "Ready":
        try: online, _ = await asyncio.to_thread(players_info)
        except Exception: online = None
        if online == 0 and _idle_deadline is not None:
            suffix = M("MSG_PRESENCE_SHUTDOWN_SUFFIX", countdown=fmt_td(_idle_deadline - datetime.now(timezone.utc), True))
    text = M("MSG_PRESENCE", state=state_text(state), shutdown_suffix=suffix)
    if text != _last_presence:
        try:
            await bot.change_presence(activity=discord.Game(name=text[:128])); _last_presence = text
        except Exception as e:
            print(M("LOG_PRESENCE_ERROR", error=e))
# --------------------------------------------------------------------------- idle watchdog
@tasks.loop(seconds=30)
async def idle_watchdog():
    global _idle_deadline, _idle_warned, _stopping
    if _stopping:
        return
    if not TURN_OFF_IF_NO_PLAYERS:
        _idle_deadline, _idle_warned = None, False
        return
    try: state = await get_state()
    except Exception as e:
        print(M("LOG_AMP_STATUS_ERROR", error=e)); return
    if state != "Ready":
        _idle_deadline, _idle_warned = None, False
        return
    try: online, names = await asyncio.to_thread(players_info)
    except Exception as e:
        print(M("LOG_MC_PING_FAILED", error=e)); return
    _session_players.update(names)
    now = datetime.now(timezone.utc)
    if online > 0:
        if _idle_deadline is not None:
            print(M("LOG_PLAYER_JOINED"))
        _idle_deadline, _idle_warned = None, False
        return
    if _idle_deadline is None:
        _idle_deadline, _idle_warned = now + IDLE_AFTER, False
        print(M("LOG_IDLE_COUNTDOWN", minutes=IDLE_MINUTES))
        return
    remaining = (_idle_deadline - now).total_seconds()
    if remaining <= min(300.0, IDLE_AFTER.total_seconds()) and not _idle_warned:
        _idle_warned = True
        mins_left = max(1, int((remaining + 59) // 60))
        unit = M("WORD_MINUTE") if mins_left == 1 else M("WORD_MINUTES")
        await announce(M("MSG_IDLE_WARNING", mins_left=mins_left, unit=unit, break_minutes=BREAK_MINUTES))
    if remaining <= 0:
        _idle_deadline, _stopping = None, True
        try: await save_and_stop()
        finally: _stopping = False
def shutdown_summary():
    runtime = fmt_td(datetime.now(timezone.utc) - _session_started_at) if _session_started_at else M("MSG_RUNTIME_UNKNOWN")
    players = sorted(_session_players)
    lines = "\n".join(M("MSG_SHUTDOWN_PLAYER", player=p) for p in players) if players else M("MSG_SHUTDOWN_NO_PLAYERS")
    return M("MSG_SHUTDOWN_SUMMARY", runtime=runtime, players=lines)
async def save_and_stop():
    await announce(M("MSG_SAVING_WORLD"))  # 1) save and wait for Minecraft's confirmation line
    _save_done.clear()
    try: await asyncio.to_thread(lambda: amp.Core.SendConsoleMessage("save-all flush"))
    except Exception as e: print(M("LOG_SAVE_ALL_FAILED", error=e))
    try:
        await asyncio.wait_for(_save_done.wait(), timeout=120); print(M("LOG_WORLD_SAVED"))
    except asyncio.TimeoutError:
        print(M("LOG_SAVE_TIMEOUT"))
    try: await asyncio.to_thread(lambda: amp.api_call("Core/Stop", {}))  # 2) graceful shutdown
    except Exception as e:
        print(M("LOG_STOP_FAILED", error=e)); return
    deadline = datetime.now(timezone.utc) + timedelta(seconds=180)  # 3) wait until the process really exited
    while datetime.now(timezone.utc) < deadline:
        await asyncio.sleep(3)
        try: state = await get_state()
        except Exception: continue
        if state == "Stopped":
            print(M("LOG_STOPPED_CLEANLY"))
            await announce(shutdown_summary()); return
    print(M("LOG_STOP_TIMEOUT"))
async def _wait_ready():
    await bot.wait_until_ready()
for _task in (console_poller, status_watcher, idle_watchdog, presence_updater):
    _task.before_loop(_wait_ready)
if __name__ == "__main__":
    bot.run(TOKEN)
