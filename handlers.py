import random
import json
import re
import uuid
import html
from aiogram import Bot, Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder

import config
import database
import ai_logic
from config import SettingsStates

router = Router()

router.message.filter(F.from_user.id == config.ADMIN_ID)
router.callback_query.filter(F.from_user.id == config.ADMIN_ID)

active_quizzes: dict[str, dict] = {}


def _clean_button_text(text: str) -> str:
    cleaned = re.sub(r"[\(\)]", "", str(text))
    cleaned = re.sub(
        r"[\U00010000-\U0010ffff\u2600-\u27bf\u2300-\u23ff\ufe0f\u200d]",
        "",
        cleaned
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > 60:
        cleaned = cleaned[:57].rstrip() + "..."
    return cleaned or "Option"


def _store_quiz(payload: dict) -> str:
    if len(active_quizzes) >= 500:
        oldest_key = next(iter(active_quizzes))
        active_quizzes.pop(oldest_key, None)
    token = uuid.uuid4().hex[:10]
    active_quizzes[token] = payload
    return token


def _build_quiz_keyboard(prefix: str, token: str, options: list[str]) -> InlineKeyboardMarkup:
    cleaned_options = [_clean_button_text(opt) for opt in options]
    builder = InlineKeyboardBuilder()
    for idx, label in enumerate(cleaned_options):
        builder.button(text=label, callback_data=f"{prefix}:{token}:{idx}")
    builder.button(text="I do not know", callback_data=f"{prefix}:{token}:idk")
    if all(len(label) <= 20 for label in cleaned_options):
        builder.adjust(2, 2, 1)
    else:
        builder.adjust(1)
    return builder.as_markup()


def get_cancel_setting_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Cancel", callback_data="cancel_setting")
    builder.adjust(1)
    return builder.as_markup()


async def send_word_intro(bot: Bot, chat_id: int, word_entry) -> bool:
    builder = InlineKeyboardBuilder()
    builder.button(text="Learn", callback_data=f"intro:{word_entry.id}:learn")
    builder.button(text="Skip", callback_data=f"intro:{word_entry.id}:skip")
    builder.adjust(2)

    text = (
        f"✨ <b>New Word Discovery</b>\n\n"
        f"Word: <b>{html.escape(word_entry.word.upper())}</b>\n"
        f"Translation: <b>{html.escape(word_entry.translation)}</b>\n"
        f"Example: {html.escape(word_entry.description)}\n\n"
        f"Do you want to add this word to your learning stream?"
    )
    await bot.send_message(
        chat_id=chat_id,
        text=text,
        reply_markup=builder.as_markup(),
        parse_mode="HTML"
    )
    return True


async def send_word_review(bot: Bot, chat_id: int, word_entry) -> bool:
    quiz_data = await ai_logic.generate_word_quiz_options(
        word_entry.word, word_entry.translation
    )
    options = quiz_data["options"]
    correct_index = quiz_data["correct_index"]

    token = _store_quiz({
        "type": "word",
        "word_id": word_entry.id,
        "word": word_entry.word,
        "translation": word_entry.translation,
        "description": word_entry.description,
        "options": options,
        "correct_index": correct_index
    })

    keyboard = _build_quiz_keyboard("wans", token, options)
    text = (
        f"🔔 <b>Spaced Repetition Review</b>\n\n"
        f"Choose the Ukrainian translation for:\n"
        f"👉 <b>{html.escape(word_entry.word.upper())}</b>"
    )
    await bot.send_message(
        chat_id=chat_id,
        text=text,
        reply_markup=keyboard,
        parse_mode="HTML"
    )
    return True


async def send_tense_quiz(bot: Bot, chat_id: int, tense_name: str, task_type: str) -> bool:
    task_details = await ai_logic.generate_tense_task(tense_name, task_type)
    options = task_details["options"]
    correct_index = task_details["correct_index"]
    clean_sentence = re.sub(r"<[^>]+>", "", task_details["sentence"]).replace("**", "").strip()

    token = _store_quiz({
        "type": "tense",
        "tense_name": tense_name,
        "task_type": task_details["task_type"],
        "sentence": clean_sentence,
        "options": options,
        "correct_index": correct_index,
        "correct_answer": task_details["correct_answer"],
        "explanation": task_details["explanation"]
    })

    keyboard = _build_quiz_keyboard("tans", token, options)
    if task_details["task_type"] == "fill_in_the_blank":
        text = (
            f"📝 <b>Grammar Practice: Fill in the Blank</b>\n\n"
            f"Sentence:\n👉 {html.escape(clean_sentence)}\n\n"
            f"Choose the correct verb form:"
        )
    else:
        text = (
            f"🔍 <b>Grammar Practice: Guess the Tense</b>\n\n"
            f"Sentence:\n👉 \"{html.escape(clean_sentence)}\"\n\n"
            f"Choose the correct tense:"
        )

    await bot.send_message(
        chat_id=chat_id,
        text=text,
        reply_markup=keyboard,
        parse_mode="HTML"
    )
    return True


async def send_tense_usage_quiz(bot: Bot, chat_id: int, tense_name: str, mode: str) -> bool:
    all_rules = await database.get_all_tense_rules()
    target_rule = next((r for r in all_rules if r.tense_name == tense_name), None)
    if not target_rule:
        return False

    rules_dicts = [
        {
            "tense_name": r.tense_name,
            "description": r.description,
            "structure_formula": r.structure_formula
        }
        for r in all_rules
    ]
    quiz_data = await ai_logic.generate_tense_usage_quiz(
        tense_name=tense_name,
        tense_description=target_rule.description,
        all_rules=rules_dicts,
        mode=mode
    )
    options = quiz_data["options"]
    correct_index = quiz_data["correct_index"]
    clean_question = re.sub(r"<[^>]+>", "", quiz_data["question"]).replace("**", "").strip()

    token = _store_quiz({
        "type": "tense_usage",
        "mode": quiz_data["mode"],
        "tense_name": tense_name,
        "question": clean_question,
        "options": options,
        "correct_index": correct_index,
        "correct_answer": quiz_data["correct_answer"],
        "explanation": quiz_data["explanation"]
    })

    keyboard = _build_quiz_keyboard("tuans", token, options)
    if quiz_data["mode"] == "name_to_desc":
        text = (
            f"📘 <b>Tense Usage Quiz: When to Use</b>\n\n"
            f"👉 <b>{html.escape(tense_name)}</b>\n"
            f"{html.escape(clean_question)}"
        )
    else:
        text = (
            f"📘 <b>Tense Usage Quiz: Identify the Tense</b>\n\n"
            f"👉 {html.escape(clean_question)}\n\n"
            f"Which tense matches this usage?"
        )

    await bot.send_message(
        chat_id=chat_id,
        text=text,
        reply_markup=keyboard,
        parse_mode="HTML"
    )
    return True


async def send_daily_story(bot: Bot, chat_id: int) -> bool:
    words = await database.get_learning_words_sample(limit=4)
    if not words:
        return False

    story_data = await ai_logic.generate_daily_story(words)
    story_text = story_data.get("story", "")
    translation_text = story_data.get("translation", "")
    if not story_text:
        return False

    word_pairs = [{"word": w.word, "translation": w.translation} for w in words]
    token = _store_quiz({
        "type": "story",
        "story": story_text,
        "translation": translation_text,
        "words": word_pairs
    })

    builder = InlineKeyboardBuilder()
    builder.button(text="Show translation", callback_data=f"story:{token}")
    builder.adjust(1)

    text = f"📖 <b>Daily Micro-Story</b>\n\n{story_text}"
    await bot.send_message(
        chat_id=chat_id,
        text=text,
        reply_markup=builder.as_markup(),
        parse_mode="HTML"
    )
    return True


@router.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer(
        "👋 <b>Welcome to your Personal English Learning Bot!</b>\n\n"
        "This bot helps you master English vocabulary and grammar through interactive, non-blocking quizzes:\n\n"
        "1️⃣ <b>Spaced Repetition System</b>: Automatically introduces B1-B2 words, lets you add custom words by typing them, and schedules multiple-choice reviews.\n"
        "2️⃣ <b>Grammar Trainer</b>: Daily multiple-choice quizzes for all 12 English tenses with AI explanations.\n"
        "3️⃣ <b>Daily Micro-Story</b>: Short B1-B2 stories built from your active learning words.\n\n"
        "📋 <b>Available Commands</b>:\n"
        "• /help - Show instruction details\n"
        "• /stats - Check your learning progress\n"
        "• /practiceword - Review a due word immediately\n"
        "• /practicetense - Practice a tense task immediately\n"
        "• /practicetenseusage - Practice a tense usage quiz immediately\n"
        "• /story - Generate a micro-story now\n"
        "• /settings - Configure daily limits and weights\n"
        "• /trigger - Manually generate today's learning schedule",
        parse_mode="HTML"
    )


@router.message(Command("help"))
async def cmd_help(message: Message):
    await message.answer(
        "📖 <b>How to use this Bot</b>:\n\n"
        "• <b>Adding Words</b>: Just type any English word or phrase and send it. The bot will translate it and add it to your learning stream.\n"
        "• <b>Answering Tasks</b>: Every quiz is self-contained with inline buttons. You can answer older messages anytime without blocking new ones.\n"
        "• <b>Scheduler</b>: At 08:55 AM daily, the bot refills new B1-B2 words if needed and spaces reviews, new words, and tense tasks across active hours. A daily micro-story arrives at 19:00.\n\n"
        "📋 <b>Available Commands</b>:\n"
        "• /help - Show instruction details\n"
        "• /stats - Check your learning progress\n"
        "• /practiceword - Review a due word immediately\n"
        "• /practicetense - Practice a tense task immediately\n"
        "• /practicetenseusage - Practice a tense usage quiz immediately\n"
        "• /story - Generate a micro-story now\n"
        "• /settings - Configure daily limits and weights\n"
        "• /trigger - Manually generate today's learning schedule",
        parse_mode="HTML"
    )


@router.message(Command("stats"))
async def cmd_stats(message: Message):
    stats = await database.get_db_stats()

    stages_text = ""
    for stage in sorted(stats["stages"].keys()):
        count = stats["stages"][stage]
        interval = config.SRS_INTERVALS.get(stage, 120)
        stages_text += f"• Stage {stage} ({interval} days): <b>{count}</b> words\n"

    if not stages_text:
        stages_text = "No words in learning stream yet."

    await message.answer(
        f"📊 <b>Your Learning Stats</b>:\n\n"
        f"• Total words in database: <b>{stats['total_words']}</b>\n"
        f"• New words waiting: <b>{stats['new_words']}</b>\n"
        f"• Learning words: <b>{stats['learning_words']}</b>\n"
        f"• Mastered words: <b>{stats['mastered_words']}</b>\n"
        f"• Due for review now: <b>{stats['due_words']}</b>\n\n"
        f"📋 <b>Learning SRS Stages</b>:\n{stages_text}",
        parse_mode="HTML"
    )


@router.message(Command("trigger"))
async def cmd_trigger(message: Message):
    import scheduler
    await scheduler.generate_daily_schedule()

    pending_count = len([t for t in scheduler.daily_tasks if t["status"] == "pending"])
    await message.answer(
        f"🔄 <b>Schedule Generated!</b>\n\n"
        f"Created <b>{pending_count}</b> tasks in the daily dispatcher. They will fire throughout active hours.",
        parse_mode="HTML"
    )


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext):
    current_state = await state.get_state()
    if current_state is None:
        await message.answer("ℹ️ No active setting input to cancel.")
    else:
        await state.clear()
        await message.answer("❌ Current action has been cancelled.")


@router.message(Command("practiceword"))
async def cmd_practice_word(message: Message):
    due_words = await database.get_due_words(1)
    if not due_words:
        await message.answer("✅ No words are currently due for review! Add some new words or wait for the next scheduled review.")
        return

    try:
        await send_word_review(message.bot, message.chat.id, due_words[0])
    except Exception as e:
        await message.answer(f"⚠️ Error sending word review: {e}")


@router.message(Command("practicetense"))
async def cmd_practice_tense(message: Message):
    settings = await database.get_settings()
    tense_weights_dict = json.loads(settings.tense_weights)
    fill_in_blank_percentage = settings.fill_in_blank_percentage

    active_tenses = [(k, float(v)) for k, v in tense_weights_dict.items() if float(v) > 0]
    if not active_tenses:
        await message.answer("⚠️ All tense weights are set to 0. Update tense weights in /settings first.")
        return

    tenses_pool = [k for k, _ in active_tenses]
    tense_weights = [v for _, v in active_tenses]
    tense_name = random.choices(tenses_pool, weights=tense_weights, k=1)[0]
    task_type = "fill_in_the_blank" if random.randint(1, 100) <= fill_in_blank_percentage else "guess_the_tense"

    try:
        await send_tense_quiz(message.bot, message.chat.id, tense_name, task_type)
    except Exception as e:
        await message.answer(f"⚠️ Error generating grammar task: {e}")


@router.message(Command("practicetenseusage"))
async def cmd_practice_tense_usage(message: Message):
    settings = await database.get_settings()
    tense_weights_dict = json.loads(settings.tense_weights)
    active_tense_names = [k for k, v in tense_weights_dict.items() if float(v) > 0]
    if not active_tense_names:
        await message.answer("⚠️ All tense weights are set to 0. Update tense weights in /settings first.")
        return

    tense_name = random.choice(active_tense_names)
    mode = "name_to_desc" if random.randint(1, 100) <= settings.tense_usage_name_to_desc_pct else "desc_to_name"

    try:
        sent = await send_tense_usage_quiz(message.bot, message.chat.id, tense_name, mode)
        if not sent:
            await message.answer(f"⚠️ No tense rule found for {tense_name}.")
    except Exception as e:
        await message.answer(f"⚠️ Error generating tense usage quiz: {e}")


@router.message(Command("story"))
async def cmd_story(message: Message):
    try:
        sent = await send_daily_story(message.bot, message.chat.id)
        if not sent:
            await message.answer("ℹ️ You need at least one word in your learning stream to generate a story.")
    except Exception as e:
        await message.answer(f"⚠️ Error generating story: {e}")


@router.callback_query(F.data.startswith("intro:"))
async def process_word_intro_callback(callback: CallbackQuery):
    parts = callback.data.split(":")
    if len(parts) != 3:
        await callback.answer("Invalid action.")
        return

    try:
        word_id = int(parts[1])
    except ValueError:
        await callback.answer("Invalid word.")
        return

    action = parts[2]
    learn = action == "learn"
    word_entry = await database.activate_new_word(word_id, learn=learn)
    if not word_entry:
        await callback.answer("Word not found.")
        return

    if learn:
        text = (
            f"✅ <b>Added to Learning Stream</b>\n\n"
            f"Word: <b>{html.escape(word_entry.word.upper())}</b>\n"
            f"Translation: <b>{html.escape(word_entry.translation)}</b>\n"
            f"Example: {html.escape(word_entry.description)}\n\n"
            f"📅 First review scheduled for <b>{word_entry.next_review_datetime.strftime('%Y-%m-%d %H:%M')}</b>."
        )
    else:
        text = (
            f"⏭ <b>Word Skipped</b>\n\n"
            f"Word: <b>{html.escape(word_entry.word.upper())}</b>\n"
            f"Translation: {html.escape(word_entry.translation)}\n\n"
            f"Marked as ignored. It will not be shown again."
        )

    await callback.message.edit_text(text, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("wans:"))
async def process_word_quiz_callback(callback: CallbackQuery):
    parts = callback.data.split(":")
    if len(parts) != 3:
        await callback.answer("Invalid quiz data.")
        return

    token = parts[1]
    choice = parts[2]
    quiz = active_quizzes.pop(token, None)
    if not quiz:
        await callback.answer("This quiz was already answered or expired.")
        return

    if choice == "idk":
        is_correct = False
        chosen_text = "I do not know"
    else:
        try:
            selected_index = int(choice)
            is_correct = selected_index == quiz["correct_index"]
            chosen_text = quiz["options"][selected_index] if 0 <= selected_index < len(quiz["options"]) else ""
        except ValueError:
            is_correct = False
            chosen_text = ""

    updated_word = await database.update_word_review(quiz["word_id"], correct=is_correct)

    if updated_word:
        next_review_str = updated_word.next_review_datetime.strftime("%Y-%m-%d %H:%M")
        stage_num = updated_word.interval_stage
        status_line = (
            f"🏆 Status: <b>Mastered</b>"
            if updated_word.status == "mastered"
            else f"📈 SRS Stage: <b>{stage_num}</b>\n📅 Next review: <b>{next_review_str}</b>"
        )
    else:
        status_line = "ℹ️ Word entry is no longer in database."

    if is_correct:
        header = "✅ <b>Correct!</b>"
    else:
        header = f"❌ <b>Incorrect.</b> Your choice: {html.escape(chosen_text)}"

    text = (
        f"{header}\n\n"
        f"Word: <b>{html.escape(quiz['word'].upper())}</b>\n"
        f"Translation: <b>{html.escape(quiz['translation'])}</b>\n"
        f"Context: {html.escape(quiz['description'])}\n\n"
        f"{status_line}"
    )

    await callback.message.edit_text(text, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("tans:"))
async def process_tense_quiz_callback(callback: CallbackQuery):
    parts = callback.data.split(":")
    if len(parts) != 3:
        await callback.answer("Invalid quiz data.")
        return

    token = parts[1]
    choice = parts[2]
    quiz = active_quizzes.pop(token, None)
    if not quiz:
        await callback.answer("This quiz was already answered or expired.")
        return

    if choice == "idk":
        is_correct = False
        chosen_text = "I do not know"
    else:
        try:
            selected_index = int(choice)
            is_correct = selected_index == quiz["correct_index"]
            chosen_text = quiz["options"][selected_index] if 0 <= selected_index < len(quiz["options"]) else ""
        except ValueError:
            is_correct = False
            chosen_text = ""

    tense_name = quiz["tense_name"]
    rule = await database.get_tense_rule(tense_name)

    explanation_lines = []
    if quiz.get("explanation"):
        explanation_lines.append(quiz["explanation"])
    if rule:
        explanation_lines.append(
            f"<b>{html.escape(tense_name)}</b> ({html.escape(rule.structure_formula)}): {html.escape(rule.description)}"
        )
    unified_explanation = "\n".join(explanation_lines)

    if is_correct:
        header = "✅ <b>Correct!</b>"
    else:
        header = f"❌ <b>Incorrect.</b> Your choice: {html.escape(chosen_text)}"

    text = (
        f"{header}\n\n"
        f"Sentence: {html.escape(quiz['sentence'])}\n"
        f"Correct answer: <b>{html.escape(quiz['correct_answer'])}</b>\n\n"
        f"💡 <b>Пояснення</b>:\n{unified_explanation}"
    )

    await callback.message.edit_text(text, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("tuans:"))
async def process_tense_usage_quiz_callback(callback: CallbackQuery):
    parts = callback.data.split(":")
    if len(parts) != 3:
        await callback.answer("Invalid quiz data.")
        return

    token = parts[1]
    choice = parts[2]
    quiz = active_quizzes.pop(token, None)
    if not quiz:
        await callback.answer("This quiz was already answered or expired.")
        return

    if choice == "idk":
        is_correct = False
        chosen_text = "I do not know"
    else:
        try:
            selected_index = int(choice)
            is_correct = selected_index == quiz["correct_index"]
            chosen_text = quiz["options"][selected_index] if 0 <= selected_index < len(quiz["options"]) else ""
        except ValueError:
            is_correct = False
            chosen_text = ""

    tense_name = quiz["tense_name"]
    rule = await database.get_tense_rule(tense_name)

    explanation_lines = []
    if quiz.get("explanation"):
        explanation_lines.append(quiz["explanation"])
    if rule:
        explanation_lines.append(
            f"<b>{html.escape(tense_name)}</b> ({html.escape(rule.structure_formula)}): {html.escape(rule.description)}"
        )
    unified_explanation = "\n".join(explanation_lines)

    if is_correct:
        header = "✅ <b>Correct!</b>"
    else:
        header = f"❌ <b>Incorrect.</b> Your choice: {html.escape(chosen_text)}"

    text = (
        f"{header}\n\n"
        f"Question: {html.escape(quiz['question'])}\n"
        f"Correct answer: <b>{html.escape(quiz['correct_answer'])}</b>\n\n"
        f"💡 <b>Пояснення</b>:\n{unified_explanation}"
    )

    await callback.message.edit_text(text, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("story:"))
async def process_story_callback(callback: CallbackQuery):
    parts = callback.data.split(":")
    if len(parts) != 2:
        await callback.answer("Invalid story data.")
        return

    token = parts[1]
    story_data = active_quizzes.pop(token, None)
    if not story_data:
        await callback.answer("Translation is no longer available.")
        return

    words_lines = "\n".join(
        [
            f"• <b>{html.escape(item['word'])}</b> — {html.escape(item['translation'])}"
            for item in story_data["words"]
        ]
    )

    text = (
        f"📖 <b>Daily Micro-Story</b>\n\n"
        f"{story_data['story']}\n\n"
        f"🇺🇦 <b>Translation</b>:\n{html.escape(story_data['translation'])}\n\n"
        f"🔑 <b>Target Words</b>:\n{words_lines}"
    )

    await callback.message.edit_text(text, parse_mode="HTML")
    await callback.answer()


def get_settings_keyboard(tense_usage_enabled: bool = False) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Words Per Day", callback_data="set_words_per_day")
    builder.button(text="New Words Per Day", callback_data="set_new_words_per_day")
    builder.button(text="Tenses Per Day", callback_data="set_tenses_per_day")
    builder.button(text="Task Type Split", callback_data="set_split")
    builder.button(text="Tense Weights", callback_data="set_weights")
    builder.button(text="Min Gap", callback_data="set_min_gap")
    builder.button(text="Active Hours", callback_data="set_active_hours")
    builder.button(
        text=f"Tense Usage: {'ON' if tense_usage_enabled else 'OFF'}",
        callback_data="toggle_tense_usage"
    )
    builder.button(text="Usage Questions/Day", callback_data="set_tense_usage_per_day")
    builder.button(text="Usage Question Split", callback_data="set_tense_usage_split")
    builder.button(text="Delete Word", callback_data="delete_word")
    builder.button(text="Close Settings", callback_data="close_settings")
    builder.adjust(2)
    return builder.as_markup()


def _format_settings_text(settings) -> str:
    weights = json.loads(settings.tense_weights)
    weights_text = "\n".join([f"• {k}: {v * 100:.1f}%".replace(".0%", "%") for k, v in weights.items()])
    usage_status = "ON" if settings.tense_usage_enabled else "OFF"

    return (
        f"⚙️ <b>Bot Settings</b>\n\n"
        f"• <b>Words Per Day:</b> {settings.words_per_day}\n"
        f"• <b>New Words Per Day:</b> {settings.new_words_per_day}\n"
        f"• <b>Tenses Per Day:</b> {settings.tenses_per_day}\n"
        f"• <b>Task Type Split:</b> {settings.fill_in_blank_percentage}% fill-in, "
        f"{100 - settings.fill_in_blank_percentage}% guess-the-tense\n"
        f"• <b>Min Gap:</b> {settings.min_gap_minutes} mins\n"
        f"• <b>Active Hours:</b> {settings.active_start_hour:02d}:00 - {settings.active_end_hour:02d}:00\n"
        f"• <b>Tense Usage Quiz:</b> {usage_status}\n"
        f"• <b>Usage Questions/Day:</b> {settings.tense_usage_per_day}\n"
        f"• <b>Usage Question Split:</b> {settings.tense_usage_name_to_desc_pct}% Tense -> Usage, "
        f"{100 - settings.tense_usage_name_to_desc_pct}% Usage -> Tense\n\n"
        f"📊 <b>Tense Weights:</b>\n{weights_text}\n\n"
        f"Select a setting to modify:"
    )


@router.message(Command("settings"))
async def cmd_settings(message: Message):
    settings = await database.get_settings()
    await message.answer(
        _format_settings_text(settings),
        reply_markup=get_settings_keyboard(bool(settings.tense_usage_enabled)),
        parse_mode="HTML"
    )


@router.callback_query(F.data == "cancel_setting")
async def process_cancel_setting(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    try:
        await callback.message.delete()
    except Exception:
        await callback.message.edit_text("Cancelled.")
    await callback.answer("Cancelled.")


@router.callback_query(F.data == "set_words_per_day")
async def process_set_words_per_day(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "Enter the number of review words per day:",
        reply_markup=get_cancel_setting_keyboard()
    )
    await state.set_state(SettingsStates.waiting_for_words_per_day)
    await callback.answer()


@router.callback_query(F.data == "set_new_words_per_day")
async def process_set_new_words_per_day(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "Enter the number of new words per day:",
        reply_markup=get_cancel_setting_keyboard()
    )
    await state.set_state(SettingsStates.waiting_for_new_words_per_day)
    await callback.answer()


@router.callback_query(F.data == "set_tenses_per_day")
async def process_set_tenses_per_day(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "Enter the number of tenses per day:",
        reply_markup=get_cancel_setting_keyboard()
    )
    await state.set_state(SettingsStates.waiting_for_tenses_per_day)
    await callback.answer()


@router.callback_query(F.data == "set_split")
async def process_set_split(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "Enter the fill-in-the-blank percentage:",
        reply_markup=get_cancel_setting_keyboard()
    )
    await state.set_state(SettingsStates.waiting_for_split)
    await callback.answer()


@router.callback_query(F.data == "set_weights")
async def process_set_weights(callback: CallbackQuery):
    builder = InlineKeyboardBuilder()
    builder.button(text="Change All", callback_data="weights_change_all")
    builder.button(text="Change Specific Tense", callback_data="weights_change_specific")
    builder.button(text="Close Settings", callback_data="close_settings")
    builder.adjust(1)
    await callback.message.edit_text("How would you like to update the tense weights?", reply_markup=builder.as_markup())
    await callback.answer()


@router.callback_query(F.data == "weights_change_specific")
async def process_weights_change_specific(callback: CallbackQuery):
    builder = InlineKeyboardBuilder()
    for tense in config.TENSE_WEIGHTS.keys():
        builder.button(text=tense, callback_data=f"set_specific_weight:{tense}")
    builder.button(text="Close Settings", callback_data="close_settings")
    builder.adjust(2)
    await callback.message.edit_text("Select the tense to update:", reply_markup=builder.as_markup())
    await callback.answer()


@router.callback_query(F.data.startswith("set_specific_weight:"))
async def process_set_specific_weight(callback: CallbackQuery, state: FSMContext):
    tense_name = callback.data.split(":", 1)[1]
    await callback.message.answer(
        f"Enter the new percentage for {tense_name}:",
        reply_markup=get_cancel_setting_keyboard()
    )
    await state.set_state(SettingsStates.waiting_for_specific_weight)
    await state.update_data(tense_name=tense_name)
    await callback.answer()


@router.callback_query(F.data == "weights_change_all")
async def process_weights_change_all(callback: CallbackQuery, state: FSMContext):
    tenses = list(config.TENSE_WEIGHTS.keys())
    await state.update_data(tenses=tenses, current_index=0, new_weights={})
    await state.set_state(SettingsStates.waiting_for_all_weights_step)
    first_tense = tenses[0]
    await callback.message.answer(
        f"Enter the percentage for {first_tense}:",
        reply_markup=get_cancel_setting_keyboard()
    )
    await callback.answer()


@router.callback_query(F.data == "set_min_gap")
async def process_set_min_gap(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "Enter the minimum gap in minutes:",
        reply_markup=get_cancel_setting_keyboard()
    )
    await state.set_state(SettingsStates.waiting_for_min_gap)
    await callback.answer()


@router.callback_query(F.data == "set_active_hours")
async def process_set_active_hours(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "Enter start and end hours separated by a space or dash (e.g., 10 22 or 10-22):",
        reply_markup=get_cancel_setting_keyboard()
    )
    await state.set_state(SettingsStates.waiting_for_active_hours)
    await callback.answer()


@router.callback_query(F.data == "toggle_tense_usage")
async def process_toggle_tense_usage(callback: CallbackQuery):
    settings = await database.get_settings()
    new_val = 0 if settings.tense_usage_enabled else 1
    await database.update_settings(tense_usage_enabled=new_val)
    updated = await database.get_settings()
    await callback.message.edit_text(
        _format_settings_text(updated),
        reply_markup=get_settings_keyboard(bool(updated.tense_usage_enabled)),
        parse_mode="HTML"
    )
    await callback.answer(f"Tense Usage Quiz {'enabled' if new_val else 'disabled'}.")


@router.callback_query(F.data == "set_tense_usage_per_day")
async def process_set_tense_usage_per_day(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "Enter the number of tense usage questions per day:",
        reply_markup=get_cancel_setting_keyboard()
    )
    await state.set_state(SettingsStates.waiting_for_tense_usage_per_day)
    await callback.answer()


@router.callback_query(F.data == "set_tense_usage_split")
async def process_set_tense_usage_split(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "Enter the percentage for Tense -> Usage questions (0-100):",
        reply_markup=get_cancel_setting_keyboard()
    )
    await state.set_state(SettingsStates.waiting_for_tense_usage_split)
    await callback.answer()


@router.callback_query(F.data == "close_settings")
async def process_close_settings(callback: CallbackQuery):
    await callback.message.delete()
    await callback.answer("Settings menu closed.")


@router.message(SettingsStates.waiting_for_words_per_day)
async def process_words_per_day_input(message: Message, state: FSMContext):
    val_text = message.text.strip()
    try:
        val = int(val_text)
        if val < 0:
            raise ValueError()
        await database.update_settings(words_per_day=val)
        await message.answer(f"✅ Words per day updated to <b>{val}</b>.", parse_mode="HTML")
        await state.clear()
        await cmd_settings(message)
    except ValueError:
        await message.answer(
            "⚠️ Invalid value. Please enter a valid number.",
            reply_markup=get_cancel_setting_keyboard()
        )


@router.message(SettingsStates.waiting_for_new_words_per_day)
async def process_new_words_per_day_input(message: Message, state: FSMContext):
    val_text = message.text.strip()
    try:
        val = int(val_text)
        if val < 0:
            raise ValueError()
        await database.update_settings(new_words_per_day=val)
        await message.answer(f"✅ New words per day updated to <b>{val}</b>.", parse_mode="HTML")
        await state.clear()
        await cmd_settings(message)
    except ValueError:
        await message.answer(
            "⚠️ Invalid value. Please enter a valid number.",
            reply_markup=get_cancel_setting_keyboard()
        )


@router.message(SettingsStates.waiting_for_tenses_per_day)
async def process_tenses_per_day_input(message: Message, state: FSMContext):
    val_text = message.text.strip()
    try:
        val = int(val_text)
        if val < 0:
            raise ValueError()
        await database.update_settings(tenses_per_day=val)
        await message.answer(f"✅ Tenses per day updated to <b>{val}</b>.", parse_mode="HTML")
        await state.clear()
        await cmd_settings(message)
    except ValueError:
        await message.answer(
            "⚠️ Invalid value. Please enter a valid number.",
            reply_markup=get_cancel_setting_keyboard()
        )


@router.message(SettingsStates.waiting_for_split)
async def process_split_input(message: Message, state: FSMContext):
    val_text = message.text.strip()
    try:
        val = int(val_text)
        if val < 0 or val > 100:
            raise ValueError()
        await database.update_settings(fill_in_blank_percentage=val)
        await message.answer(f"✅ Fill-in-the-blank percentage updated to <b>{val}%</b>.", parse_mode="HTML")
        await state.clear()
        await cmd_settings(message)
    except ValueError:
        await message.answer(
            "⚠️ Invalid value. Please enter a valid percentage.",
            reply_markup=get_cancel_setting_keyboard()
        )


@router.message(SettingsStates.waiting_for_specific_weight)
async def process_specific_weight_input(message: Message, state: FSMContext):
    val_text = message.text.strip()
    data = await state.get_data()
    tense_name = data.get("tense_name")

    try:
        val = int(val_text)
        if val < 0:
            raise ValueError()

        settings = await database.get_settings()
        current_weights = json.loads(settings.tense_weights)
        current_weights[tense_name] = val / 100.0

        await database.update_settings(tense_weights=current_weights)
        await message.answer(f"✅ Weight for <b>{tense_name}</b> updated to <b>{val}%</b>.", parse_mode="HTML")
        await state.clear()
        await cmd_settings(message)
    except ValueError:
        await message.answer(
            "⚠️ Invalid value.",
            reply_markup=get_cancel_setting_keyboard()
        )


@router.message(SettingsStates.waiting_for_all_weights_step)
async def process_all_weights_step_input(message: Message, state: FSMContext):
    val_text = message.text.strip()
    data = await state.get_data()
    tenses = data["tenses"]
    current_index = data["current_index"]
    new_weights = data["new_weights"]
    current_tense = tenses[current_index]

    try:
        val = int(val_text)
        if val < 0:
            raise ValueError()

        new_weights[current_tense] = val / 100.0
        current_index += 1

        if current_index < len(tenses):
            next_tense = tenses[current_index]
            await state.update_data(current_index=current_index, new_weights=new_weights)
            await message.answer(
                f"Enter the percentage for {next_tense}:",
                reply_markup=get_cancel_setting_keyboard()
            )
        else:
            await database.update_settings(tense_weights=new_weights)
            await message.answer("✅ All tense weights updated successfully.")
            await state.clear()
            await cmd_settings(message)
    except ValueError:
        await message.answer(
            "⚠️ Invalid value.",
            reply_markup=get_cancel_setting_keyboard()
        )


@router.message(SettingsStates.waiting_for_min_gap)
async def process_min_gap_input(message: Message, state: FSMContext):
    val_text = message.text.strip()
    try:
        val = int(val_text)
        if val <= 0:
            raise ValueError()
        await database.update_settings(min_gap_minutes=val)
        await message.answer(f"✅ Min gap updated to <b>{val}</b> minutes.", parse_mode="HTML")
        await state.clear()
        await cmd_settings(message)
    except ValueError:
        await message.answer(
            "⚠️ Invalid value. Please enter a valid number.",
            reply_markup=get_cancel_setting_keyboard()
        )


@router.message(SettingsStates.waiting_for_active_hours)
async def process_active_hours_input(message: Message, state: FSMContext):
    val_text = message.text.strip()
    try:
        parts = [p for p in re.split(r"[\s\-]+", val_text) if p]
        if len(parts) != 2:
            raise ValueError()
        start_hour = int(parts[0])
        end_hour = int(parts[1])
        if not (0 <= start_hour < end_hour <= 23):
            raise ValueError()
        await database.update_settings(
            active_start_hour=start_hour,
            active_end_hour=end_hour
        )
        await message.answer(
            f"✅ Active hours updated to <b>{start_hour:02d}:00 - {end_hour:02d}:00</b>.",
            parse_mode="HTML"
        )
        await state.clear()
        await cmd_settings(message)
    except ValueError:
        await message.answer(
            "⚠️ Invalid range. Enter two hours from 0 to 23 with start earlier than end (e.g., 10 22 or 10-22).",
            reply_markup=get_cancel_setting_keyboard()
        )


@router.message(SettingsStates.waiting_for_tense_usage_per_day)
async def process_tense_usage_per_day_input(message: Message, state: FSMContext):
    val_text = message.text.strip()
    try:
        val = int(val_text)
        if val < 0:
            raise ValueError()
        await database.update_settings(tense_usage_per_day=val)
        await message.answer(f"✅ Usage questions per day updated to <b>{val}</b>.", parse_mode="HTML")
        await state.clear()
        await cmd_settings(message)
    except ValueError:
        await message.answer(
            "⚠️ Invalid value. Please enter a valid number.",
            reply_markup=get_cancel_setting_keyboard()
        )


@router.message(SettingsStates.waiting_for_tense_usage_split)
async def process_tense_usage_split_input(message: Message, state: FSMContext):
    val_text = message.text.strip()
    try:
        val = int(val_text)
        if val < 0 or val > 100:
            raise ValueError()
        await database.update_settings(tense_usage_name_to_desc_pct=val)
        await message.answer(
            f"✅ Usage question split updated to <b>{val}%</b> Tense -> Usage.",
            parse_mode="HTML"
        )
        await state.clear()
        await cmd_settings(message)
    except ValueError:
        await message.answer(
            "⚠️ Invalid value. Please enter a valid percentage (0-100).",
            reply_markup=get_cancel_setting_keyboard()
        )


@router.callback_query(F.data == "delete_word")
async def process_delete_word_callback(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "Type the exact word you want to delete:",
        reply_markup=get_cancel_setting_keyboard()
    )
    await state.set_state(SettingsStates.waiting_for_word_delete)
    await callback.answer()


@router.message(SettingsStates.waiting_for_word_delete)
async def process_word_delete_input(message: Message, state: FSMContext):
    word_text = message.text.strip()
    success = await database.delete_word(word_text)
    if success:
        await message.answer(f"✅ Word <b>{html.escape(word_text)}</b> deleted successfully.", parse_mode="HTML")
    else:
        await message.answer(f"❌ Word <b>{html.escape(word_text)}</b> not found in database.", parse_mode="HTML")
    await state.clear()
    await cmd_settings(message)


@router.message(F.text)
async def process_new_word(message: Message, state: FSMContext):
    word_text = message.text.strip()

    if word_text.startswith("/"):
        await message.answer("⚠️ Unknown command. Type /help to see available commands.")
        return

    existing_word = await database.get_word_by_word(word_text)
    if existing_word:
        await message.answer(
            f"⚠️ <b>'{html.escape(word_text)}' is already in your database!</b>\n\n"
            f"• Status: <b>{existing_word.status}</b>\n"
            f"• Translation: {html.escape(existing_word.translation)}\n"
            f"• Context: {html.escape(existing_word.description)}\n"
            f"• Current SRS Stage: {existing_word.interval_stage}\n"
            f"• Next review: {existing_word.next_review_datetime.strftime('%Y-%m-%d %H:%M')}",
            parse_mode="HTML"
        )
        return

    processing_msg = await message.answer(
        f"🔍 <b>AI is translating and creating context for '{html.escape(word_text)}'...</b>",
        parse_mode="HTML"
    )

    try:
        details = await ai_logic.generate_word_details(word_text)
    except Exception as e:
        await processing_msg.edit_text(f"⚠️ Failed to translate word: {e}")
        return

    await database.add_word(
        word=word_text,
        translation=details["translation"],
        description=details["description"],
        status="learning"
    )

    await processing_msg.edit_text(
        f"🆕 <b>Word Added to Learning Stream!</b>\n\n"
        f"• Word: <b>{html.escape(word_text.upper())}</b>\n"
        f"• Translation: <b>{html.escape(details['translation'])}</b>\n"
        f"• Context: {html.escape(details['description'])}\n\n"
        f"📅 Scheduled for your first review tomorrow.",
        parse_mode="HTML"
    )
