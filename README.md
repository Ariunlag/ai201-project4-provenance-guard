# Provenance Guard

Provenance Guard is a Flask backend for checking whether text looks more human-written or AI-generated. It uses two signals, turns them into a single confidence score, shows a plain-language label, keeps an audit log, and lets creators appeal a result.

## What the API Does

1. A creator sends text through `POST /submit`.
2. The API runs Groq LLM detection and stylometric analysis.
3. Both scores are combined into one final confidence score.
4. The API returns an attribution result and a plain-language transparency label.
5. The decision is stored in the in-memory audit log.
6. If needed, the creator can file an appeal through `POST /appeal`.

## API Endpoints

### `GET /`

Returns:

```json
{
  "message": "Provenance Guard API is running"
}
```

### `POST /submit`

Request body:

```json
{
  "text": "I went to the store yesterday and bought some coffee.",
  "creator_id": "ari"
}
```

Response body:

```json
{
  "content_id": "example-id",
  "creator_id": "ari",
  "attribution": "likely_human",
  "confidence": 0.31,
  "llm_score": 0.1,
  "stylometric_score": 0.62,
  "label": "This content is likely human-written. Our system found strong indicators of original human authorship."
}
```

### `GET /log`

Returns all structured audit entries currently stored in memory.

### `POST /appeal`

Request body:

```json
{
  "content_id": "example-id",
  "creator_reasoning": "I wrote this myself from personal experience."
}
```

Response body:

```json
{
  "message": "Appeal submitted successfully.",
  "content_id": "example-id",
  "status": "under_review"
}
```

## Detection Signals

### Signal 1: Groq LLM Detection

Model used: `llama-3.3-70b-versatile`

What it looks for:
- Semantic coherence
- Generic or repetitive phrasing
- Predictable tone and structure

What it can miss:
- Polished human writing can look AI-like
- Very short text may not give enough context for a confident call

### Signal 2: Stylometric Analysis

What it measures:
- Sentence length variance
- Type-token ratio
- Punctuation density

What it can miss:
- Poetry, formal essays, and short content can produce misleading statistics
- A human can intentionally imitate AI-like writing patterns

## Confidence Scoring

The final score uses this formula:

```text
final_score = (llm_score * 0.6) + (stylometric_score * 0.4)
```

Thresholds:

```text
0.80 - 1.00 -> likely_ai
0.40 - 0.79 -> uncertain
0.00 - 0.39 -> likely_human
```

Why the weighting works:
- The LLM score is better at reading overall style and meaning
- The stylometric score adds a separate check based on text structure
- The uncertain band keeps the system from sounding too sure when the signals disagree

## Transparency Labels

These are the exact label strings used by the API:

| Attribution | Exact text |
| --- | --- |
| `likely_ai` | "This content is likely AI-generated. Our system detected strong indicators of automated text generation." |
| `likely_human` | "This content is likely human-written. Our system found strong indicators of original human authorship." |
| `uncertain` | "This content could not be classified with high confidence. Some characteristics match both AI and human writing." |

## Example Outputs

### High-confidence AI example

```json
{
  "content_id": "01",
  "creator_id": "user123",
  "attribution": "likely_ai",
  "confidence": 0.89,
  "llm_score": 0.93,
  "stylometric_score": 0.83,
  "label": "This content is likely AI-generated. Our system detected strong indicators of automated text generation."
}
```

### Low-confidence / uncertain example

```json
{
  "content_id": "02",
  "creator_id": "user456",
  "attribution": "uncertain",
  "confidence": 0.52,
  "llm_score": 0.48,
  "stylometric_score": 0.58,
  "label": "This content could not be classified with high confidence. Some characteristics match both AI and human writing."
}
```

### High-confidence human example

```json
{
  "content_id": "03",
  "creator_id": "user789",
  "attribution": "likely_human",
  "confidence": 0.27,
  "llm_score": 0.18,
  "stylometric_score": 0.40,
  "label": "This content is likely human-written. Our system found strong indicators of original human authorship."
}
```

## Appeals Workflow

Creators can contest a result if they believe the system made a mistake.

The appeal flow:
1. Submit `content_id` and `creator_reasoning`
2. Find the matching audit entry
3. Update its `status` to `under_review`
4. Attach the appeal reasoning
5. Keep the original classification visible for later review

Example appealed log entry:

```json
{
  "content_id": "01",
  "creator_id": "user123",
  "timestamp": "2026-06-28T00:00:00Z",
  "attribution": "likely_ai",
  "confidence": 0.89,
  "llm_score": 0.93,
  "stylometric_score": 0.83,
  "status": "under_review",
  "appeal_reasoning": "I wrote this myself and used a grammar tool only for spelling.",
  "appeal_timestamp": "2026-06-28T00:10:00Z"
}
```

## Rate Limiting

The `/submit` endpoint is limited to:

```text
10 requests per minute
100 requests per day
```

Reasoning:
- A normal creator is unlikely to submit more than 10 pieces of text in a minute
- The daily limit still allows normal use while helping prevent spam and automated abuse
- The limits are high enough for classroom testing and low enough to protect the service

Example rate-limit response:

```json
{
  "error": "Rate limit exceeded. Please try again later."
}
```

## Audit Log

The audit log is stored in memory as a list of JSON objects.

Each entry includes:
- `content_id`
- `creator_id`
- `timestamp`
- `attribution`
- `confidence`
- `llm_score`
- `stylometric_score`
- `status`
- `appeal_reasoning` when present

Example log with 3 entries and one appeal:

```json
[
  {
    "content_id": "01",
    "creator_id": "user123",
    "timestamp": "2026-06-28T00:00:00Z",
    "attribution": "likely_ai",
    "confidence": 0.89,
    "llm_score": 0.93,
    "stylometric_score": 0.83,
    "status": "under_review",
    "appeal_reasoning": "I wrote this myself and used a grammar tool only for spelling.",
    "appeal_timestamp": "2026-06-28T00:10:00Z"
  },
  {
    "content_id": "02",
    "creator_id": "user456",
    "timestamp": "2026-06-28T00:03:00Z",
    "attribution": "uncertain",
    "confidence": 0.52,
    "llm_score": 0.48,
    "stylometric_score": 0.58,
    "status": "classified"
  },
  {
    "content_id": "03",
    "creator_id": "user789",
    "timestamp": "2026-06-28T00:05:00Z",
    "attribution": "likely_human",
    "confidence": 0.27,
    "llm_score": 0.18,
    "stylometric_score": 0.40,
    "status": "classified"
  }
]
```

## Known Limitations

This system may misclassify formal academic writing as AI-generated. Academic writing often has uniform structure, polished tone, and predictable organization, which can resemble AI output in both the LLM signal and the stylometric signal.

It may also misclassify poetry. Poems often use short lines, repetition, and unusual punctuation, which can confuse sentence variance and punctuation density measurements.

Short submissions are another weak spot because the system may not have enough text to measure sentence patterns or vocabulary diversity reliably.

## Spec Reflection

The original plan was pretty simple, but the implementation ended up a little more careful. I added a fallback for the LLM JSON parsing so the API still returns something usable when the model response is messy, and I return the score plus the label together instead of splitting them apart.

I also kept storage in memory instead of adding a database. That made the project easier to finish and test, but it also means the audit log resets whenever the app restarts.

## AI Usage

I used AI to get the first version of the Flask route layout and helper functions. I told it to build a one-file backend with `/submit`, `/log`, and `/appeal`, then I went back and fixed the validation and fallback behavior so it matched the spec.

I also used AI for an early draft of the label text and score bands. I changed the wording afterward so it sounded more natural, made the uncertainty range easier to explain, and kept the labels readable for someone skimming the README.

## How to Run

Create and activate a virtual environment:

```powershell
python -m venv .venv
.venv\Scripts\activate
```

Install dependencies:

```powershell
pip install -r requirements.txt
```

Create a `.env` file:

```env
GROQ_API_KEY=your_key_here
```

Run the app:

```powershell
python app.py
```

Test the submit endpoint:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:5000/submit" -Method POST -ContentType "application/json" -Body '{"text":"I went to the store yesterday and bought some coffee.","creator_id":"ari"}'
```
