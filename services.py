import os, json, re
from datetime import datetime, date, timedelta

VAGUE = ["modern", "simple", "beautiful", "attractive", "user-friendly", "quickly", "asap", "fast", "professional", "easy", "good", "nice", "best", "latest", "cheap", "high quality", "eye catching", "user friendly", "etc"]

from deep_translator import GoogleTranslator


import os
import requests
from deep_translator import GoogleTranslator


def translate_with_gemini(text):
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY not set")

    # 1. Tumhari key ke liye available model auto-detect karo
    models_resp = requests.get(
        f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}",
        timeout=10
    )
    models_resp.raise_for_status()
    models_data = models_resp.json().get("models", [])

    model_name = None
    skip_keywords = ("tts", "audio", "image", "embedding", "imagen", "veo", "whisper")
    for m in models_data:
        if "generateContent" in m.get("supportedGenerationMethods", []):
            name = m.get("name", "")
            low = name.lower()
            if any(k in low for k in skip_keywords):
                continue
            if "flash" in low:
                model_name = name
                break
            if not model_name:
                model_name = name

    if not model_name:
        raise ValueError("Is API key par koi bhi generateContent model available nahi hai")

    # 2. Us exact model se translate karo
    url = f"https://generativelanguage.googleapis.com/v1beta/{model_name}:generateContent?key={api_key}"
    payload = {
        "contents": [{
            "parts": [{
                "text": (
                    "Translate the following text (it may be in Marathi, Hindi, Hinglish, or English) "
                    "into clear, natural English. Return ONLY the English translation, nothing else.\n\n"
                    f"{text}"
                )
            }]
        }]
    }

    resp = requests.post(url, json=payload, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    return data["candidates"][0]["content"]["parts"][0]["text"].strip()


def translate_to_english(text):
    raw = (text or "").strip()

    if not raw:
        return "", "No description provided"

    # 1. Pehle MyMemory try karo
    try:
        response = requests.get(
            "https://api.mymemory.translated.net/get",
            params={"q": raw, "langpair": "mr|en", "mt": "1"},
            timeout=10
        )
        response.raise_for_status()
        data = response.json()
        if data.get("responseStatus") == 200:
            translated = data.get("responseData", {}).get("translatedText", "").strip()
            if translated:
                return translated, "Translated using MyMemory"
    except Exception as exc:
        print("MyMemory failed:", repr(exc))

    # 2. Phir Google Translator try karo
    try:
        translated = GoogleTranslator(source="auto", target="en").translate(raw)
        if translated:
            return translated.strip(), "Translated using Google Translator"
    except Exception as exc:
        print("Google Translator failed:", repr(exc))

    # 3. Last fallback: Gemini API (never IP-blocked on Render)
    try:
        translated = translate_with_gemini(raw)
        if translated:
            return translated, "Translated using Gemini AI"
    except Exception as exc:
        print("Gemini translation failed:", repr(exc))
        return raw, f"Translation failed (Gemini error): {exc}"

    return raw, "Translation failed: All translation services are currently rate-limited."



def validate_answer(question, answer):
    """Conservative relevance/shape validation for common question types."""
    q=question.lower(); a=answer.strip(); low=a.lower()
    if len(a)<2 or len(re.findall(r'[a-zA-Z0-9]',a))<2:
        return False, "Please provide a meaningful answer to this question."
    if re.fullmatch(r'(hi|hello|hey|hi bro|hello bro|ok|okay|yes|no|fine|good)[.! ]*',low):
        return False, "This answer does not provide the information requested. Please answer the question directly."
    if any(x in q for x in ["deadline", "due date", "delivery date", "expected delivery", "what date", "by when"]):
        # Date-specific questions must receive a real, valid date and never a date in the past.
        today = date.today()
        if re.search(r"\byesterday\b", low):
            return False, "That date is in the past. Please choose today or a future delivery date."
        if re.search(r"\btoday\b", low):
            return True, ""
        if re.search(r"\btomorrow\b", low):
            return True, ""
        parsed_date = None
        date_patterns = [
            (r"\b\d{4}-\d{1,2}-\d{1,2}\b", ["%Y-%m-%d"]),
            (r"\b\d{1,2}[/-]\d{1,2}[/-]\d{4}\b", ["%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y", "%m-%d-%Y"]),
            (r"\b\d{1,2}\s+(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s+\d{4})?\b", ["%d %B %Y", "%d %b %Y", "%d %B", "%d %b"]),
        ]
        for pattern, formats in date_patterns:
            match = re.search(pattern, low)
            if not match:
                continue
            raw_date = match.group(0)
            for fmt in formats:
                try:
                    parsed_date = datetime.strptime(raw_date.title(), fmt).date()
                    if "%Y" not in fmt:
                        parsed_date = parsed_date.replace(year=today.year)
                    break
                except ValueError:
                    continue
            if parsed_date:
                break
            return False, "Please enter a valid calendar date, such as 15/01/2027."
        if parsed_date:
            if parsed_date < today:
                return False, "That delivery date is in the past. Please choose today or a future date."
            return True, ""
        if re.search(r"\b(\d+\s*(?:day|days|week|weeks|month|months)|next week|within)\b", low):
            return True, ""
        return False, "Please provide a valid future delivery date (for example, 15/01/2027)."
    elif any(x in q for x in ["deadline", "time limit", "timeline", "how many days"]):
        if not re.search(r'\b(\d+\s*(day|days|week|weeks|month|months)|\d{1,2}[/-]\d{1,2}([/-]\d{2,4})?|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|tomorrow|next week|within)\b',low):
            return False, "Please include a clear duration or date (for example, 3 weeks or 15 January)."
    elif any(x in q for x in ["budget","cost","price","amount"]):
        if not re.search(r'(₹|rs\.?|inr|\$|\b\d+\b)',low):
            return False, "Please include a budget amount or range."
    elif any(x in q for x in ["who will use","target user","audience"]):
        if len(a.split())<2: return False, "Please describe the target users in a little more detail."
    elif any(x in q for x in ["what exactly","example","which features","what features","describe"]):
        if len(a.split())<3: return False, "Please add a little more detail so the requirement is clear."
    return True, ""

def analyze_request(text, project_type="Other"):
    """Translate the request, then analyze the English text with the existing rule-based analyzer."""
    translated, translation_status = translate_to_english(text)
    analysis_text = translated or text
    result = heuristic_analysis(analysis_text, project_type)
    result["translated_request"] = analysis_text
    result["original_request"] = text
    result["translation_status"] = translation_status
    result["score"] = completeness_score(result)
    result["mode"] = "Rule-based analysis + translation"
    return result

def heuristic_analysis(text, project_type):
    raw = text.strip()
    sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+|\n+', raw) if s.strip()]
    vague = []
    low = raw.lower()
    for term in VAGUE:
        for m in re.finditer(r'\b' + re.escape(term) + r'\b', low):
            phrase = raw[max(0,m.start()-45):min(len(raw),m.end()+45)].strip()
            vague.append({"term":term,"evidence":phrase,"explanation":"This word can mean different things; ask the client for a measurable definition."})
    confirmed = []
    patterns = [
        (r'\b(home|about|contact|services|portfolio|product|pricing)\s+page(s)?\b', "Page or section explicitly mentioned"),
        (r'\b(login|sign up|registration|booking|appointment|payment|checkout|search|dashboard|gallery|contact form)\b', "Feature explicitly mentioned"),
        (r'\b(android|ios|website|web application|mobile app|e-commerce|api)\b', "Platform or project type explicitly mentioned")
    ]
    for sent in sentences:
        if any(re.search(p, sent, re.I) for p,_ in patterns):
            confirmed.append({"item":sent,"evidence":sent})
    if project_type and project_type != "Other":
        confirmed.insert(0, {"item":f"Project type: {project_type}","evidence":f"Selected project type: {project_type}"})
    unclear = []
    for item in vague[:8]:
        unclear.append({"item":f"Meaning of '{item['term']}'","evidence":item["evidence"],"reason":item["explanation"],"question":f"What exactly do you mean by '{item['term']}'? Can you share an example or measurable expectation?"})
    missing = []
    checks = [
        ("Deadline", r'\b(by|before|deadline|due|within|days?|weeks?|months?|date)\b', "What is the expected delivery date?"),
        ("Budget", r'\b(budget|₹|rs\.?|inr|cost|price)\b', "What is your approximate budget or budget range?"),
        ("Target users", r'\b(customer|users?|audience|visitors?|students?|employees?)\b', "Who will use this product?"),
        ("Content responsibility", r'\b(content|copy|text|images?|photos?|logo)\b', "Who will provide the text, images and brand assets?"),
        ("Design references", r'\b(colou?r|design|theme|style|figma|reference)\b', "Do you have a design reference or preferred style?"),
        ("Acceptance criteria", r'\b(complete|finished|done|deliver|launch|deploy)\b', "How will you decide that the project is complete and acceptable?")
    ]
    for label, pattern, question in checks:
        if not re.search(pattern, low, re.I):
            missing.append({"item":label,"reason":"This detail was not found in the request.","question":question,"priority":"High" if label in ("Deadline","Acceptance criteria") else "Medium"})
    if not confirmed:
        confirmed = [{"item":"A project request has been provided","evidence":raw[:220]}]
    return {
        "translated_request": raw,
        "confirmed": confirmed,
        "unclear": unclear,
        "missing": missing,
        "vague_terms": vague,
        "contradictions": [],
        "risks": ["The request may need further clarification before a reliable estimate can be made."] if missing or unclear else [],
        "suggestions": ["Confirm scope, timeline and acceptance criteria with the client."],
        "score": 0
    }

def completeness_score(data):
    # Weighted score: count explicit and resolved information, not a fixed per-answer increment.
    weights = {"project_scope":20, "features":25, "deadline":15, "budget":10, "audience":10, "content":10, "acceptance":10}
    # For a lightweight MVP, use unresolved question count as a transparent proxy.
    unresolved = len(data.get("unclear", [])) + len(data.get("missing", []))
    total = sum(weights.values())
    penalty = min(total, unresolved * 8)
    return max(0, min(100, round((total-penalty))))
