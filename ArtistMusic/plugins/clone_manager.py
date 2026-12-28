"""Bot API clone manager. Clones run independently and do not share music/userbot sessions."""
import os
import re

from cryptography.fernet import Fernet, InvalidToken
from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler

from ArtistMusic import app, config, db, logger

_clients = {}
_pending = set()
_collection = db.db.clone_bots
MAX_CLONES_PER_USER = 3
_TOKEN_RE = re.compile(r"^\d{5,15}:[A-Za-z0-9_-]{20,}$")


def _cipher():
    key = os.getenv("CLONE_SECRET", "").strip()
    if not key:
        return None
    try:
        return Fernet(key.encode())
    except Exception:
        logger.error("CLONE_SECRET is invalid; clone feature is disabled.")
        return None


async def _clone_start(client, message):
    me = await client.get_me()
    await message.reply_text(
        f"👋 Hello! I am **{me.first_name}**.\n\n"
        "This is a Bot API clone. Use /help to see available commands."
    )


async def _clone_help(client, message):
    await message.reply_text(
        "🤖 **Clone Bot Help**\n\n"
        "/start - Start this bot\n"
        "/help - Show this help\n\n"
        "This clone runs independently. Music and voice-chat features are not included."
    )


async def _start_clone(token, owner_id, persist=True):
    cipher = _cipher()
    if cipher is None:
        raise RuntimeError("Clone storage is not configured. Ask the bot owner to set CLONE_SECRET.")

    probe = Client(
        name=f"naira_clone_{owner_id}_{len(_clients)}",
        api_id=config.API_ID,
        api_hash=config.API_HASH,
        bot_token=token,
        in_memory=True,
    )
    await probe.start()
    me = await probe.get_me()
    probe.add_handler(MessageHandler(_clone_start, filters.command(["start"])))
    probe.add_handler(MessageHandler(_clone_help, filters.command(["help"])))
    _clients[me.id] = {"client": probe, "owner_id": owner_id}

    if persist:
        encrypted = cipher.encrypt(token.encode()).decode()
        await _collection.update_one(
            {"_id": me.id},
            {"$set": {"owner_id": owner_id, "token": encrypted, "username": me.username or ""}},
            upsert=True,
        )
    return me


@app.on_message(filters.command(["clone"]) & filters.private)
async def clone_command(_, message):
    if not message.from_user:
        return
    if _cipher() is None:
        return await message.reply_text(
            "⚠️ Clone feature is not configured yet. Bot owner must add CLONE_SECRET in hosting Variables."
        )
    _pending.add(message.from_user.id)
    await message.reply_text(
        "🤖 **Bot Clone**\n\n"
        "BotFather se apne bot ka token bhejein. Token message turant delete kar diya jayega.\n"
        f"Limit: {MAX_CLONES_PER_USER} clones per user.\n"
        "Cancel karne ke liye /cancel bhejein."
    )


@app.on_message(filters.command(["cancel"]) & filters.private)
async def clone_cancel(_, message):
    if message.from_user:
        _pending.discard(message.from_user.id)
    await message.reply_text("Clone setup cancelled.")


@app.on_message(filters.private & filters.text, group=19)
async def clone_token_receiver(_, message):
    user = message.from_user
    if not user or user.id not in _pending or not message.text:
        return

    # Commands (including the original /clone update and /cancel) are not tokens.
    if message.text.lstrip().startswith("/"):
        return

    token = message.text.strip()
    if not _TOKEN_RE.fullmatch(token):
        return await message.reply_text(
            "❌ Token format sahi nahi hai. BotFather se poora token bhejein.\n"
            "Dobara token bhejein ya /cancel karein."
        )

    # Consume the pending state only after a token has the expected BotFather format.
    _pending.discard(user.id)
    try:
        await message.delete()
    except Exception:
        pass

    count = await _collection.count_documents({"owner_id": user.id})
    if count >= MAX_CLONES_PER_USER:
        return await message.reply_text(f"❌ Aapki clone limit {MAX_CLONES_PER_USER} hai.")

    try:
        me = await _start_clone(token, user.id)
        await message.reply_text(
            f"✅ Clone started: @{me.username or me.first_name}\n"
            f"Bot ID: <code>{me.id}</code>\n\n"
            "Note: Is clone mein sirf /start aur /help available hain; music/voice-chat features nahi."
        )
    except Exception:
        logger.warning("A clone token was rejected or clone startup failed.")
        _pending.add(user.id)
        await message.reply_text(
            "❌ Token invalid hai ya bot start nahi ho saka.\n"
            "Sahi BotFather token dobara bhejein ya /cancel karein."
        )


@app.on_message(filters.command(["clonelist"]) & filters.private)
async def clone_list(_, message):
    if not message.from_user:
        return
    docs = _collection.find({"owner_id": message.from_user.id})
    rows = [doc async for doc in docs]
    if not rows:
        return await message.reply_text("Aapka koi clone nahi hai. /clone se banayein.")
    lines = ["**Aapke Clones:**"]
    for doc in rows:
        username = doc.get("username") or "username unavailable"
        lines.append(f"• @{username} — <code>{doc['_id']}</code>")
    await message.reply_text("\n".join(lines))


@app.on_message(filters.command(["delclone"]) & filters.private)
async def clone_delete(_, message):
    if not message.from_user:
        return
    if len(message.command) < 2 or not message.command[1].isdigit():
        return await message.reply_text("Use: /delclone BOT_ID")
    bot_id = int(message.command[1])
    doc = await _collection.find_one({"_id": bot_id, "owner_id": message.from_user.id})
    if not doc:
        return await message.reply_text("❌ Ye clone aapke account ka nahi hai ya mil nahi raha.")
    running = _clients.pop(bot_id, None)
    if running:
        try:
            await running["client"].stop()
        except Exception:
            pass
    await _collection.delete_one({"_id": bot_id, "owner_id": message.from_user.id})
    await message.reply_text("✅ Aapka clone delete ho gaya.")


async def restore_clones():
    cipher = _cipher()
    if cipher is None:
        logger.warning("CLONE_SECRET missing/invalid; saved clones were not started.")
        return
    async for doc in _collection.find({}):
        bot_id = doc.get("_id")
        if bot_id in _clients:
            continue
        try:
            token = cipher.decrypt(doc["token"].encode()).decode()
            me = await _start_clone(token, int(doc["owner_id"]), persist=False)
            if me.id != bot_id:
                logger.error("Stored clone identity mismatch; clone was not restored.")
        except (InvalidToken, KeyError, ValueError):
            logger.error("A stored clone could not be decrypted; check CLONE_SECRET.")
        except Exception:
            logger.warning("A saved clone could not be started.")


async def shutdown_clones():
    for item in list(_clients.values()):
        try:
            await item["client"].stop()
        except Exception:
            pass
    _clients.clear()
