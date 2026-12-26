# ==========================================================
# Naira Telegram Business / Secretary Mode
# Handles Telegram Bot API business_connection and business_message
# updates delivered to the shared HTTP webhook.
# ==========================================================

import asyncio
import logging
import os

import aiohttp
from pyrogram import filters

from ArtistMusic import app, config
from ArtistMusic.plugins.ai_autoreply import _ask_ai, _db, _save, API_KEY

log = logging.getLogger("ArtistMusic.business_secretary")
BOT_API = f"https://api.telegram.org/bot{config.BOT_TOKEN}"
WEBHOOK_URL = os.getenv("TELEGRAM_BUSINESS_WEBHOOK_URL", "").strip()
WEBHOOK_SECRET = os.getenv("TELEGRAM_BUSINESS_WEBHOOK_SECRET", "").strip()
_enabled_default = os.getenv("BUSINESS_SECRETARY_ENABLED", "false").lower() in ("1", "true", "yes", "on")
_locks = {}


def _init_db():
    with _db() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS business_connections (
                connection_id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL DEFAULT 0,
                is_enabled INTEGER NOT NULL DEFAULT 0,
                can_reply INTEGER NOT NULL DEFAULT 0,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS business_settings (
                setting TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS business_processed_updates (
                update_id INTEGER PRIMARY KEY,
                processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        conn.execute(
            "INSERT OR IGNORE INTO business_settings(setting, value) VALUES('enabled', ?)",
            ("1" if _enabled_default else "0",),
        )


def _is_enabled():
    _init_db()
    with _db() as conn:
        row = conn.execute(
            "SELECT value FROM business_settings WHERE setting='enabled'"
        ).fetchone()
    return bool(row and row[0] == "1")


def _set_enabled(value):
    _init_db()
    with _db() as conn:
        conn.execute(
            """INSERT INTO business_settings(setting, value) VALUES('enabled', ?)
               ON CONFLICT(setting) DO UPDATE SET value=excluded.value""",
            ("1" if value else "0",),
        )


def _connection_count():
    _init_db()
    with _db() as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM business_connections WHERE is_enabled=1 AND can_reply=1"
        ).fetchone()[0]


async def _api(method, payload):
    timeout = aiohttp.ClientTimeout(total=20, connect=8)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(f"{BOT_API}/{method}", json=payload) as response:
            data = await response.json(content_type=None)
            if response.status != 200 or not isinstance(data, dict) or not data.get("ok"):
                description = data.get("description", "Telegram Bot API request failed") if isinstance(data, dict) else "Invalid Telegram response"
                raise RuntimeError(f"{method}: {description}")
            return data.get("result")


async def configure_business_webhook():
    """Register the Railway HTTPS endpoint when both webhook settings are present."""
    if not WEBHOOK_URL and not WEBHOOK_SECRET:
        log.info("Business Secretary webhook is not configured; set its Railway variables to enable it.")
        return
    if not WEBHOOK_URL or not WEBHOOK_SECRET:
        log.error("Business Secretary needs both TELEGRAM_BUSINESS_WEBHOOK_URL and TELEGRAM_BUSINESS_WEBHOOK_SECRET.")
        return
    if not WEBHOOK_URL.startswith("https://"):
        log.error("Business Secretary webhook URL must use HTTPS.")
        return
    if not (1 <= len(WEBHOOK_SECRET) <= 256) or any(
        ch not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-" for ch in WEBHOOK_SECRET
    ):
        log.error("Business Secretary webhook secret contains unsupported characters.")
        return

    try:
        result = await _api("setWebhook", {
            "url": WEBHOOK_URL,
            "secret_token": WEBHOOK_SECRET,
            "allowed_updates": [
                "business_connection",
                "business_message",
                "edited_business_message",
                "deleted_business_messages",
            ],
            "drop_pending_updates": False,
        })
        log.info("Telegram Business webhook configured: %s", bool(result))
    except Exception:
        log.exception("Could not configure Telegram Business webhook.")


def _store_connection(connection):
    rights = connection.get("rights") or {}
    user = connection.get("user") or {}
    with _db() as conn:
        conn.execute(
            """INSERT INTO business_connections
               (connection_id, user_id, is_enabled, can_reply, updated_at)
               VALUES(?, ?, ?, ?, CURRENT_TIMESTAMP)
               ON CONFLICT(connection_id) DO UPDATE SET
                   user_id=excluded.user_id,
                   is_enabled=excluded.is_enabled,
                   can_reply=excluded.can_reply,
                   updated_at=CURRENT_TIMESTAMP""",
            (
                connection.get("id", ""),
                int(user.get("id") or 0),
                1 if connection.get("is_enabled") else 0,
                1 if rights.get("can_reply") else 0,
            ),
        )


async def process_business_update(update):
    """Process one Telegram webhook update. Returns False only when it should be retried."""
    _init_db()
    connection_update = update.get("business_connection")
    if isinstance(connection_update, dict):
        if connection_update.get("id"):
            _store_connection(connection_update)
            log.info(
                "Business connection updated: enabled=%s can_reply=%s",
                bool(connection_update.get("is_enabled")),
                bool((connection_update.get("rights") or {}).get("can_reply")),
            )
        return True

    message = update.get("business_message")
    if not isinstance(message, dict):
        return True

    update_id = update.get("update_id")
    if update_id is not None:
        with _db() as conn:
            if conn.execute(
                "SELECT 1 FROM business_processed_updates WHERE update_id=?",
                (int(update_id),),
            ).fetchone():
                return True

    if not _is_enabled():
        return True

    connection_id = message.get("business_connection_id")
    chat = message.get("chat") or {}
    sender = message.get("from") or {}
    chat_id = chat.get("id")
    sender_id = sender.get("id")
    if not connection_id or not chat_id or chat.get("type") != "private":
        return True

    # Refresh rights from Telegram so a restart never relies on stale local permissions.
    try:
        connection = await _api("getBusinessConnection", {"business_connection_id": connection_id})
    except Exception:
        log.exception("Could not verify the Telegram Business connection.")
        return False

    if not connection.get("is_enabled") or not (connection.get("rights") or {}).get("can_reply"):
        _store_connection(connection)
        return True

    owner_id = (connection.get("user") or {}).get("id")
    if sender.get("is_bot") or (owner_id and sender_id == owner_id):
        return True

    text = (message.get("text") or message.get("caption") or "").strip()
    if not text or text.startswith("/"):
        return True

    if not API_KEY:
        log.error("Business Secretary cannot reply: SMART_CHAT_API_KEY is missing.")
        return False

    lock = _locks.setdefault(int(chat_id), asyncio.Lock())
    if lock.locked():
        return True

    async with lock:
        try:
            profile_name = " ".join(
                part for part in (sender.get("first_name"), sender.get("last_name")) if part
            ).strip() or (f"@{sender['username']}" if sender.get("username") else None)
            answer = await _ask_ai(int(chat_id), text, profile_name)
            _save(int(chat_id), "user", text)
            _save(int(chat_id), "assistant", answer)
            await _api("sendMessage", {
                "business_connection_id": connection_id,
                "chat_id": int(chat_id),
                "text": answer[:4000],
                "reply_parameters": {
                    "message_id": int(message.get("message_id")),
                    "allow_sending_without_reply": True,
                },
                "link_preview_options": {"is_disabled": True},
            })
            if update_id is not None:
                with _db() as conn:
                    conn.execute(
                        "INSERT OR IGNORE INTO business_processed_updates(update_id) VALUES(?)",
                        (int(update_id),),
                    )
            log.info("Business Secretary replied in chat %s.", chat_id)
            return True
        except Exception:
            log.exception("Business Secretary reply failed in chat %s.", chat_id)
            return False


@app.on_message(filters.command("secretary_on") & filters.user(config.OWNER_ID), group=92)
async def secretary_enable(_, message):
    _set_enabled(True)
    await message.reply_text(
        "💼 Naira Secretary Mode ON.\n"
        "Business messages will receive AI replies while this mode is enabled."
    )


@app.on_message(filters.command("secretary_off") & filters.user(config.OWNER_ID), group=92)
async def secretary_disable(_, message):
    _set_enabled(False)
    await message.reply_text("💼 Naira Secretary Mode OFF. Auto-replies are paused.")


@app.on_message(filters.command("secretary_status") & filters.user(config.OWNER_ID), group=92)
async def secretary_status(_, message):
    enabled = _is_enabled()
    connections = _connection_count()
    webhook_ready = bool(WEBHOOK_URL and WEBHOOK_SECRET)
    await message.reply_text(
        "💼 **Naira Secretary Status**\n\n"
        f"Auto-reply: {'ON' if enabled else 'OFF'}\n"
        f"Business connections with reply permission: {connections}\n"
        f"Webhook settings: {'configured' if webhook_ready else 'missing'}\n\n"
        "Note: Telegram does not expose the account owner's online/offline status to bots."
    )


_init_db()
log.info("Telegram Business Secretary plugin loaded.")
