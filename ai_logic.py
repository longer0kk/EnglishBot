import random
import json
import google.generativeai as genai
import config

genai.configure(api_key=config.GEMINI_API_KEY)


def _clean_json_text(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.split("\n")
        if lines[0].startswith("```"):
            lines = lines[1:]
        cleaned = "\n".join(lines)
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3]
    return cleaned.strip()


def _shuffle_options(correct: str, distractors: list[str]) -> tuple[list[str], int]:
    correct_clean = correct.strip()
    seen = {correct_clean.lower()}
    unique_distractors = []
    for item in distractors:
        cleaned = str(item).strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            unique_distractors.append(cleaned)
        if len(unique_distractors) == 3:
            break

    options = [correct_clean] + unique_distractors
    random.shuffle(options)
    return options, options.index(correct_clean)


async def generate_word_details(word: str) -> dict:
    prompt = (
        f"You are a helpful translation assistant. Translate the English word or phrase '{word}' to Ukrainian "
        f"and provide a brief example sentence of how to use it in daily conversation.\n"
        f"Format your output as a raw JSON object with exactly two keys:\n"
        f"\"translation\": concise translation in Ukrainian without parentheses or emojis\n"
        f"\"description\": the example sentence in English with Ukrainian translation.\n\n"
        f"Provide ONLY the raw JSON object, without any markdown code block formatting."
    )

    try:
        model = genai.GenerativeModel(config.GEMINI_MODEL)
        response = await model.generate_content_async(
            prompt,
            generation_config={"response_mime_type": "application/json"}
        )
        data = json.loads(_clean_json_text(response.text), strict=False)
        return {
            "translation": str(data.get("translation", "")).strip(),
            "description": str(data.get("description", "")).strip()
        }
    except Exception as e:
        print(f"Error calling Gemini in generate_word_details: {e}")
        raise


async def generate_new_b1_words(existing_words: list[str], count: int = 5) -> list[dict]:
    existing_set = {w.strip().lower() for w in existing_words}
    recent_existing = existing_words[-300:]
    existing_str = ", ".join(recent_existing) if recent_existing else "none"

    prompt = (
        f"You are an English vocabulary coach. Generate exactly {count} unique, high-frequency, practical English words "
        f"or phrasal verbs at B1-B2 level (Intermediate / Upper-Intermediate) commonly used in everyday conversation, "
        f"podcasts, movies, and modern workplace communication.\n\n"
        f"STRICT RULES:\n"
        f"1. FORBID archaic words, rare C2 literary vocabulary, and narrow medical or legal jargon.\n"
        f"2. NEVER repeat or include any word from this existing list: [{existing_str}].\n"
        f"3. Keep 'translation' concise in Ukrainian with NO parentheses and NO emojis.\n"
        f"4. 'description' must be one natural example sentence in English followed by its Ukrainian translation.\n\n"
        f"Return ONLY a raw JSON array of objects with keys \"word\", \"translation\", and \"description\", "
        f"with no markdown code blocks."
    )

    try:
        model = genai.GenerativeModel(config.GEMINI_MODEL)
        response = await model.generate_content_async(
            prompt,
            generation_config={"response_mime_type": "application/json"}
        )
        data = json.loads(_clean_json_text(response.text), strict=False)
        if not isinstance(data, list):
            return []
        result = []
        seen = set(existing_set)
        for item in data:
            if not isinstance(item, dict):
                continue
            w = str(item.get("word", "")).strip().lower()
            t = str(item.get("translation", "")).strip()
            d = str(item.get("description", "")).strip()
            if w and t and d and w not in seen:
                seen.add(w)
                result.append({"word": w, "translation": t, "description": d})
        return result[:count]
    except Exception as e:
        print(f"Error calling Gemini in generate_new_b1_words: {e}")
        return []


async def generate_word_quiz_options(word: str, correct_translation: str) -> dict:
    prompt = (
        f"You are creating a multiple-choice vocabulary quiz for Ukrainian learners of English.\n"
        f"English word: \"{word}\"\n"
        f"Correct Ukrainian translation: \"{correct_translation}\"\n\n"
        f"Generate exactly 3 plausible, distinct WRONG Ukrainian translations (distractors) that:\n"
        f"1. Match the same part of speech as \"{correct_translation}\".\n"
        f"2. Do NOT overlap in meaning and are NOT synonyms of \"{correct_translation}\".\n"
        f"3. Are short, natural Ukrainian translations with NO parentheses and NO emojis.\n\n"
        f"Return ONLY a raw JSON object with key \"distractors\" containing an array of 3 strings. "
        f"No markdown formatting."
    )

    try:
        model = genai.GenerativeModel(config.GEMINI_MODEL)
        response = await model.generate_content_async(
            prompt,
            generation_config={"response_mime_type": "application/json"}
        )
        data = json.loads(_clean_json_text(response.text), strict=False)
        distractors = data.get("distractors", [])
        if not isinstance(distractors, list):
            distractors = []
        options, correct_index = _shuffle_options(correct_translation, distractors)
        return {"options": options, "correct_index": correct_index}
    except Exception as e:
        print(f"Error calling Gemini in generate_word_quiz_options: {e}")
        raise


async def generate_tense_task(tense_name: str, task_type: str) -> dict:
    characters = [
        "a clumsy spy",
        "a lazy astronaut",
        "an overly dramatic chef",
        "a time-traveling historian",
        "a grumpy wizard",
        "a retired superhero",
        "a paranoid detective"
    ]
    settings = [
        "on a spaceship",
        "in a medieval village",
        "during a zombie apocalypse",
        "at a bizarre cooking competition",
        "in a secret underground lab",
        "at a magical academy"
    ]

    selected_character = random.choice(characters)
    selected_setting = random.choice(settings)

    if task_type == "fill_in_the_blank":
        task_instructions = (
            f"1. Generate a sentence with a blank marked as \"___\" and the base verb in brackets, "
            f"e.g. \"The clumsy spy ___ (to drop) his secret files yesterday.\"\n"
            f"2. \"correct_answer\" must be ONLY the correct verb form (e.g. \"dropped\"), with no parentheses or emojis.\n"
            f"3. \"distractors\" must be an array of exactly 3 plausible WRONG verb tense forms of the same verb, "
            f"with no parentheses or emojis."
        )
    else:
        task_instructions = (
            f"1. Generate a complete sentence clearly demonstrating \"{tense_name}\".\n"
            f"2. \"correct_answer\" must be exactly \"{tense_name}\".\n"
            f"3. \"distractors\" must be an array of exactly 3 OTHER plausible English tense names from the 12 standard English tenses."
        )

    prompt = (
        f"You are an English grammar teacher. Generate a multiple-choice practice task for the tense: '{tense_name}'.\n"
        f"The task type MUST be exactly '{task_type}'.\n\n"
        f"Write the sentence about '{selected_character}' who is '{selected_setting}'. You MUST strictly follow this topic. "
        f"DO NOT use generic names like Sarah or John.\n\n"
        f"The English level MUST be B2 (Upper-Intermediate). Use clear, practical, everyday B2 vocabulary. "
        f"DO NOT use C1/C2 words, obscure idioms, or complex literary language.\n\n"
        f"Task rules:\n{task_instructions}\n"
        f"4. The \"sentence\" field MUST be plain text ONLY: DO NOT include any HTML tags (like <b>, <i>, <u>) or markdown asterisks (like ** or *) inside \"sentence\".\n\n"
        f"Explanation rules for \"explanation\":\n"
        f"1. Write 1-2 short sentences in natural Ukrainian explaining specifically why \"{tense_name}\" fits THIS sentence context and its time markers. Do NOT repeat the general grammar formula.\n"
        f"2. Address the user using masculine gender if needed (e.g., 'ти бачиш', NEVER 'зробив(-ла)').\n"
        f"3. DO NOT use any markdown formatting (no asterisks ** or underscores _). Use HTML <b>...</b> tags for emphasis.\n"
        f"4. DO NOT use any greetings.\n\n"
        f"Return ONLY a raw JSON object with keys \"task_type\", \"sentence\", \"correct_answer\", \"distractors\", and \"explanation\". No markdown formatting."
    )

    try:
        model = genai.GenerativeModel(config.GEMINI_MODEL)
        response = await model.generate_content_async(
            prompt,
            generation_config={"response_mime_type": "application/json"}
        )
        data = json.loads(_clean_json_text(response.text), strict=False)

        sentence = str(data.get("sentence", "")).strip()
        correct_answer = str(data.get("correct_answer", "")).strip()
        distractors = data.get("distractors", [])
        if not isinstance(distractors, list):
            distractors = []
        explanation = str(data.get("explanation", "")).strip()

        options, correct_index = _shuffle_options(correct_answer, distractors)
        return {
            "task_type": task_type,
            "sentence": sentence,
            "options": options,
            "correct_index": correct_index,
            "correct_answer": correct_answer,
            "explanation": explanation
        }
    except Exception as e:
        print(f"Error calling Gemini in generate_tense_task: {e}")
        raise


async def generate_daily_story(words: list) -> dict:
    topics = [
        "software engineering and IT culture",
        "futuristic technology",
        "everyday life mishaps",
        "psychology and human behavior",
        "sci-fi",
        "dark humor"
    ]
    selected_topic = random.choice(topics)
    words_prompt = ", ".join([f"\"{w.word}\" ({w.translation})" for w in words])

    prompt = (
        f"You are a creative English writer for B1-B2 learners.\n"
        f"Write a short, engaging 3-4 sentence micro-story in natural B1-B2 English about the topic: '{selected_topic}'.\n\n"
        f"STRICT RULES:\n"
        f"1. Incorporate ALL of these target words naturally: {words_prompt}.\n"
        f"2. Wrap EVERY target word (in whatever grammatical form you use it) in HTML bold tags like <b>word</b>.\n"
        f"3. STRICTLY EXCLUDE any cybersecurity, hacking, malware, or infosec themes.\n"
        f"4. DO NOT use any markdown formatting (no asterisks ** or underscores _). Use ONLY HTML <b>...</b> tags.\n"
        f"5. Provide a natural, accurate full Ukrainian translation of the story.\n\n"
        f"Return ONLY a raw JSON object with two keys: \"story\" and \"translation\". No markdown code blocks."
    )

    try:
        model = genai.GenerativeModel(config.GEMINI_MODEL)
        response = await model.generate_content_async(
            prompt,
            generation_config={"response_mime_type": "application/json"}
        )
        data = json.loads(_clean_json_text(response.text), strict=False)
        return {
            "story": str(data.get("story", "")).strip(),
            "translation": str(data.get("translation", "")).strip()
        }
    except Exception as e:
        print(f"Error calling Gemini in generate_daily_story: {e}")
        return {"story": "", "translation": ""}


async def generate_tense_usage_quiz(
    tense_name: str,
    tense_description: str,
    all_rules: list[dict],
    mode: str
) -> dict:
    other_rules = [r for r in all_rules if r["tense_name"] != tense_name]
    rules_context = "\n".join(
        [f"- {r['tense_name']}: {r['description']}" for r in other_rules]
    )

    if mode == "name_to_desc":
        prompt = (
            f"You are an English grammar teacher creating a multiple-choice quiz in Ukrainian.\n"
            f"Target tense: \"{tense_name}\"\n"
            f"Target tense rule: \"{tense_description}\"\n\n"
            f"Other tenses for reference:\n{rules_context}\n\n"
            f"Task:\n"
            f"1. \"question\": Write a short question in Ukrainian asking what \"{tense_name}\" is used for. Plain text only, no HTML tags, no markdown.\n"
            f"2. \"correct_answer\": Write a concise Ukrainian usage description for \"{tense_name}\" based on its rule. MUST be under 55 characters, NO parentheses, NO emojis.\n"
            f"3. \"distractors\": Array of 3 distinct, concise Ukrainian usage descriptions for 3 OTHER tenses. Each MUST be under 55 characters, NO parentheses, NO emojis, and clearly different from the correct answer.\n"
            f"4. \"explanation\": 1-2 short sentences in Ukrainian explaining why this usage belongs to <b>{tense_name}</b>. Use HTML <b>...</b> tags only, no markdown asterisks, no greetings, masculine gender if addressing user.\n\n"
            f"Return ONLY a raw JSON object with keys \"question\", \"correct_answer\", \"distractors\", \"explanation\". No markdown code blocks."
        )
    else:
        other_names = [r["tense_name"] for r in other_rules]
        prompt = (
            f"You are an English grammar teacher creating a multiple-choice quiz in Ukrainian.\n"
            f"Target tense: \"{tense_name}\"\n"
            f"Target tense rule: \"{tense_description}\"\n"
            f"Other available tense names: {json.dumps(other_names)}\n\n"
            f"Task:\n"
            f"1. \"question\": Describe a clear, natural Ukrainian usage situation or rule for \"{tense_name}\" based on its rule WITHOUT mentioning the name \"{tense_name}\" or any English tense name. Plain text only, no HTML tags, no markdown.\n"
            f"2. \"correct_answer\": Must be exactly \"{tense_name}\".\n"
            f"3. \"distractors\": Array of exactly 3 OTHER tense names from the available tense names list.\n"
            f"4. \"explanation\": 1-2 short sentences in Ukrainian explaining why this situation uses <b>{tense_name}</b>. Use HTML <b>...</b> tags only, no markdown asterisks, no greetings, masculine gender if addressing user.\n\n"
            f"Return ONLY a raw JSON object with keys \"question\", \"correct_answer\", \"distractors\", \"explanation\". No markdown code blocks."
        )

    try:
        model = genai.GenerativeModel(config.GEMINI_MODEL)
        response = await model.generate_content_async(
            prompt,
            generation_config={"response_mime_type": "application/json"}
        )
        data = json.loads(_clean_json_text(response.text), strict=False)

        question = str(data.get("question", "")).strip()
        correct_answer = str(data.get("correct_answer", "")).strip()
        distractors = data.get("distractors", [])
        if not isinstance(distractors, list):
            distractors = []
        explanation = str(data.get("explanation", "")).strip()

        options, correct_index = _shuffle_options(correct_answer, distractors)
        return {
            "mode": mode,
            "question": question,
            "options": options,
            "correct_index": correct_index,
            "correct_answer": correct_answer,
            "explanation": explanation
        }
    except Exception as e:
        print(f"Error calling Gemini in generate_tense_usage_quiz: {e}")
        raise
