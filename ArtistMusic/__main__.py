# ==========================================================
# Copyright (c) 2026 SMART X MUSIC
# All Rights Reserved.
# 
# Project      : SMART X MUSIC Telegram Music Bot
# Maintained By : Artist (@elevenyts)
# Brand         : SMART X MUSIC
# Type         : API Based Telegram Music Bot
#
# Bot          : @ArtistApibot
# Channel      : https://t.me/GIRLS_BOYS_DP_STYLISH
# GitHub        : https://github.com/SmartDeveloper667/Navya-music--fix
#
# Unauthorized copying, modification, or redistribution
# of this source code without permission is prohibited.
# ==========================================================

import asyncio
import hmac
import importlib
import json
import os
import sys
import threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

from pyrogram import idle
from pyrogram.errors import FloodWait
from pyrogram.types import BotCommand

# Raise the file descriptor limit on Linux to avoid "[Errno 24] Too many open files"
# when serving many groups concurrently (each audio stream + ffmpeg probe opens FDs).
if sys.platform != "win32":
    try:
        import resource
        _soft, _hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        _target = min(65536, _hard)
        if _soft < _target:
            resource.setrlimit(resource.RLIMIT_NOFILE, (_target, _hard))
    except Exception:
        pass

from ArtistMusic import (tune, app, config, db,
                   logger, stop, userbot, yt)
from ArtistMusic.plugins import all_modules
from ArtistMusic.Artistbots import all_modules as artistbots_modules


# Bot menu commands (shown in Telegram's command menu)
BOT_COMMANDS = [
    BotCommand("start", "❖ sᴛᴀʀᴛ ʙᴏᴛ • ᴛᴏ sᴛᴀʀᴛ ᴛʜᴇ ʙᴏᴛ"),
    BotCommand("help", "❖ ʜᴇʟᴘ ᴍᴇɴᴜ • ɢᴇᴛ ᴀʟʟ ᴄᴏᴍᴍᴀɴᴅs ᴀɴᴅ ᴍᴀɴᴀɢᴇᴍᴇɴᴛ"),
    BotCommand("clone", "Create your own NAIRA clone"),
    BotCommand("clones", "List your saved clones"),
    BotCommand("unclone", "Remove one of your clones"),
    BotCommand("resetclones", "Restart your saved clones"),
    BotCommand("ping", "❖ ᴘɪɴɢ ʙᴏᴛ • ᴄʜᴇᴄᴋ ᴘɪɴɢ ᴀɴᴅ sʏsᴛᴇᴍ sᴛᴀᴛs"),
    BotCommand("play", "❖ ᴘʟᴀʏ ᴀᴜᴅɪᴏ ᴏɴ ᴠᴄ • ᴛᴏ ᴘʟᴀʏ ᴀɴʏ ᴀᴜᴅɪᴏ ɪɴ ᴠᴏɪᴄᴇ ᴄʜᴀᴛ"),
    BotCommand("vplay", "❖ ᴘʟᴀʏ ᴠɪᴅᴇᴏ ᴏɴ ᴠᴄ • ᴛᴏ sᴛʀᴇᴀᴍ ᴀɴʏ ᴠɪᴅᴇᴏ ɪɴ ᴠᴏɪᴄᴇ ᴄʜᴀᴛ"),
    BotCommand("playforce", "❖ ғᴏʀᴄᴇ ᴘʟᴀʏ ᴀᴜᴅɪᴏ • ғᴏʀᴄᴇ ᴘʟᴀʏ ᴀɴʏ ᴀᴜᴅɪᴏ ᴛʀᴀᴄᴋ"),
    BotCommand("vplayforce", "❖ ғᴏʀᴄᴇ ᴘʟᴀʏ ᴠɪᴅᴇᴏ • ғᴏʀᴄᴇ ᴘʟᴀʏ ᴀɴʏ ᴠɪᴅᴇᴏ ᴛʀᴀᴄᴋ"),
    BotCommand("pause", "❖ ᴘᴀᴜsᴇ sᴛʀᴇᴀᴍ • ᴘᴀᴜsᴇ ᴛʜᴇ ᴄᴜʀʀᴇɴᴛ sᴛʀᴇᴀᴍ"),
    BotCommand("resume", "❖ ʀᴇsᴜᴍᴇ sᴛʀᴇᴀᴍ • ʀᴇsᴜᴍᴇ ᴛʜᴇ ᴘᴀᴜsᴇᴅ sᴛʀᴇᴀᴍ"),
    BotCommand("skip", "❖ sᴋɪᴘ ᴛʀᴀᴄᴋ • sᴋɪᴘ ᴛʜᴇ ᴄᴜʀʀᴇɴᴛ ᴛʀᴀᴄᴋ"),
    BotCommand("end", "❖ ᴇɴᴅ sᴛʀᴇᴀᴍ • sᴛᴏᴘ ᴛʜᴇ ᴏɴɢᴏɪɴɢ sᴛʀᴇᴀᴍ"),
    BotCommand("stop", "❖ sᴛᴏᴘ sᴛʀᴇᴀᴍ • sᴛᴏᴘ ᴛʜᴇ ᴄᴜʀʀᴇɴᴛ sᴛʀᴇᴀᴍ"),
    BotCommand("queue", "❖ sʜᴏᴡ ǫᴜᴇᴜᴇ • ᴅɪsᴘʟᴀʏ ᴛʀᴀᴄᴋ ǫᴜᴇᴜᴇ ʟɪsᴛ"),
    BotCommand("cplay", "❖ ᴄʜᴀɴɴᴇʟ ᴀᴜᴅɪᴏ • ᴘʟᴀʏ ᴀᴜᴅɪᴏ ɪɴ ᴄʜᴀɴɴᴇʟ"),
    BotCommand("cvplay", "❖ ᴄʜᴀɴɴᴇʟ ᴠɪᴅᴇᴏ • ᴘʟᴀʏ ᴠɪᴅᴇᴏ ɪɴ ᴄʜᴀɴɴᴇʟ"),
    BotCommand("cplayforce", "❖ ᴄʜᴀɴɴᴇʟ ғᴏʀᴄᴇ ᴀᴜᴅɪᴏ • ғᴏʀᴄᴇ ᴘʟᴀʏ ɪɴ ᴄʜᴀɴɴᴇʟ"),
    BotCommand("cvplayforce", "❖ ᴄʜᴀɴɴᴇʟ ғᴏʀᴄᴇ ᴠɪᴅᴇᴏ • ғᴏʀᴄᴇ ᴠɪᴅᴇᴏ ɪɴ ᴄʜᴀɴɴᴇʟ"),
    BotCommand("channelplay", "❖ ᴄᴏɴɴᴇᴄᴛ ᴄʜᴀɴɴᴇʟ • ʟɪɴᴋ ɢʀᴏᴜᴘ ᴛᴏ ᴄʜᴀɴɴᴇʟ"),
    BotCommand("loop", "❖ ʟᴏᴏᴘ ᴍᴏᴅᴇ • ᴇɴᴀʙʟᴇ ᴏʀ ᴅɪsᴀʙʟᴇ ʟᴏᴏᴘ"),
    BotCommand("stats", "❖ ʙᴏᴛ sᴛᴀᴛs • sʜᴏᴡ ʙᴏᴛ sᴛᴀᴛɪsᴛɪᴄs"),
    BotCommand("shuffle", "❖ sʜᴜғғʟᴇ ǫᴜᴇᴜᴇ • ʀᴀɴᴅᴏᴍɪᴢᴇ ᴛʀᴀᴄᴋ ᴏʀᴅᴇʀ"),
    BotCommand("seek", "❖ sᴇᴇᴋ ғᴏʀᴡᴀʀᴅ • sᴋɪᴘ ᴛᴏ sᴘᴇᴄɪғɪᴄ ᴛɪᴍᴇ"),
    BotCommand("seekback", "❖ sᴇᴇᴋ ʙᴀᴄᴋᴡᴀʀᴅ • ɢᴏ ʙᴀᴄᴋ ᴛᴏ ᴘʀᴇᴠɪᴏᴜs ᴛɪᴍᴇ"),
    BotCommand("tagall", "❖ ᴛᴀɢ ᴀʟʟ • ᴍᴇɴᴛɪᴏɴ ᴇᴠᴇʀʏᴏɴᴇ ɪɴ ɢʀᴏᴜᴘ"),
    BotCommand("aion", "Enable AI auto replies (owner)"),
    BotCommand("aioff", "Disable AI auto replies (owner)"),
    BotCommand("aiclear", "Clear AI memory in this chat (owner)"),
    BotCommand("aitest", "Test AI provider connection (owner)"),
    BotCommand("secretary_on", "Enable Telegram Business auto replies (owner)"),
    BotCommand("secretary_off", "Pause Telegram Business auto replies (owner)"),
    BotCommand("secretary_status", "Show Telegram Business Secretary status (owner)"),
]


# HTTP Server for Render/Railway health checks and Telegram Business webhooks
_HTTP_LOOP = None


class HealthCheckHandler(BaseHTTPRequestHandler):
    """Simple HTTP handler for Render health checks"""
    
    def do_GET(self):
        """Handle GET requests"""
        self.send_response(200)
        self.send_header('Content-type', 'text/plain')
        self.end_headers()
        self.wfile.write(b'Bot is running')
    
    def do_POST(self):
        """Receive authenticated Telegram Business webhook updates."""
        if self.path.split("?", 1)[0] != "/telegram/business":
            self.send_error(404)
            return

        expected = os.environ.get("TELEGRAM_BUSINESS_WEBHOOK_SECRET", "").strip()
        supplied = self.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not expected or not hmac.compare_digest(supplied, expected):
            self.send_error(403)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 1_048_576:
                self.send_error(413)
                return
            update = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(update, dict):
                self.send_error(400)
                return
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            self.send_error(400)
            return

        loop = _HTTP_LOOP
        if loop is None or not loop.is_running():
            self.send_error(503)
            return

        try:
            from ArtistMusic.plugins.business_secretary import process_business_update
            future = asyncio.run_coroutine_threadsafe(process_business_update(update), loop)
            processed = future.result(timeout=55)
        except Exception:
            logger.exception("Telegram Business webhook processing failed.")
            self.send_error(500)
            return

        self.send_response(200 if processed else 500)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"OK" if processed else b"Retry")

    def log_message(self, format, *args):
        """Suppress health/webhook request logs to keep console clean"""
        pass


def run_http_server():
    """Run a simple HTTP server for Render health checks"""
    port = int(os.environ.get("PORT", 8000))
    server = ThreadingHTTPServer(('0.0.0.0', port), HealthCheckHandler)
    logger.info(f"🌐 HTTP health check server started on port {port}")
    server.serve_forever()


async def main():
    global _HTTP_LOOP
    try:
        # Step 1: Validate required environment variables
        try:
            config.check()
        except SystemExit as e:
            logger.error(str(e))
            return

        # Step 2: Start HTTP server in a separate thread (for Render)
        _HTTP_LOOP = asyncio.get_running_loop()
        http_thread = threading.Thread(target=run_http_server, daemon=True)
        http_thread.start()
        logger.info("🌐 HTTP server thread started for Render health checks")

        # Step 3: Connect to MongoDB database
        await db.connect()
        
        # Step 4: Start the main bot client.
        # Telegram may temporarily rate-limit bot authorization. Respect the
        # server-provided wait instead of crashing/restarting and retrying early.
        while True:
            try:
                await app.boot()
                break
            except FloodWait as e:
                wait_seconds = max(1, int(getattr(e, "value", 1))) + 5
                logger.warning(
                    "Telegram login rate-limited; waiting %s seconds before one retry.",
                    wait_seconds,
                )
                await asyncio.sleep(wait_seconds)
        
        # Step 5: Start assistant/userbot clients (for joining voice chats)
        await userbot.boot()
        
        # Step 6: Initialize voice call handler
        await tune.boot()

        # Step 7: Load all plugin modules (commands like /play, /pause, etc.)
        for module in all_modules:
            try:
                importlib.import_module(f"ArtistMusic.plugins.{module}")
            except Exception as e:
                logger.error(f"Failed to load plugin {module}: {e}", exc_info=True)
        # ArtistBots group-manager modules (ArtistMusic/Artistbots/)
        for module in artistbots_modules:
            try:
                importlib.import_module(f"ArtistMusic.Artistbots.{module}")
            except Exception as e:
                logger.error(f"Failed to load group-manager module {module}: {e}", exc_info=True)
        # Restore saved Bot API clones after their management handlers are registered.
        try:
            from ArtistMusic.plugins.clone_manager import restore_clones
            await restore_clones()
        except Exception as e:
            logger.error("Clone restore failed: %s", e, exc_info=True)

        # Validate the compulsory backup group after all plugins are registered.
        try:
            from ArtistMusic.plugins.backup_membership import validate_backup_group
            await validate_backup_group()
        except Exception as e:
            logger.error("Backup membership gate validation hook failed: %s", e, exc_info=True)

        logger.info(f"🔌 Loaded {len(all_modules) + len(artistbots_modules)} plugin modules.")

        # Register Telegram Business updates only when the Railway webhook variables are configured.
        try:
            from ArtistMusic.plugins.business_secretary import configure_business_webhook
            await configure_business_webhook()
        except Exception as e:
            logger.error("Business Secretary webhook setup failed: %s", e, exc_info=True)

        # Set Telegram command menu
        try:
            await app.set_bot_commands(BOT_COMMANDS)
            logger.info(f"📋 Set {len(BOT_COMMANDS)} bot commands.")
        except Exception as e:
            logger.error(f"Failed to set bot commands: {e}")

        # Step 8: Load sudo users and blacklisted users from database
        sudoers = await db.get_sudoers()
        app.sudoers.update(sudoers)  # Add sudo users to set
        app.sudo_filter.update(sudoers)  # Add sudo users to filter
        app.bl_users.update(await db.get_blacklisted())  # Add blacklisted users to filter
        logger.info(f"👑 Loaded {len(app.sudoers)} sudo users.")
        logger.info("\n🎉 Bot started successfully! Ready to play music! 🎵\n")

        # Step 9: Keep the bot running (press Ctrl+C to stop)
        try:
            await idle()
        except KeyboardInterrupt:
            logger.info("Received stop signal...")
        except Exception as e:
            logger.error(f"Error during idle: {e}", exc_info=True)
        
        # Step 10: Cleanup and shutdown when bot is stopped
        await stop()
    except Exception as e:
        logger.error(f"Critical error in main: {e}", exc_info=True)
        raise


if __name__ == "__main__":
    try:
        loop = asyncio.get_event_loop()
        loop.run_until_complete(main())
    except KeyboardInterrupt:
        logger.info("Bot stopped by user (Ctrl+C)")
    except SystemExit as e:
        logger.error(f"Bot exited with system error: {e}")
        raise
    except Exception as e:
        logger.error(f"Unexpected error caused bot to stop: {e}", exc_info=True)
        # Don't raise - allow clean shutdown
    finally:
        # Ensure cleanup happens
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                loop.stop()
        except:
            pass
