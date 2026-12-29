"""Bot API clone manager. Clone bots reuse the configured NAIRA music assistant."""
import os
import re

from cryptography.fernet import Fernet, InvalidToken
from pyrogram import StopPropagation, Client, filters
from pyrogram.handlers import MessageHandler, CallbackQueryHandler
from pyrogram.types import BotCommand
from functools import wraps

from ArtistMusic.core.clone_context import active_chats_for, clone_context

from ArtistMusic import app, config, db, logger

_clients = {}
_pending = set()
_collection = db.db.clone_bots
MAX_CLONES_PER_USER = 5
_TOKEN_RE = re.compile(r"^\d{5,15}:[A-Za-z0-9_-]{20,}$")


# Only expose music controls on clone bots; clone-management/admin tools
# remain on the primary bot.
_MUSIC_COMMANDS = {
    "play", "playforce", "cplay", "cplayforce",
    "vplay", "vplayforce", "cvplay", "cvplayforce",
    "pause", "cpause", "resume", "cresume",
    "skip", "next", "cskip", "cnext",
    "end", "stop", "cend", "cstop",
    "queue", "playing", "cqueue", "cplaying",
    "loop", "cloop", "autoplay", "cautoplay",
    "seek", "seekback", "cseek", "cseekback",
    "shuffle", "cshuffle", "channelplay",
    "settings", "playmode", "ping", "id", "userid",
    "info", "userinfo", "whois", "welcome", "admins",
    "mute", "unmute", "volume", "vol", "reload",
    "auth", "unauth", "authlist", "clear", "clearqueue",
}

_MUSIC_BOT_COMMANDS = [
    BotCommand("start", "Open the NAIRA welcome menu"),
    BotCommand("play", "Play a song in voice chat"),
    BotCommand("playforce", "Force play a song"),
    BotCommand("cplay", "Play from a linked channel"),
    BotCommand("vplay", "Play a video in voice chat"),
    BotCommand("vplayforce", "Force play a video"),
    BotCommand("cvplay", "Play a channel video"),
    BotCommand("pause", "Pause playback"),
    BotCommand("resume", "Resume playback"),
    BotCommand("skip", "Skip current song"),
    BotCommand("end", "End playback"),
    BotCommand("stop", "Stop playback"),
    BotCommand("queue", "Show song queue"),
    BotCommand("loop", "Set loop mode"),
    BotCommand("autoplay", "Toggle autoplay"),
    BotCommand("shuffle", "Shuffle the queue"),
    BotCommand("seek", "Seek forward"),
    BotCommand("seekback", "Seek backward"),
    BotCommand("mute", "Mute assistant audio"),
    BotCommand("unmute", "Unmute assistant audio"),
    BotCommand("volume", "Set playback volume"),
    BotCommand("auth", "Authorize a user"),
    BotCommand("unauth", "Remove an authorized user"),
    BotCommand("authlist", "List authorized users"),
    BotCommand("channelplay", "Configure channel playback"),
    BotCommand("settings", "Open group music settings"),
    BotCommand("playmode", "Toggle admin-only play mode"),
    BotCommand("ping", "Check bot response time"),
    BotCommand("id", "Show Telegram IDs"),
    BotCommand("info", "Show user information"),
    BotCommand("help", "Open the NAIRA help menu"),
    BotCommand("ban", "Ban a group member"),
    BotCommand("unban", "Unban a group member"),
    BotCommand("mute", "Mute a group member"),
    BotCommand("unmute", "Unmute a group member"),
    BotCommand("kick", "Remove a group member"),
    BotCommand("promote", "Promote a group member"),
    BotCommand("demote", "Demote a group member"),
    BotCommand("pin", "Pin a group message"),
    BotCommand("unpin", "Unpin a group message"),
    BotCommand("purge", "Delete a range of messages"),
    BotCommand("admins", "Show group admins"),
    BotCommand("info", "Show user information"),
    BotCommand("welcome", "Configure group welcome"),
    BotCommand("tagall", "Mention group members"),

]


def _command_names(filter_obj, seen=None):
    """Read command names from Pyrogram's nested filter expression."""
    if filter_obj is None:
        return set()
    if seen is None:
        seen = set()
    marker = id(filter_obj)
    if marker in seen:
        return set()
    seen.add(marker)

    commands = getattr(filter_obj, "commands", None)
    if commands:
        return {str(command).lower().lstrip("/") for command in commands}

    found = set()
    for attribute in ("left", "right", "base"):
        child = getattr(filter_obj, attribute, None)
        if child is not None:
            found.update(_command_names(child, seen))
    return found


def _clone_callback(callback, clone, owner_id):
    """Run an existing NAIRA handler with all legacy global-app calls clone-local."""
    @wraps(callback)
    async def wrapped(_client, update, *args, **kwargs):
        with clone_context(clone, owner_id):
            return await callback(clone, update, *args, **kwargs)
    return wrapped


def _register_music_handlers(clone, owner_id):
    """Attach NAIRA music, player callbacks, and AI chat handlers to this clone."""
    copied = 0
    for group_id, handlers in app.dispatcher.groups.items():
        for handler in handlers:
            module_name = getattr(handler.callback, "__module__", "")
            is_group_plugin = ".Artistbots." in module_name
            if isinstance(handler, MessageHandler):
                commands = _command_names(handler.filters)
                if commands.intersection(_MUSIC_COMMANDS):
                    clone.add_handler(
                        MessageHandler(_clone_callback(handler.callback, clone, owner_id), handler.filters),
                        group=group_id,
                    )
                    copied += 1
                # AI chat, sticker replies, and NAIRA group-management plugins.
                elif group_id in (89, 90) or is_group_plugin:
                    clone.add_handler(
                        MessageHandler(_clone_callback(handler.callback, clone, owner_id), handler.filters),
                        group=group_id,
                    )
            elif isinstance(handler, CallbackQueryHandler):
                # Copy every callback handler so player, settings, and admin buttons work
                # on the clone; the wrapper routes all legacy app calls to this clone.
                clone.add_handler(
                    CallbackQueryHandler(
                        _clone_callback(handler.callback, clone, owner_id),
                        handler.filters,
                    ),
                    group=group_id,
                )
    logger.info("Registered %s music command handlers on clone bot.", copied)


def _cipher():
    key = os.getenv("CLONE_SECRET", "").strip()
    if not key:
        return None
    try:
        return Fernet(key.encode())
    except Exception:
        logger.error("CLONE_SECRET is invalid; clone feature is disabled.")
        return None


def _register_welcome_handlers(clone, owner_id):
    """Register clone-aware NAIRA welcome handlers for every new/restored clone."""
    from os import getenv
    from pyrogram import enums, errors
    from ArtistMusic import lang
    from ArtistMusic.helpers import buttons, utils

    async def clone_help(_, message):
        try:
            await message.delete()
        except Exception:
            pass
        try:
            await utils.reply(
                message,
                photo=config.START_IMG,
                caption=message.lang["help_menu"],
                reply_markup=buttons.help_markup(message.lang),
                quote=True,
            )
        except Exception:
            try:
                await utils.reply(
                    message,
                    text=message.lang["help_menu"],
                    reply_markup=buttons.help_markup(message.lang),
                    quote=True,
                )
            except Exception:
                logger.exception("Clone help could not be sent.")
        # Prevent the primary bot's /help handler from answering this clone update.
        raise StopPropagation

    async def clone_start(_, message):
        if not message.from_user:
            return
        if message.chat.type != enums.ChatType.PRIVATE:
            try:
                await message.delete()
            except Exception:
                pass
        if len(message.command) > 1 and message.command[1] == "help":
            return await clone_help(_, message)

        me = await clone.get_me()
        private = message.chat.type == enums.ChatType.PRIVATE
        bot_name = me.first_name or me.username or "NAIRA"
        text = (
            message.lang["start_pm"].format(message.from_user.first_name, bot_name)
            if private
            else message.lang["start_gp"].format(bot_name)
        )
        markup = buttons.start_key(message.lang, private)
        start_image = getenv(
            "START_IMAGE", "https://PurviBox.vercel.app/1797239784988.jpg"
        ).strip()
        try:
            await utils.reply(
                message,
                photo=start_image,
                caption=text,
                reply_markup=markup,
                quote=not private,
            )
        except errors.ChatSendPhotosForbidden:
            await utils.reply(
                message,
                text=text,
                reply_markup=markup,
                quote=not private,
            )
        except Exception:
            try:
                await utils.reply(
                    message,
                    text=text,
                    reply_markup=markup,
                    quote=not private,
                )
            except Exception:
                logger.exception("Clone welcome could not be sent.")
        # Stop dispatch so the primary NAIRA /start handler cannot answer here.
        raise StopPropagation

    clone.add_handler(
        MessageHandler(
            _clone_callback(lang.language()(clone_start), clone, owner_id),
            filters.command(["start"]),
        ),
        group=-10,
    )
    clone.add_handler(
        MessageHandler(
            _clone_callback(lang.language()(clone_help), clone, owner_id),
            filters.command(["help"]) & filters.private,
        ),
        group=-10,
    )


async def _start_clone(token, owner_id, persist=True):
    """Start one isolated Bot API client and persist it only after setup succeeds."""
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
    try:
        await probe.start()
        me = await probe.get_me()
        if me.id in _clients:
            raise RuntimeError("This clone bot is already running.")

        # Give the clone its own identity and owner permission context.
        from ArtistMusic.core.bot import MutableUserFilter
        probe.owner = int(owner_id)
        probe.logger = config.LOGGER_ID
        probe.sudoers = {int(owner_id)}
        probe.sudo_filter = MutableUserFilter({int(owner_id)})
        probe.bl_users = MutableUserFilter()
        probe.id = me.id
        probe.name = me.first_name
        probe.username = me.username
        probe.mention = me.mention

        _register_welcome_handlers(probe, owner_id)
        _register_music_handlers(probe, owner_id)
        try:
            await probe.set_bot_commands(_MUSIC_BOT_COMMANDS)
        except Exception as exc:
            logger.warning("Could not set clone command menu: %s", exc)

        if persist:
            encrypted = cipher.encrypt(token.encode()).decode()
            await _collection.update_one(
                {"_id": me.id},
                {
                    "$set": {
                        "owner_id": owner_id,
                        "token": encrypted,
                        "username": me.username or "",
                    }
                },
                upsert=True,
            )

        _clients[me.id] = {"client": probe, "owner_id": owner_id}
        return me
    except Exception:
        # Never leave an untracked bot session running after partial startup.
        try:
            await probe.stop()
        except Exception:
            pass
        raise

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
            "Music commands enabled. Group mein clone aur main NAIRA bot dono ko admin rakhein; configured NAIRA assistant voice chat join karega."
        )
    except Exception:
        logger.warning("A clone token was rejected or clone startup failed.")
        _pending.add(user.id)
        await message.reply_text(
            "❌ Token invalid hai ya bot start nahi ho saka.\n"
            "Sahi BotFather token dobara bhejein ya /cancel karein."
        )


@app.on_message(filters.command(["clones", "clonelist"]) & filters.private)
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


@app.on_message(filters.command(["unclone", "delclone"]) & filters.private)
async def clone_delete(_, message):
    if not message.from_user:
        return
    if len(message.command) < 2 or not message.command[1].isdigit():
        return await message.reply_text("Use: /unclone BOT_ID")
    bot_id = int(message.command[1])
    doc = await _collection.find_one({"_id": bot_id, "owner_id": message.from_user.id})
    if not doc:
        return await message.reply_text("❌ Ye clone aapke account ka nahi hai ya mil nahi raha.")
    running = _clients.pop(bot_id, None)
    if running:
        clone = running["client"]
        # Stop any voice chats owned by this clone before discarding its context.
        from ArtistMusic import tune
        for chat_id in active_chats_for(clone):
            try:
                with clone_context(clone, running["owner_id"]):
                    await tune.stop(chat_id)
            except Exception:
                logger.exception("Could not stop clone playback for chat %s", chat_id)
        try:
            await clone.stop()
        except Exception:
            pass
    await _collection.delete_one({"_id": bot_id, "owner_id": message.from_user.id})
    await message.reply_text("✅ Aapka clone delete ho gaya.")


@app.on_message(filters.command(["resetclones"]) & filters.private)
async def clone_reset(_, message):
    if not message.from_user:
        return
    owner_id = message.from_user.id
    docs = [doc async for doc in _collection.find({"owner_id": owner_id})]
    if not docs:
        return await message.reply_text("Aapke koi saved clones nahi hain. /clone se banayein.")
    cipher = _cipher()
    if cipher is None:
        return await message.reply_text("Clone storage configured nahi hai; owner CLONE_SECRET check kare.")
    restarted = failed = 0
    for doc in docs:
        bot_id = doc.get("_id")
        running = _clients.pop(bot_id, None)
        if running:
            clone = running["client"]
            try:
                from ArtistMusic import tune
                for chat_id in active_chats_for(clone):
                    try:
                        with clone_context(clone, owner_id):
                            await tune.stop(chat_id)
                    except Exception:
                        logger.exception("Could not stop clone playback during reset.")
                await clone.stop()
            except Exception:
                logger.exception("Could not stop clone client during reset.")
        try:
            token = cipher.decrypt(doc["token"].encode()).decode()
            me = await _start_clone(token, owner_id, persist=False)
            if me.id != bot_id:
                raise RuntimeError("Stored clone identity mismatch.")
            restarted += 1
        except Exception:
            failed += 1
            logger.warning("A clone could not be reset for owner %s.", owner_id)
    await message.reply_text(f"Clone reset complete. Restarted: {restarted}; Failed: {failed}")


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
