# ReCircle: Future AI Roadmap

**Nothing in this document is implemented.** The current version has no AI features, AI libraries or external AI APIs, and none should be added until the core project is submitted. This is a plan for a later version only.

## Principles

1. **Optional and additive.** Every existing workflow must keep working when an AI feature is off or its service is down.
2. **Humans decide.** AI may suggest; owners still accept or reject requests, and admins still moderate.
3. **Minimum data.** Never send passwords, emails or session data to a model. Tell students when their content is processed.
4. **Measured.** Each feature gets an offline evaluation and an on/off setting before launch.

## Features

### 1. Semantic search

- **Today:** `item_service.search_available_items` matches each word with `icontains`. "Scientific calculator" does not find "Casio fx-991ES".
- **Step 1, no AI:** a MySQL FULLTEXT index and a small synonym list.
- **Step 2:** store a text embedding for each item, computed in a background task when the item is saved. Embed the query and rank items by cosine similarity, still filtered by `status=available`. Use a vector store, or a plain table for a campus-sized catalogue.
- **Evaluate:** precision at 10 on real, hand-labelled queries.

### 2. AI-assisted item listing

- From a title or a photo, suggest the category, condition and a clean description. The student edits before saving; nothing is saved automatically.
- Reuse `ItemForm` validation unchanged, so the AI output passes the same checks as typed input.
- **Evaluate:** share of suggestions accepted without edits; category accuracy.

### 3. Recommendation engine

- "Students who requested this also requested..." and "New in categories you use".
- **Start without ML:** co-occurrence counts from completed `SharingRequest` rows grouped by category.
- Move to collaborative filtering only when there is enough data. Watch for bias toward popular items.

### 4. Multi-student exchange matching (graph algorithms)

- Today an exchange is two-way: A's item for B's item. Many swaps fail because B does not want A's item.
- **Model:** each student is a node. An edge A → B means "A wants an item B offers for exchange". A cycle A → B → C → A is a three-way swap in which everyone gets something they want.
- **Algorithm:** find short cycles (length 2 to 4) with depth-limited DFS or Johnson's algorithm; prefer the shortest cycles and the oldest wishes. This is classic graph work, not machine learning.
- **Needs:** a "wish list" model, and a multi-party request that locks every item in the cycle in primary-key order. This is the same deadlock-avoidance rule `sharing_service._lock_items` already uses.

### 5. Demand prediction

- Forecast which categories run short each term (for example, calculators before exams) so admins can run donation drives.
- **Input:** monthly request counts per category. This is already computed for reports; see `admin_service._monthly_activity`.
- **Start simple:** compare with the same month last year, or a moving average. Use a time-series model only with two or more years of data.

### 6. AI resource assistant

- A chat helper: "I need a drawing kit for first year: what's available?" It answers only from the live catalogue, retrieves matching items using feature 1, and links to them.
- It must not invent items. Every answer cites item links, and requests are still made through the normal button.
- **Needs:** a background task runner (Celery or RQ with the existing Redis), rate limiting, and a privacy notice.

## Suggested order

Semantic search → listing assistant → demand prediction → recommendations → exchange matching → resource assistant. The first three reuse data and screens that already exist.

## Prerequisites

- Enough real usage (several hundred items and requests) for features 3, 4 and 5.
- Self-hosted static assets and a Content-Security-Policy before adding browser-side AI code.
- A background task runner, so AI calls never block a web request.
