import json
import os
import re
import statistics
import uuid
from datetime import datetime, timezone

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from groq import Groq


# Load environment variables from .env so the Groq API key is available.
load_dotenv()


# Create the Flask app and in-memory audit storage.
app = Flask(__name__)
audit_log = []


# Configure rate limiting with in-memory storage for now.
limiter = Limiter(
    get_remote_address,
    app=app,
    storage_uri="memory://",
)


# Create the Groq client only when an API key is present.
groq_api_key = os.getenv("GROQ_API_KEY")
groq_client = Groq(api_key=groq_api_key) if groq_api_key else None


# -----------------------------
# Utility helpers
# -----------------------------


def utc_now_iso():
    """Return the current UTC time in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def clamp(value, minimum=0.0, maximum=1.0):
    """Keep a numeric value within a fixed range."""
    return max(minimum, min(maximum, value))


def json_error(message, status_code):
    """Return a consistent JSON error response."""
    return jsonify({"error": message}), status_code


def normalize_text(text):
    """Convert input into a trimmed string."""
    if text is None:
        return ""
    return str(text).strip()


def parse_json_response(text):
    """Extract JSON from a model response that may include code fences."""
    cleaned = text.strip()

    # Remove common markdown code fence wrappers if the model adds them.
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    return json.loads(cleaned)


def determine_attribution(score):
    """Map a confidence score to a human-friendly attribution label."""
    if score >= 0.80:
        return "likely_ai"
    if score >= 0.40:
        return "uncertain"
    return "likely_human"


def generate_label(attribution):
    """Return the transparency label text for the given attribution."""
    labels = {
        "likely_ai": (
            "This content is likely AI-generated. Our system detected strong indicators of automated text generation."
        ),
        "likely_human": (
            "This content is likely human-written. Our system found strong indicators of original human authorship."
        ),
        "uncertain": (
            "This content could not be classified with high confidence. Some characteristics match both AI and human writing."
        ),
    }
    return labels.get(attribution, labels["uncertain"])


def calculate_confidence(llm_score, stylometric_score):
    """Combine the two signal scores into one final confidence score."""
    return clamp((llm_score * 0.6) + (stylometric_score * 0.4))


def sentence_lengths(text):
    """Split text into sentences and measure the word count of each one."""
    parts = re.split(r"[.!?]+", text)
    lengths = []

    for part in parts:
        words = re.findall(r"\b[\w']+\b", part)
        if words:
            lengths.append(len(words))

    return lengths


def stylometric_analysis(text):
    """
    Estimate how AI-like the text looks using simple style features.

    Higher scores mean the text looks more machine-generated.
    """
    cleaned_text = normalize_text(text)
    if not cleaned_text:
        return {"score": 0.5}

    lengths = sentence_lengths(cleaned_text)
    tokens = re.findall(r"\b[\w']+\b", cleaned_text.lower())
    token_count = len(tokens)
    unique_count = len(set(tokens))
    punctuation_count = len(re.findall(r"[^\w\s]", cleaned_text))
    char_count = max(len(cleaned_text), 1)

    # Sentence length variance: AI text is often more uniform.
    if len(lengths) > 1:
        variance = statistics.pvariance(lengths)
    else:
        variance = 0.0

    average_sentence_length = sum(lengths) / len(lengths) if lengths else 0.0
    type_token_ratio = (unique_count / token_count) if token_count else 0.0
    punctuation_density = punctuation_count / char_count

    # Normalize each signal into a 0-1 range where 1.0 is more AI-like.
    uniform_sentence_score = clamp(1.0 - (variance / 50.0))
    long_sentence_score = clamp((average_sentence_length - 8.0) / 32.0)
    lower_ttr_score = clamp(1.0 - ((type_token_ratio - 0.20) / 0.80))
    lower_punctuation_score = clamp(1.0 - (punctuation_density / 0.12))

    score = (
        (uniform_sentence_score * 0.30)
        + (long_sentence_score * 0.30)
        + (lower_ttr_score * 0.25)
        + (lower_punctuation_score * 0.15)
    )

    return {"score": clamp(score)}


def analyze_with_llm(text):
    """
    Ask Groq's llama-3.3-70b-versatile model to classify the text.

    The model is instructed to return JSON. If parsing or the API call fails,
    we fall back to a neutral uncertain score.
    """
    fallback = {"score": 0.5, "attribution": "uncertain"}

    if not groq_client:
        return fallback

    prompt = f"""
You are an AI content attribution classifier.

Analyze the text and estimate whether it is AI-generated or human-written.
Return ONLY valid JSON using this structure:
{{
  "score": 0.0,
  "attribution": "likely_human"
}}

Rules:
- score must be between 0 and 1
- higher score means more likely AI-generated
- attribution must be one of: likely_ai, likely_human, uncertain

Text:
{text}
"""

    try:
        response = groq_client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
        )
        result_text = response.choices[0].message.content
        parsed = parse_json_response(result_text)

        score = clamp(float(parsed.get("score", 0.5)))
        attribution = parsed.get("attribution", "uncertain")

        if attribution not in {"likely_ai", "likely_human", "uncertain"}:
            attribution = determine_attribution(score)

        return {"score": score, "attribution": attribution}
    except (json.JSONDecodeError, ValueError, TypeError, AttributeError):
        return fallback
    except Exception:
        return fallback


def find_audit_entry(content_id):
    """Find an audit log entry by content_id."""
    for entry in audit_log:
        if entry.get("content_id") == content_id:
            return entry
    return None


def create_audit_entry(content_id, creator_id, attribution, confidence, llm_score, stylometric_score):
    """Build a single audit log record."""
    return {
        "content_id": content_id,
        "creator_id": creator_id,
        "timestamp": utc_now_iso(),
        "attribution": attribution,
        "confidence": confidence,
        "llm_score": llm_score,
        "stylometric_score": stylometric_score,
        "status": "classified",
    }


# -----------------------------
# Error handlers
# -----------------------------


@app.errorhandler(429)
def handle_rate_limit_error(_error):
    """Return rate limit errors as JSON."""
    return json_error("Rate limit exceeded. Please try again later.", 429)


@app.errorhandler(400)
def handle_bad_request(_error):
    """Return bad request errors as JSON."""
    return json_error("Bad request.", 400)


# -----------------------------
# Routes
# -----------------------------


@app.route("/")
def home():
    return jsonify({"message": "Provenance Guard API is running"})


@app.route("/submit", methods=["POST"])
@limiter.limit("10 per minute")
@limiter.limit("100 per day")
def submit():
    data = request.get_json(silent=True) or {}

    text = normalize_text(data.get("text"))
    creator_id = normalize_text(data.get("creator_id"))

    if not text or not creator_id:
        return json_error("Both 'text' and 'creator_id' are required.", 400)

    content_id = str(uuid.uuid4())

    llm_result = analyze_with_llm(text)
    stylometric_result = stylometric_analysis(text)
    llm_score = clamp(llm_result.get("score", 0.5))
    stylometric_score = clamp(stylometric_result.get("score", 0.5))
    confidence = calculate_confidence(llm_score, stylometric_score)
    attribution = determine_attribution(confidence)
    label = generate_label(attribution)

    audit_entry = create_audit_entry(
        content_id=content_id,
        creator_id=creator_id,
        attribution=attribution,
        confidence=confidence,
        llm_score=llm_score,
        stylometric_score=stylometric_score,
    )
    audit_log.append(audit_entry)

    return jsonify(
        {
            "content_id": content_id,
            "creator_id": creator_id,
            "attribution": attribution,
            "confidence": round(confidence, 2),
            "llm_score": round(llm_score, 2),
            "stylometric_score": round(stylometric_score, 2),
            "label": label,
        }
    )


@app.route("/log", methods=["GET"])
def get_log():
    """Return every audit entry stored in memory."""
    return jsonify(audit_log)


@app.route("/appeal", methods=["POST"])
def appeal():
    data = request.get_json(silent=True) or {}

    content_id = normalize_text(data.get("content_id"))
    creator_reasoning = normalize_text(data.get("creator_reasoning"))

    if not content_id or not creator_reasoning:
        return json_error("Both 'content_id' and 'creator_reasoning' are required.", 400)

    entry = find_audit_entry(content_id)
    if not entry:
        return json_error("Content not found.", 404)

    entry["status"] = "under_review"
    entry["appeal_reasoning"] = creator_reasoning
    entry["appeal_timestamp"] = utc_now_iso()

    return jsonify(
        {
            "message": "Appeal submitted successfully.",
            "content_id": content_id,
            "status": "under_review",
        }
    )


# -----------------------------
# App entry point
# -----------------------------


if __name__ == "__main__":
    app.run(debug=True)
