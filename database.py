import datetime
import json
from zoneinfo import ZoneInfo
from sqlalchemy import String, Integer, DateTime, select, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
import config

engine = create_async_engine(config.DATABASE_URL, echo=False)
async_session = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class Word(Base):
    __tablename__ = "words"

    id: Mapped[int] = mapped_column(primary_key=True)
    word: Mapped[str] = mapped_column(String, unique=True, index=True)
    translation: Mapped[str] = mapped_column(String)
    description: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default="new")
    interval_stage: Mapped[int] = mapped_column(Integer, default=0)
    next_review_datetime: Mapped[datetime.datetime] = mapped_column(DateTime)


class TenseRule(Base):
    __tablename__ = "tense_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    tense_name: Mapped[str] = mapped_column(String, unique=True)
    description: Mapped[str] = mapped_column(String)
    structure_formula: Mapped[str] = mapped_column(String)


class BotSettings(Base):
    __tablename__ = "bot_settings"

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    words_per_day: Mapped[int] = mapped_column(Integer, default=config.WORDS_PER_DAY)
    new_words_per_day: Mapped[int] = mapped_column(Integer, default=config.NEW_WORDS_PER_DAY)
    tenses_per_day: Mapped[int] = mapped_column(Integer, default=config.TENSES_PER_DAY)
    fill_in_blank_percentage: Mapped[int] = mapped_column(Integer, default=80)
    tense_weights: Mapped[str] = mapped_column(String)
    min_gap_minutes: Mapped[int] = mapped_column(Integer, default=config.MIN_GAP_MINUTES)
    active_start_hour: Mapped[int] = mapped_column(Integer, default=config.ACTIVE_HOURS[0])
    active_end_hour: Mapped[int] = mapped_column(Integer, default=config.ACTIVE_HOURS[1])
    tense_usage_enabled: Mapped[int] = mapped_column(Integer, default=0)
    tense_usage_per_day: Mapped[int] = mapped_column(Integer, default=config.TENSE_USAGE_PER_DAY)
    tense_usage_name_to_desc_pct: Mapped[int] = mapped_column(Integer, default=config.TENSE_USAGE_NAME_TO_DESC_PCT)


async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    migrations = [
        f"ALTER TABLE bot_settings ADD COLUMN active_start_hour INTEGER DEFAULT {config.ACTIVE_HOURS[0]}",
        f"ALTER TABLE bot_settings ADD COLUMN active_end_hour INTEGER DEFAULT {config.ACTIVE_HOURS[1]}",
        "ALTER TABLE bot_settings ADD COLUMN tense_usage_enabled INTEGER DEFAULT 0",
        f"ALTER TABLE bot_settings ADD COLUMN tense_usage_per_day INTEGER DEFAULT {config.TENSE_USAGE_PER_DAY}",
        f"ALTER TABLE bot_settings ADD COLUMN tense_usage_name_to_desc_pct INTEGER DEFAULT {config.TENSE_USAGE_NAME_TO_DESC_PCT}",
    ]
    for stmt in migrations:
        try:
            async with engine.begin() as conn:
                await conn.execute(text(stmt))
        except Exception:
            pass

    async with async_session() as session:
        result = await session.execute(select(TenseRule))
        existing_rules = result.scalars().all()
        if not existing_rules:
            default_rules = [
                TenseRule(
                    tense_name="Present Simple",
                    description="Регулярні дії, звички, факти та постійні стани.",
                    structure_formula="S + V / V-s"
                ),
                TenseRule(
                    tense_name="Present Continuous",
                    description="Дії, що відбуваються прямо зараз, або тимчасові ситуації.",
                    structure_formula="S + am/is/are + V-ing"
                ),
                TenseRule(
                    tense_name="Present Perfect",
                    description="Минулі дії з результатом у теперішньому або досвід без точного часу.",
                    structure_formula="S + have/has + V3"
                ),
                TenseRule(
                    tense_name="Present Perfect Continuous",
                    description="Дії, що почалися в минулому і тривають досі або щойно завершилися з видимим результатом.",
                    structure_formula="S + have/has + been + V-ing"
                ),
                TenseRule(
                    tense_name="Past Simple",
                    description="Завершені дії у конкретний момент або період у минулому.",
                    structure_formula="S + V2 / V-ed"
                ),
                TenseRule(
                    tense_name="Past Continuous",
                    description="Тривалі дії у певний момент минулого або дії, перервані іншою подією.",
                    structure_formula="S + was/were + V-ing"
                ),
                TenseRule(
                    tense_name="Past Perfect",
                    description="Дія, яка завершилася раніше за іншу подію в минулому.",
                    structure_formula="S + had + V3"
                ),
                TenseRule(
                    tense_name="Past Perfect Continuous",
                    description="Тривала дія, що відбувалася до певного моменту чи іншої події в минулому.",
                    structure_formula="S + had + been + V-ing"
                ),
                TenseRule(
                    tense_name="Future Simple",
                    description="Спонтанні рішення, обіцянки, пропозиції та прогнози на майбутнє.",
                    structure_formula="S + will + V"
                ),
                TenseRule(
                    tense_name="Future Continuous",
                    description="Дія, що буде в процесі у конкретний момент у майбутньому.",
                    structure_formula="S + will + be + V-ing"
                ),
                TenseRule(
                    tense_name="Future Perfect",
                    description="Дія, яка вже завершиться до певного моменту в майбутньому.",
                    structure_formula="S + will + have + V3"
                ),
                TenseRule(
                    tense_name="Future Perfect Continuous",
                    description="Тривала дія, що продовжуватиметься до певної точки в майбутньому.",
                    structure_formula="S + will + have + been + V-ing"
                )
            ]
            session.add_all(default_rules)
            await session.commit()

    await get_settings()


async def add_word(word: str, translation: str, description: str, status: str = "new") -> Word:
    async with async_session() as session:
        clean_word = word.strip().lower()

        result = await session.execute(select(Word).where(Word.word == clean_word))
        existing_word = result.scalar_one_or_none()
        if existing_word:
            return existing_word

        now = datetime.datetime.now(ZoneInfo("Europe/Kyiv")).replace(tzinfo=None)
        if status == "new":
            next_review = now
        else:
            next_review = now + datetime.timedelta(days=1)

        new_word = Word(
            word=clean_word,
            translation=translation.strip(),
            description=description.strip(),
            status=status,
            interval_stage=0,
            next_review_datetime=next_review
        )
        session.add(new_word)
        await session.commit()
        await session.refresh(new_word)
        return new_word


async def get_word_by_word(word: str) -> Word | None:
    async with async_session() as session:
        clean_word = word.strip().lower()
        result = await session.execute(select(Word).where(Word.word == clean_word))
        return result.scalar_one_or_none()


async def get_word_by_id(word_id: int) -> Word | None:
    async with async_session() as session:
        result = await session.execute(select(Word).where(Word.id == word_id))
        return result.scalar_one_or_none()


async def get_new_words(limit: int) -> list[Word]:
    async with async_session() as session:
        result = await session.execute(
            select(Word)
            .where(Word.status == "new")
            .order_by(Word.id.asc())
            .limit(limit)
        )
        return list(result.scalars().all())


async def count_new_words() -> int:
    async with async_session() as session:
        result = await session.execute(
            select(func.count()).select_from(Word).where(Word.status == "new")
        )
        return int(result.scalar_one() or 0)


async def activate_new_word(word_id: int, learn: bool) -> Word | None:
    async with async_session() as session:
        result = await session.execute(select(Word).where(Word.id == word_id))
        word_entry = result.scalar_one_or_none()
        if not word_entry:
            return None

        if learn:
            word_entry.status = "learning"
            word_entry.interval_stage = 0
            word_entry.next_review_datetime = datetime.datetime.now(ZoneInfo("Europe/Kyiv")).replace(tzinfo=None) + datetime.timedelta(hours=6)
        else:
            word_entry.status = "ignored"

        await session.commit()
        await session.refresh(word_entry)
        return word_entry


async def get_due_words(limit: int) -> list[Word]:
    async with async_session() as session:
        now = datetime.datetime.now(ZoneInfo("Europe/Kyiv")).replace(tzinfo=None)
        result = await session.execute(
            select(Word)
            .where(Word.status == "learning", Word.next_review_datetime <= now)
            .order_by(Word.next_review_datetime.asc())
            .limit(limit)
        )
        return list(result.scalars().all())


async def update_word_review(word_id: int, correct: bool) -> Word | None:
    async with async_session() as session:
        result = await session.execute(select(Word).where(Word.id == word_id))
        word_entry = result.scalar_one_or_none()
        if not word_entry:
            return None

        now = datetime.datetime.now(ZoneInfo("Europe/Kyiv")).replace(tzinfo=None)
        if correct:
            word_entry.interval_stage += 1
            if word_entry.interval_stage > max(config.SRS_INTERVALS.keys()):
                word_entry.status = "mastered"
            days_delay = config.SRS_INTERVALS.get(word_entry.interval_stage, 120)
            word_entry.next_review_datetime = now + datetime.timedelta(days=days_delay)
        else:
            word_entry.interval_stage = max(0, word_entry.interval_stage - 1)
            word_entry.next_review_datetime = now + datetime.timedelta(hours=4)

        await session.commit()
        await session.refresh(word_entry)
        return word_entry


async def get_learning_words_sample(limit: int = 4) -> list[Word]:
    async with async_session() as session:
        result = await session.execute(
            select(Word)
            .where(Word.status == "learning")
            .order_by(func.random())
            .limit(limit)
        )
        return list(result.scalars().all())


async def get_all_existing_words_list() -> list[str]:
    async with async_session() as session:
        result = await session.execute(select(Word.word))
        return list(result.scalars().all())


async def get_tense_rule(tense_name: str) -> TenseRule | None:
    async with async_session() as session:
        result = await session.execute(select(TenseRule).where(TenseRule.tense_name == tense_name))
        return result.scalar_one_or_none()


async def get_all_tense_rules() -> list[TenseRule]:
    async with async_session() as session:
        result = await session.execute(select(TenseRule))
        return list(result.scalars().all())


async def get_db_stats() -> dict:
    async with async_session() as session:
        result = await session.execute(select(Word))
        words = result.scalars().all()
        total_words = len(words)

        now = datetime.datetime.now(ZoneInfo("Europe/Kyiv")).replace(tzinfo=None)
        new_words = 0
        learning_words = 0
        mastered_words = 0
        ignored_words = 0
        due_words = 0
        stages = {}

        for w in words:
            if w.status == "new":
                new_words += 1
            elif w.status == "learning":
                learning_words += 1
                if w.next_review_datetime <= now:
                    due_words += 1
                stages[w.interval_stage] = stages.get(w.interval_stage, 0) + 1
            elif w.status == "mastered":
                mastered_words += 1
            elif w.status == "ignored":
                ignored_words += 1

        return {
            "total_words": total_words,
            "new_words": new_words,
            "learning_words": learning_words,
            "mastered_words": mastered_words,
            "ignored_words": ignored_words,
            "due_words": due_words,
            "stages": stages
        }


async def get_settings() -> BotSettings:
    async with async_session() as session:
        result = await session.execute(select(BotSettings).where(BotSettings.id == 1))
        settings = result.scalar_one_or_none()
        if not settings:
            settings = BotSettings(
                id=1,
                words_per_day=config.WORDS_PER_DAY,
                new_words_per_day=config.NEW_WORDS_PER_DAY,
                tenses_per_day=config.TENSES_PER_DAY,
                fill_in_blank_percentage=80,
                tense_weights=json.dumps(config.TENSE_WEIGHTS),
                min_gap_minutes=config.MIN_GAP_MINUTES,
                active_start_hour=config.ACTIVE_HOURS[0],
                active_end_hour=config.ACTIVE_HOURS[1],
                tense_usage_enabled=1 if config.TENSE_USAGE_ENABLED else 0,
                tense_usage_per_day=config.TENSE_USAGE_PER_DAY,
                tense_usage_name_to_desc_pct=config.TENSE_USAGE_NAME_TO_DESC_PCT
            )
            session.add(settings)
            await session.commit()
            await session.refresh(settings)
        return settings


async def update_settings(
    words_per_day: int = None,
    new_words_per_day: int = None,
    tenses_per_day: int = None,
    fill_in_blank_percentage: int = None,
    tense_weights: dict = None,
    min_gap_minutes: int = None,
    active_start_hour: int = None,
    active_end_hour: int = None,
    tense_usage_enabled: int = None,
    tense_usage_per_day: int = None,
    tense_usage_name_to_desc_pct: int = None
):
    async with async_session() as session:
        result = await session.execute(select(BotSettings).where(BotSettings.id == 1))
        settings = result.scalar_one_or_none()
        if not settings:
            settings = BotSettings(
                id=1,
                words_per_day=words_per_day if words_per_day is not None else config.WORDS_PER_DAY,
                new_words_per_day=new_words_per_day if new_words_per_day is not None else config.NEW_WORDS_PER_DAY,
                tenses_per_day=tenses_per_day if tenses_per_day is not None else config.TENSES_PER_DAY,
                fill_in_blank_percentage=fill_in_blank_percentage if fill_in_blank_percentage is not None else 80,
                tense_weights=json.dumps(tense_weights) if tense_weights is not None else json.dumps(config.TENSE_WEIGHTS),
                min_gap_minutes=min_gap_minutes if min_gap_minutes is not None else config.MIN_GAP_MINUTES,
                active_start_hour=active_start_hour if active_start_hour is not None else config.ACTIVE_HOURS[0],
                active_end_hour=active_end_hour if active_end_hour is not None else config.ACTIVE_HOURS[1],
                tense_usage_enabled=tense_usage_enabled if tense_usage_enabled is not None else (1 if config.TENSE_USAGE_ENABLED else 0),
                tense_usage_per_day=tense_usage_per_day if tense_usage_per_day is not None else config.TENSE_USAGE_PER_DAY,
                tense_usage_name_to_desc_pct=tense_usage_name_to_desc_pct if tense_usage_name_to_desc_pct is not None else config.TENSE_USAGE_NAME_TO_DESC_PCT
            )
            session.add(settings)
        else:
            if words_per_day is not None:
                settings.words_per_day = words_per_day
            if new_words_per_day is not None:
                settings.new_words_per_day = new_words_per_day
            if tenses_per_day is not None:
                settings.tenses_per_day = tenses_per_day
            if fill_in_blank_percentage is not None:
                settings.fill_in_blank_percentage = fill_in_blank_percentage
            if tense_weights is not None:
                settings.tense_weights = json.dumps(tense_weights)
            if min_gap_minutes is not None:
                settings.min_gap_minutes = min_gap_minutes
            if active_start_hour is not None:
                settings.active_start_hour = active_start_hour
            if active_end_hour is not None:
                settings.active_end_hour = active_end_hour
            if tense_usage_enabled is not None:
                settings.tense_usage_enabled = tense_usage_enabled
            if tense_usage_per_day is not None:
                settings.tense_usage_per_day = tense_usage_per_day
            if tense_usage_name_to_desc_pct is not None:
                settings.tense_usage_name_to_desc_pct = tense_usage_name_to_desc_pct
        await session.commit()


async def delete_word(word_text: str) -> bool:
    async with async_session() as session:
        clean_word = word_text.strip().lower()
        result = await session.execute(select(Word).where(Word.word == clean_word))
        word_entry = result.scalar_one_or_none()
        if not word_entry:
            return False
        await session.delete(word_entry)
        await session.commit()
        return True
