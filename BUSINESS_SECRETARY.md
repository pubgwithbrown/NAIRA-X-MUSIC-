# Naira Telegram Business / Secretary Mode

This feature lets Naira receive Telegram Business messages and reply on behalf of the connected account using the existing SMART-CHAT-API persona.

## One-time BotFather setup

1. Open @BotFather.
2. Select @naira_x_music_bot and enable Business Mode / Secretary Mode for the bot.
3. In Telegram Premium, open Settings → Telegram Business → Chatbots.
4. Connect @naira_x_music_bot, select the chats it may manage, and grant Reply to Messages (can_reply).

The account owner must explicitly choose which chats the bot can access.

## Railway variables

Add these variables to the Naira Railway service:

- TELEGRAM_BUSINESS_WEBHOOK_URL = your Railway public HTTPS domain followed by /telegram/business (example format: https://YOUR-PUBLIC-DOMAIN/telegram/business)
- TELEGRAM_BUSINESS_WEBHOOK_SECRET = a private 32+ character value using only letters, numbers, underscore or hyphen
- BUSINESS_SECRETARY_ENABLED = false (safe default; enable later with /secretary_on)

Keep the webhook secret private. Do not put it in GitHub or send it in chat.

After saving the variables, redeploy/restart the Railway service. The bot registers the webhook automatically at startup.

## Owner commands

- /secretary_status — show mode, webhook settings, and active reply permissions.
- /secretary_on — enable Business auto-replies.
- /secretary_off — pause Business auto-replies.

## Important behavior

- Naira replies only to incoming private-chat text/captions from connected Business chats where Telegram grants can_reply.
- The AI uses the existing Naira persona and SMART-CHAT-API settings.
- Music playback and the existing Pyrogram AI auto-reply handlers are not replaced.
- Telegram does not provide bots with the connected account's online/offline presence. Therefore this implementation replies whenever Secretary Mode is enabled and a permitted Business message arrives; it cannot reliably detect only-when-offline status.
- Telegram Business reply permissions are subject to Telegram's rules and the 24-hour incoming-message window.
