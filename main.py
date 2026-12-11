import os
import uuid
import asyncio
import threading
from datetime import datetime
from flask import Flask, request, jsonify, render_template_string
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

# ===== কনফিগারেশন =====
BOT_TOKEN = os.getenv("BOT_TOKEN", "9223141910:AAGYmpJAqxPrhG1ecx73WVfLb8yLVoSPKAA")
BKASH_NUMBER = os.getenv("BKASH_NUMBER", "01613942402")
OWNER_PHONE = os.getenv("OWNER_PHONE", "03048619226")
OWNER_USERNAME = os.getenv("OWNER_USERNAME", "").strip().lstrip("@")
ADMIN_PASS = os.getenv("ADMIN_PASS", "admin123")
PORT = int(os.getenv("PORT", "10000"))

try:
    OWNER_CHAT_ID = int(os.getenv("OWNER_CHAT_ID", "0"))
except ValueError:
    OWNER_CHAT_ID = 0

PACKAGES = {
    "1d": {"name": "1 Day", "price": 200, "days": 1},
    "7d": {"name": "7 Days", "price": 1000, "days": 7},
    "30d": {"name": "30 Days", "price": 1500, "days": 30},
    "1200d": {"name": "1200 Days", "price": 2000, "days": 1200},
    "lifetime": {"name": "Lifetime", "price": 2500, "days": 36500},
}

users_db = {}   # user_id -> dict
keys_db = []    # list of dict

bot_app: Application | None = None
bot_loop: asyncio.AbstractEventLoop | None = None


def is_owner(user_id: int) -> bool:
    return OWNER_CHAT_ID > 0 and int(user_id) == OWNER_CHAT_ID


def get_or_create_user(tg_user) -> dict:
    uid = int(tg_user.id)
    full_name = " ".join(filter(None, [tg_user.first_name, tg_user.last_name])) or "User"
    if uid not in users_db:
        users_db[uid] = {
            "id": uid,
            "name": full_name,
            "username": tg_user.username or "",
            "balance": "Infinity" if is_owner(uid) else 0,
        }
    else:
        users_db[uid]["name"] = full_name
        users_db[uid]["username"] = tg_user.username or ""
        if is_owner(uid):
            users_db[uid]["balance"] = "Infinity"
    return users_db[uid]


def format_balance(user: dict) -> str:
    if is_owner(user["id"]) or user.get("balance") == "Infinity":
        return "♾️ Infinite"
    return f"{user.get('balance', 0)} ৳"


def send_async_coro(coro):
    if bot_loop and bot_loop.is_running():
        fut = asyncio.run_coroutine_threadsafe(coro, bot_loop)
        return fut.result(timeout=15)
    raise RuntimeError("Bot event loop is not running yet.")


async def notify_owner_async(text: str):
    if OWNER_CHAT_ID > 0 and bot_app:
        try:
            await bot_app.bot.send_message(chat_id=OWNER_CHAT_ID, text=text, parse_mode="Markdown")
        except Exception as e:
            print("Failed to notify owner:", e)


# ===== টেলিগ্রাম বট হ্যান্ডলার =====
async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = get_or_create_user(update.effective_user)

    await notify_owner_async(
        f"🔔 *নতুন ইউজার /start করেছে!*\n"
        f"👤 *Name:* {user['name']}\n"
        f"🆔 *Telegram ID:* `{user['id']}`\n"
        f"🔗 *Username:* {'@' + user['username'] if user['username'] else 'N/A'}"
    )

    keyboard = [
        [
            InlineKeyboardButton("1 Day - 200৳", callback_data="pkg_1d"),
            InlineKeyboardButton("7 Days - 1000৳", callback_data="pkg_7d"),
        ],
        [
            InlineKeyboardButton("30 Days - 1500৳", callback_data="pkg_30d"),
            InlineKeyboardButton("1200 Days - 2000৳", callback_data="pkg_1200d"),
        ],
        [InlineKeyboardButton("Lifetime - 2500৳", callback_data="pkg_lifetime")],
        [InlineKeyboardButton("💳 My Balance", callback_data="my_balance")],
    ]

    msg = (
        f"💰 *Balance:* `{format_balance(user)}`\n"
        f"👤 *User:* {user['name']} (`{user['id']}`)\n\n"
        f"প্যাকেজ কিনতে নিচের যেকোনো একটি বাটন সিলেক্ট করুন:"
    )
    await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(keyboard))


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = get_or_create_user(query.from_user)
    await query.answer()

    data = query.data
    if data == "my_balance":
        await query.message.reply_text(
            f"💰 *আপনার বর্তমান ব্যালেন্স:* `{format_balance(user)}`",
            parse_mode="Markdown",
        )
        return

    if data.startswith("pkg_"):
        pkg_key = data.replace("pkg_", "", 1)
        pkg = PACKAGES.get(pkg_key)
        if not pkg:
            return

        await notify_owner_async(
            f"🛒 *নতুন প্যাকেজ সিলেক্ট করা হয়েছে!*\n"
            f"👤 *Client Name:* {user['name']}\n"
            f"🆔 *Client Telegram ID:* `{user['id']}`\n"
            f"🔗 *Username:* {'@' + user['username'] if user['username'] else 'N/A'}\n"
            f"📦 *Package:* {pkg['name']}\n"
            f"💵 *Amount:* {pkg['price']} Taka\n"
            f"📱 *bKash:* `{BKASH_NUMBER}`\n"
            f"📞 *Owner Phone:* `{OWNER_PHONE}`"
        )

        dm_text = (
            f"@{OWNER_USERNAME} (Phone: `{OWNER_PHONE}`)"
            if OWNER_USERNAME
            else f"Phone/Telegram: `{OWNER_PHONE}`"
        )

        text = (
            f"💰 *Balance:* `{format_balance(user)}`\n\n"
            f"📦 *Selected Package:* {pkg['name']}\n"
            f"💵 *Amount:* {pkg['price']} Taka\n"
            f"📱 *bKash Number:* `{BKASH_NUMBER}` *(Send Money)*\n\n"
            f"পেমেন্ট করার পর *Screenshot* অথবা *Transaction Code* সরাসরি আমার পার্সোনাল DM-এ পাঠান:\n"
            f"👉 {dm_text}\n\n"
            f"আপনার Telegram ID: `{user['id']}`"
        )
        await query.message.reply_text(text, parse_mode="Markdown")


async def forward_user_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message:
        return
    user = get_or_create_user(update.effective_user)

    if OWNER_CHAT_ID > 0 and int(update.effective_user.id) != OWNER_CHAT_ID:
        try:
            await context.bot.send_message(
                chat_id=OWNER_CHAT_ID,
                text=(
                    f"📩 *ইউজার থেকে মেসেজ/ফাইল এসেছে:*\n"
                    f"👤 *Name:* {user['name']}\n"
                    f"🆔 *Telegram ID:* `{user['id']}`"
                ),
                parse_mode="Markdown",
            )
            await context.bot.forward_message(
                chat_id=OWNER_CHAT_ID,
                from_chat_id=update.effective_chat.id,
                message_id=update.message.message_id,
            )
        except Exception as e:
            print("Forward error:", e)


def run_bot_thread():
    global bot_app, bot_loop
    loop = asyncio.new_event_loop()
    bot_loop = loop
    asyncio.set_event_loop(loop)

    app_tg = Application.builder().token(BOT_TOKEN).build()
    bot_app = app_tg

    app_tg.add_handler(CommandHandler("start", start_cmd))
    app_tg.add_handler(CallbackQueryHandler(button_handler))
    app_tg.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, forward_user_message))

    loop.run_until_complete(app_tg.initialize())
    loop.run_until_complete(app_tg.start())
    loop.run_until_complete(app_tg.updater.start_polling(drop_pending_updates=True))
    loop.run_forever()


# ===== Flask Admin Panel =====
flask_app = Flask(__name__)

ADMIN_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Admin Panel
