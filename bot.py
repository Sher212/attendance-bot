"""
Telegram Attendance Tracking Bot
Tracks individual student attendance with predictive analytics.
"""

import logging
import math
import os
from dotenv import load_dotenv
load_dotenv()
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ConversationHandler,
    filters,
    ContextTypes,
)
from database import Database

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

db = Database()

# Conversation states
SUBJECT_NAME, SUBJECT_MIN_PERCENT = range(2)
EDIT_SELECT_SUBJECT, EDIT_SELECT_FIELD, EDIT_VALUE = range(3)
DELETE_CONFIRM = range(1)

# ─────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────

def get_subject_keyboard(subjects: list, action: str) -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(s["subject_name"], callback_data=f"{action}:{s['id']}")]
        for s in subjects
    ]
    buttons.append([InlineKeyboardButton("❌ Cancel", callback_data="cancel")])
    return InlineKeyboardMarkup(buttons)


def compute_stats(total: int, attended: int, required: float) -> dict:
    pct = (attended / total * 100) if total > 0 else 0.0
    return {"total": total, "attended": attended, "pct": pct, "required": required}


def can_miss(attended: int, total: int, required: float) -> int:
    """X ≤ (A - R*T) / R  →  floor"""
    return math.floor((attended - required * total) / required)


def must_attend(attended: int, total: int, required: float) -> int:
    """X ≥ (R*T - A) / (1 - R)  →  ceil"""
    if required >= 1:
        return 0
    return math.ceil((required * total - attended) / (1 - required))


# ─────────────────────────────────────────────
# /start
# ─────────────────────────────────────────────

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db.get_or_create_user(user.id, user.full_name)
    await update.message.reply_text(
        f"👋 Hello, *{user.first_name}*! I'm your personal Attendance Tracker.\n\n"
        "Created by 24cse1046,24cse1053"
        "📚 *Commands:*\n"
        "/addsubject — Add a new subject\n"
    
        "/absent — Mark yourself absent\n"
        "/present — Record a class (present)\n"
        "/stats — View attendance statistics\n"
        "/canmiss — How many classes can I miss?\n"
        "/alert — Subjects needing attention\n"
        "/edit — Manually correct totals\n"
        "/delete\\_subject — Remove a subject\n"
        "/reset — Reset all your data\n",
        parse_mode="Markdown"
    )


# ─────────────────────────────────────────────
# /addsubject conversation
# ─────────────────────────────────────────────

async def addsubject_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("📖 What is the *subject name*?", parse_mode="Markdown")
    return SUBJECT_NAME


async def addsubject_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["new_subject_name"] = update.message.text.strip()
    await update.message.reply_text(
        "📊 What is the *minimum required attendance %*?\n"
        "_(Send a number, e.g. 75, or type `skip` for default 75%)_",
        parse_mode="Markdown"
    )
    return SUBJECT_MIN_PERCENT


async def addsubject_percent(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip().lower()
    if text == "skip":
        min_pct = 75.0
    else:
        try:
            min_pct = float(text)
            if not (0 < min_pct <= 100):
                raise ValueError
        except ValueError:
            await update.message.reply_text("⚠️ Please enter a valid number between 1 and 100, or `skip`.")
            return SUBJECT_MIN_PERCENT

    user = update.effective_user
    uid = db.get_or_create_user(user.id, user.full_name)
    name = context.user_data["new_subject_name"]
    db.add_subject(uid, name, min_pct)
    await update.message.reply_text(
        f"✅ Subject *{name}* added with {min_pct}% minimum requirement.",
        parse_mode="Markdown"
    )
    return ConversationHandler.END


async def conv_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("❌ Cancelled.")
    return ConversationHandler.END


# ─────────────────────────────────────────────
# /addclass — add a class (absent)
# ─────────────────────────────────────────────

async def addclass(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    uid = db.get_or_create_user(user.id, user.full_name)
    subjects = db.get_subjects(uid)
    if not subjects:
        await update.message.reply_text("You have no subjects. Use /addsubject first.")
        return
    await update.message.reply_text(
        "📅 Select subject to add a class (you were *absent*):",
        reply_markup=get_subject_keyboard(subjects, "addclass"),
        parse_mode="Markdown"
    )


async def addclass_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "cancel":
        await query.edit_message_text("❌ Cancelled.")
        return
    subject_id = int(query.data.split(":")[1])
    db.increment_total(subject_id)
    subject = db.get_subject_by_id(subject_id)
    stats = compute_stats(subject["total_classes"], subject["attended_classes"], subject["min_required_percentage"] / 100)
    await query.edit_message_text(
        f"📅 Class added for *{subject['subject_name']}*.\n"
        f"Total: {stats['total']} | Attended: {stats['attended']} | {stats['pct']:.1f}%",
        parse_mode="Markdown"
    )




# ─────────────────────────────────────────────
# /absent — mark absent (same as addclass)
# ─────────────────────────────────────────────

async def absent(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    uid = db.get_or_create_user(user.id, user.full_name)
    subjects = db.get_subjects(uid)
    if not subjects:
        await update.message.reply_text("You have no subjects. Use /addsubject first.")
        return
    await update.message.reply_text(
        "❌ Select subject you were *absent* from:",
        reply_markup=get_subject_keyboard(subjects, "absent"),
        parse_mode="Markdown"
    )


async def absent_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "cancel":
        await query.edit_message_text("❌ Cancelled.")
        return
    subject_id = int(query.data.split(":")[1])
    db.increment_total(subject_id)
    subject = db.get_subject_by_id(subject_id)
    stats = compute_stats(subject["total_classes"], subject["attended_classes"], subject["min_required_percentage"] / 100)
    req = subject["min_required_percentage"]
    emoji = "✅" if stats["pct"] >= req else "⚠️"
    await query.edit_message_text(
        f"❌ Marked absent for *{subject['subject_name']}*.\n"
        f"Total: {stats['total']} | Attended: {stats['attended']} | {emoji} {stats['pct']:.1f}%",
        parse_mode="Markdown"
    )

# ─────────────────────────────────────────────
# /present — mark present
# ─────────────────────────────────────────────

async def present(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    uid = db.get_or_create_user(user.id, user.full_name)
    subjects = db.get_subjects(uid)
    if not subjects:
        await update.message.reply_text("You have no subjects. Use /addsubject first.")
        return
    await update.message.reply_text(
        "✅ Select subject to mark *present*:",
        reply_markup=get_subject_keyboard(subjects, "present"),
        parse_mode="Markdown"
    )


async def present_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "cancel":
        await query.edit_message_text("❌ Cancelled.")
        return
    subject_id = int(query.data.split(":")[1])
    db.increment_both(subject_id)
    subject = db.get_subject_by_id(subject_id)
    stats = compute_stats(subject["total_classes"], subject["attended_classes"], subject["min_required_percentage"] / 100)
    await query.edit_message_text(
        f"✅ Marked present for *{subject['subject_name']}*.\n"
        f"Total: {stats['total']} | Attended: {stats['attended']} | {stats['pct']:.1f}%",
        parse_mode="Markdown"
    )


# ─────────────────────────────────────────────
# /stats
# ─────────────────────────────────────────────

async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    uid = db.get_or_create_user(user.id, user.full_name)
    subjects = db.get_subjects(uid)
    if not subjects:
        await update.message.reply_text("No subjects found. Use /addsubject.")
        return

    lines = ["📊 *Attendance Statistics*\n"]
    for s in subjects:
        pct = (s["attended_classes"] / s["total_classes"] * 100) if s["total_classes"] > 0 else 0
        req = s["min_required_percentage"]
        emoji = "✅" if pct >= req else "⚠️"
        lines.append(
            f"{emoji} *{s['subject_name']}*\n"
            f"  Total: {s['total_classes']} | Attended: {s['attended_classes']}\n"
            f"  Current: {pct:.1f}% (Required: {req}%)\n"
        )
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


# ─────────────────────────────────────────────
# /canmiss
# ─────────────────────────────────────────────

async def canmiss(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    uid = db.get_or_create_user(user.id, user.full_name)
    subjects = db.get_subjects(uid)
    if not subjects:
        await update.message.reply_text("No subjects found. Use /addsubject.")
        return

    lines = ["😌 *Classes You Can Miss*\n"]
    for s in subjects:
        A = s["attended_classes"]
        T = s["total_classes"]
        R = s["min_required_percentage"] / 100
        if T == 0:
            lines.append(f"*{s['subject_name']}*: No classes yet.\n")
            continue
        x = can_miss(A, T, R)
        pct = A / T * 100
        if x < 0:
            lines.append(
                f"❌ *{s['subject_name']}*\n"
                f"  Current: {pct:.1f}% — Already below {s['min_required_percentage']}%\n"
            )
        else:
            lines.append(
                f"✅ *{s['subject_name']}*\n"
                f"  You can miss *{x}* more class(es) and stay above {s['min_required_percentage']}%\n"
            )
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


# ─────────────────────────────────────────────
# /alert
# ─────────────────────────────────────────────

async def alert(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    uid = db.get_or_create_user(user.id, user.full_name)
    subjects = db.get_subjects(uid)
    if not subjects:
        await update.message.reply_text("No subjects found. Use /addsubject.")
        return

    alerts = []
    for s in subjects:
        A = s["attended_classes"]
        T = s["total_classes"]
        R = s["min_required_percentage"] / 100
        req = s["min_required_percentage"]
        if T == 0:
            continue
        pct = A / T * 100
        if pct < req:
            x = must_attend(A, T, R)
            alerts.append(
                f"*{s['subject_name']}*\n"
                f"  Current: {pct:.1f}%\n"
                f"  Attend *{x}* consecutive classes to reach {req}%\n"
            )

    if not alerts:
        await update.message.reply_text("✅ All subjects are above the required percentage!")
    else:
        msg = "⚠️ *Attendance Alert*\n\n" + "\n".join(alerts)
        await update.message.reply_text(msg, parse_mode="Markdown")


# ─────────────────────────────────────────────
# /edit conversation
# ─────────────────────────────────────────────

async def edit_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    uid = db.get_or_create_user(user.id, user.full_name)
    subjects = db.get_subjects(uid)
    if not subjects:
        await update.message.reply_text("No subjects found.")
        return ConversationHandler.END
    await update.message.reply_text(
        "✏️ Select subject to edit:",
        reply_markup=get_subject_keyboard(subjects, "edit_subj")
    )
    return EDIT_SELECT_SUBJECT


async def edit_subject_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "cancel":
        await query.edit_message_text("❌ Cancelled.")
        return ConversationHandler.END
    subject_id = int(query.data.split(":")[1])
    context.user_data["edit_subject_id"] = subject_id
    subject = db.get_subject_by_id(subject_id)
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("Total Classes", callback_data="edit_field:total")],
        [InlineKeyboardButton("Attended Classes", callback_data="edit_field:attended")],
        [InlineKeyboardButton("Min Required %", callback_data="edit_field:min_pct")],
        [InlineKeyboardButton("❌ Cancel", callback_data="cancel")],
    ])
    await query.edit_message_text(
        f"✏️ Editing *{subject['subject_name']}*\n"
        f"Total: {subject['total_classes']} | Attended: {subject['attended_classes']} | Min: {subject['min_required_percentage']}%\n\n"
        "What do you want to edit?",
        reply_markup=keyboard,
        parse_mode="Markdown"
    )
    return EDIT_SELECT_FIELD


async def edit_field_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "cancel":
        await query.edit_message_text("❌ Cancelled.")
        return ConversationHandler.END
    field = query.data.split(":")[1]
    context.user_data["edit_field"] = field
    field_names = {"total": "total classes", "attended": "attended classes", "min_pct": "minimum required %"}
    await query.edit_message_text(f"✏️ Enter new value for *{field_names[field]}*:", parse_mode="Markdown")
    return EDIT_VALUE


async def edit_value(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        value = float(update.message.text.strip())
        if value < 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("⚠️ Please enter a valid non-negative number.")
        return EDIT_VALUE

    subject_id = context.user_data["edit_subject_id"]
    field = context.user_data["edit_field"]

    if field == "total":
        db.update_total(subject_id, int(value))
    elif field == "attended":
        db.update_attended(subject_id, int(value))
    elif field == "min_pct":
        db.update_min_pct(subject_id, value)

    subject = db.get_subject_by_id(subject_id)
    await update.message.reply_text(
        f"✅ Updated *{subject['subject_name']}*:\n"
        f"Total: {subject['total_classes']} | Attended: {subject['attended_classes']} | Min: {subject['min_required_percentage']}%",
        parse_mode="Markdown"
    )
    return ConversationHandler.END


# ─────────────────────────────────────────────
# /delete_subject
# ─────────────────────────────────────────────

async def delete_subject(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    uid = db.get_or_create_user(user.id, user.full_name)
    subjects = db.get_subjects(uid)
    if not subjects:
        await update.message.reply_text("No subjects to delete.")
        return
    await update.message.reply_text(
        "🗑️ Select subject to *delete*:",
        reply_markup=get_subject_keyboard(subjects, "delete_subj"),
        parse_mode="Markdown"
    )


async def delete_subject_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "cancel":
        await query.edit_message_text("❌ Cancelled.")
        return
    subject_id = int(query.data.split(":")[1])
    subject = db.get_subject_by_id(subject_id)
    name = subject["subject_name"]
    db.delete_subject(subject_id)
    await query.edit_message_text(f"🗑️ Subject *{name}* deleted.", parse_mode="Markdown")


# ─────────────────────────────────────────────
# /reset
# ─────────────────────────────────────────────

async def reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("Yes, reset everything", callback_data="reset:confirm"),
            InlineKeyboardButton("No, cancel", callback_data="cancel"),
        ]
    ])
    await update.message.reply_text(
        "⚠️ *Are you sure?* This will delete ALL your subjects and attendance data.",
        reply_markup=keyboard,
        parse_mode="Markdown"
    )


async def reset_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "cancel":
        await query.edit_message_text("❌ Cancelled.")
        return
    user = update.effective_user
    uid = db.get_or_create_user(user.id, user.full_name)
    db.reset_user(uid)
    await query.edit_message_text("✅ All your data has been reset.")


# ─────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────

def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("Set TELEGRAM_BOT_TOKEN environment variable.")

    db.init_db()

    app = Application.builder().token(token).build()

    # /addsubject conversation
    app.add_handler(ConversationHandler(
        entry_points=[CommandHandler("addsubject", addsubject_start)],
        states={
            SUBJECT_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, addsubject_name)],
            SUBJECT_MIN_PERCENT: [MessageHandler(filters.TEXT & ~filters.COMMAND, addsubject_percent)],
        },
        fallbacks=[CommandHandler("cancel", conv_cancel)],
    ))

    # /edit conversation
    app.add_handler(ConversationHandler(
        entry_points=[CommandHandler("edit", edit_start)],
        states={
            EDIT_SELECT_SUBJECT: [CallbackQueryHandler(edit_subject_callback, pattern=r"^edit_subj:|^cancel$")],
            EDIT_SELECT_FIELD: [CallbackQueryHandler(edit_field_callback, pattern=r"^edit_field:|^cancel$")],
            EDIT_VALUE: [MessageHandler(filters.TEXT & ~filters.COMMAND, edit_value)],
        },
        fallbacks=[CommandHandler("cancel", conv_cancel)],
    ))

    # Simple commands
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("canmiss", canmiss))
    app.add_handler(CommandHandler("alert", alert))
    app.add_handler(CommandHandler("addclass", addclass))
    app.add_handler(CommandHandler("absent", absent))
    app.add_handler(CommandHandler("present", present))
    app.add_handler(CommandHandler("delete_subject", delete_subject))
    app.add_handler(CommandHandler("reset", reset))

    # Callbacks
    app.add_handler(CallbackQueryHandler(addclass_callback, pattern=r"^addclass:"))
    app.add_handler(CallbackQueryHandler(absent_callback, pattern=r"^absent:"))
    app.add_handler(CallbackQueryHandler(present_callback, pattern=r"^present:"))
    app.add_handler(CallbackQueryHandler(delete_subject_callback, pattern=r"^delete_subj:"))
    app.add_handler(CallbackQueryHandler(reset_callback, pattern=r"^reset:"))

    logger.info("Bot is running...")
    app.run_polling()


if __name__ == "__main__":
    main()
