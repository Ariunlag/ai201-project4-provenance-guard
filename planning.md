# Provenance Guard Planning

## System Overview

Provenance Guard is a backend for checking whether text seems human-written or AI-generated. It uses more than one signal, merges them into a confidence score, shows a transparency label, and gives creators a way to appeal a result.

## Detection Signals

### Signal 1: Groq LLM Classification

This signal uses Groq with `llama-3.3-70b-versatile` to judge whether the text looks more AI-generated or human-written.

What it measures:
- Semantic coherence
- Generic or repetitive phrasing
- Predictable structure and tone

What it misses:
- Carefully polished human writing can look machine-like
- Short text may not contain enough evidence for a strong LLM judgment

Why this signal helps:
- It looks at meaning and style instead of only counting words

### Signal 2: Stylometric Heuristics

This signal measures sentence length variance, type-token ratio, and punctuation density.

What it measures:
- Sentence uniformity
- Vocabulary diversity
- Punctuation patterns

What it misses:
- Poetry and formal essays can look artificial even when written by humans
- Very short text can produce unstable statistics

Why this signal helps:
- It gives a measurable second opinion that does not depend on the LLM

## Confidence Scoring

The final confidence score is calculated with this formula:

```text
final_score = (llm_score * 0.6) + (stylometric_score * 0.4)
```

Reason for the weighting:
- The LLM score gets more weight because it captures broader context and writing style
- The stylometric score still matters because it checks the text from a different angle

Thresholds:

```text
0.80 - 1.00 -> likely_ai
0.40 - 0.79 -> uncertain
0.00 - 0.39 -> likely_human
```

How I expect the scores to behave:
- Strong AI-like output should usually produce a high LLM score and a fairly high stylometric score
- Strong human writing should usually push both scores lower
- Mixed or borderline text should land in the uncertain band

## Transparency Labels

Exact label text:

| Attribution | Transparency label |
| --- | --- |
| likely_ai | "This content is likely AI-generated. Our system detected strong indicators of automated text generation." |
| likely_human | "This content is likely human-written. Our system found strong indicators of original human authorship." |
| uncertain | "This content could not be classified with high confidence. Some characteristics match both AI and human writing." |

## Appeals Workflow

Appeals are designed for creators who believe the system made the wrong call.

Workflow:
1. Creator submits `content_id` and `creator_reasoning`
2. The system looks up the original audit entry
3. The system changes the status to `under_review`
4. The system stores the appeal reasoning in the audit log entry
5. Human review can happen later without losing the original classification

Useful edge cases to plan for:
1. The content ID does not exist
2. The creator submits an appeal without reasoning
3. The content has already been appealed once and should not lose the first appeal history
4. The original classification should remain visible even after the status changes

## AI Tool Plan

I planned to use AI tools in two places:

1. Route and response scaffolding
   - Input to AI: the endpoint list, submit/appeal requirements, and the flow from text input to score to label
   - Expected output: an initial `app.py` draft with Flask routes, helper functions, and JSON response shapes

2. Documentation cleanup
   - Input to AI: the score thresholds, transparency label text, and appeal workflow
   - Expected output: a cleaner README draft and a clearer explanation of uncertainty

## Architecture

Submission flow:

```text
POST /submit
  -> receive text + creator_id
  -> run Groq LLM detection
  -> run stylometric analysis
  -> combine scores into final confidence
  -> generate transparency label
  -> store audit log
  -> return JSON response
```

Appeal flow:

```text
POST /appeal
  -> receive content_id + creator_reasoning
  -> update status to under_review
  -> append appeal to audit log
  -> return confirmation
```

## Pre-Implementation Notes

Before coding, I wanted the system to:
- stay simple enough to fit in one file
- return structured JSON for every route
- avoid false certainty by using an uncertain middle band
- keep appeals visible without deleting the original classification
- use in-memory storage first so the project could be built quickly and tested easily
