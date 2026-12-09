import asyncio
import datetime
import random
import json
from aiogram import Bot
from zoneinfo import ZoneInfo

import config
import database
import ai_logic
import handlers

task_queue = asyncio.Queue()

daily_tasks = []

last_sent_time = datetime.datetime.min

last_schedule_date = None
last_reset_date = None
last_story_date = None


async def clear_task_queue():
    while not task_queue.empty():
        try:
            task_queue.get_nowait()
            task_queue.task_done()
        except (asyncio.QueueEmpty, ValueError):
            break
    print("🗑️ Task queue has been cleared (Daily 3:00 AM reset).")


async def refill_new_words():
    settings = await database.get_settings()
    threshold = max(settings.new_words_per_day + 3, 5)
    current_new_count = await database.count_new_words()
    if current_new_count >= threshold:
        return

    needed = max(5, threshold - current_new_count + 2)
    existing_words = await database.get_all_existing_words_list()
    print(f"Refilling new words pool (current={current_new_count}, threshold={threshold}, requesting={needed})...")
    try:
        generated = await ai_logic.generate_new_b1_words(existing_words, count=needed)
    except Exception as e:
        print(f"Error calling generate_new_b1_words during refill: {e}")
        return

    if not generated:
        print(f"Warning: generate_new_b1_words returned 0 words (requested={needed}).")
        return

    if len(generated) < needed:
        print(f"Warning: generate_new_b1_words returned {len(generated)} of {needed} requested words.")

    added_count = 0
    for item in generated:
        await database.add_word(
            word=item["word"],
            translation=item["translation"],
            description=item["description"],
            status="new"
        )
        added_count += 1
    print(f"✨ Auto-refilled {added_count} new B1-B2 words into database.")


async def generate_daily_schedule():
    global daily_tasks
    daily_tasks = []

    print("Generating daily schedule...")

    await refill_new_words()

    settings = await database.get_settings()
    words_per_day = settings.words_per_day
    new_words_per_day = settings.new_words_per_day
    tenses_per_day = settings.tenses_per_day
    tense_weights_dict = json.loads(settings.tense_weights)

    due_words = await database.get_due_words(words_per_day) if words_per_day > 0 else []
    new_words = await database.get_new_words(new_words_per_day) if new_words_per_day > 0 else []
    if new_words_per_day > 0 and len(new_words) < new_words_per_day:
        print(
            f"Not enough new words for daily schedule (have={len(new_words)}, need={new_words_per_day}). "
            f"Retrying refill..."
        )
        await refill_new_words()
        new_words = await database.get_new_words(new_words_per_day)

    selected_tenses = []
    if tenses_per_day > 0 and tense_weights_dict:
        active_tenses = [(k, float(v)) for k, v in tense_weights_dict.items() if float(v) > 0]
        if active_tenses:
            tenses_pool = [k for k, _ in active_tenses]
            tense_weights = [v for _, v in active_tenses]
            selected_tenses = random.choices(
                tenses_pool,
                weights=tense_weights,
                k=tenses_per_day
            )

    selected_tense_usage = []
    if settings.tense_usage_enabled and settings.tense_usage_per_day > 0 and tense_weights_dict:
        active_tense_names = [k for k, v in tense_weights_dict.items() if float(v) > 0]
        if active_tense_names:
            selected_tense_usage = [
                random.choice(active_tense_names)
                for _ in range(settings.tense_usage_per_day)
            ]

    tasks_pool = []
    for word in due_words:
        tasks_pool.append({"task_type": "word", "item_id": word.id})
    for word in new_words:
        tasks_pool.append({"task_type": "new_word", "item_id": word.id})
    for tense_name in selected_tenses:
        tasks_pool.append({"task_type": "tense", "item_id": tense_name})
    for tense_name in selected_tense_usage:
        tasks_pool.append({"task_type": "tense_usage", "item_id": tense_name})

    print(
        f"Prepared daily tasks pool: {len(due_words)} due words, "
        f"{len(new_words)} new words, {len(selected_tenses)} tenses, "
        f"{len(selected_tense_usage)} tense usage quizzes."
    )

    n_tasks = len(tasks_pool)
    if n_tasks == 0:
        print("No tasks to schedule for today.")
        return

    random.shuffle(tasks_pool)

    now = datetime.datetime.now(ZoneInfo("Europe/Kyiv"))
    start_dt = now.replace(hour=settings.active_start_hour, minute=0, second=0, microsecond=0)
    end_dt = now.replace(hour=settings.active_end_hour, minute=0, second=0, microsecond=0)

    if now > start_dt:
        start_dt = now + datetime.timedelta(minutes=5)

    total_minutes = int((end_dt - start_dt).total_seconds() / 60)

    min_gap = settings.min_gap_minutes
    required_gap_space = (n_tasks - 1) * min_gap

    if total_minutes <= 0:
        print("Warning: Currently outside active training hours. Scheduling will resume tomorrow.")
        return

    if total_minutes < required_gap_space:
        print("Warning: Active hours window is too small for the minimum gap. Spacing evenly.")
        step = max(1, total_minutes // n_tasks)
        scheduled_minutes = [step * i for i in range(n_tasks)]
    else:
        free_time = total_minutes - required_gap_space
        offsets = [random.randint(0, free_time) for _ in range(n_tasks)]
        offsets.sort()
        scheduled_minutes = [offsets[i] + i * min_gap for i in range(n_tasks)]

    for i, task_data in enumerate(tasks_pool):
        task_time = start_dt + datetime.timedelta(minutes=scheduled_minutes[i])
        daily_tasks.append({
            "task_type": task_data["task_type"],
            "item_id": task_data["item_id"],
            "scheduled_time": task_time,
            "status": "pending"
        })
        print(f"Scheduled {task_data['task_type']} ({task_data['item_id']}) at {task_time.strftime('%H:%M')}")


async def send_task(bot: Bot, dp, task: dict):
    task["status"] = "queued"
    task_queue.put_nowait(task)


async def _execute_send_task(bot: Bot, user_id: int, task: dict) -> bool:
    global last_sent_time

    if task["task_type"] == "word":
        word_entry = await database.get_word_by_id(task["item_id"])
        if not word_entry or word_entry.status != "learning":
            task["status"] = "failed"
            return True

        try:
            await handlers.send_word_review(bot, user_id, word_entry)
            task["status"] = "sent"
            last_sent_time = datetime.datetime.now()
            print(f"Sent word review task: {word_entry.word}")
            return True
        except Exception as e:
            print(f"Failed to send word review task ({word_entry.word}): {e}")
            return False

    elif task["task_type"] == "new_word":
        word_entry = await database.get_word_by_id(task["item_id"])
        if not word_entry or word_entry.status != "new":
            task["status"] = "failed"
            return True

        try:
            await handlers.send_word_intro(bot, user_id, word_entry)
            task["status"] = "sent"
            last_sent_time = datetime.datetime.now()
            print(f"Sent new word intro task: {word_entry.word}")
            return True
        except Exception as e:
            print(f"Failed to send new word intro task ({word_entry.word}): {e}")
            return False

    elif task["task_type"] == "tense":
        tense_name = task["item_id"]
        settings = await database.get_settings()
        fill_in_blank_percentage = settings.fill_in_blank_percentage
        task_type = "fill_in_the_blank" if random.randint(1, 100) <= fill_in_blank_percentage else "guess_the_tense"

        try:
            await handlers.send_tense_quiz(bot, user_id, tense_name, task_type)
            task["status"] = "sent"
            last_sent_time = datetime.datetime.now()
            print(f"Sent tense practice task ({tense_name})")
            return True
        except Exception as e:
            print(f"Failed to send tense task ({tense_name}): {e}")
            return False

    elif task["task_type"] == "tense_usage":
        tense_name = task["item_id"]
        settings = await database.get_settings()
        mode = (
            "name_to_desc"
            if random.randint(1, 100) <= settings.tense_usage_name_to_desc_pct
            else "desc_to_name"
        )
        try:
            await handlers.send_tense_usage_quiz(bot, user_id, tense_name, mode)
            task["status"] = "sent"
            last_sent_time = datetime.datetime.now()
            print(f"Sent tense usage quiz ({tense_name}, mode={mode})")
            return True
        except Exception as e:
            print(f"Failed to send tense usage quiz ({tense_name}): {e}")
            return False

    return False


async def queue_worker(bot: Bot):
    print("Queue worker started...")
    user_id = config.ADMIN_ID

    while True:
        task_data = await task_queue.get()
        try:
            await _execute_send_task(bot, user_id, task_data)
        except Exception as e:
            print(f"Error in queue_worker processing task: {e}")
        finally:
            task_queue.task_done()


async def scheduler_loop(bot: Bot, dp=None):
    global daily_tasks, last_schedule_date, last_reset_date, last_story_date

    print("Scheduler loop started...")

    asyncio.create_task(queue_worker(bot))

    try:
        await refill_new_words()
        startup_now = datetime.datetime.now(ZoneInfo("Europe/Kyiv"))
        startup_date = startup_now.date()
        if startup_now.time() >= datetime.time(8, 55) and last_schedule_date != startup_date and not daily_tasks:
            print("Bot started after 08:55 with empty schedule. Generating today's schedule immediately...")
            await generate_daily_schedule()
            last_schedule_date = startup_date
    except Exception as e:
        print(f"Error during startup refill/schedule: {e}")

    while True:
        try:
            now = datetime.datetime.now(ZoneInfo("Europe/Kyiv"))
            current_date = now.date()

            if now.time() >= datetime.time(3, 0) and last_reset_date != current_date:
                await clear_task_queue()
                last_reset_date = current_date

            if now.time() >= datetime.time(8, 55) and last_schedule_date != current_date:
                await generate_daily_schedule()
                last_schedule_date = current_date

            if now.time() >= datetime.time(config.STORY_HOUR, 0) and last_story_date != current_date:
                last_story_date = current_date
                try:
                    sent = await handlers.send_daily_story(bot, config.ADMIN_ID)
                    if sent:
                        print("Sent daily micro-story.")
                except Exception as e:
                    print(f"Failed to send daily micro-story: {e}")

            for task in daily_tasks:
                if task["status"] == "pending" and task["scheduled_time"] <= now:
                    task["status"] = "queued"
                    task_queue.put_nowait(task)
                    print(f"Task queued: {task['task_type']} ({task['item_id']})")

        except Exception as e:
            print(f"Error in scheduler_loop: {e}")

        await asyncio.sleep(5)
