# ReCircle: Future AI Roadmap

**Nothing in this document is implemented.** The current version has no AI features, AI libraries or external AI APIs. This is a plan for a later version only.

## Principles for any future AI feature

1. **Optional and additive.** Every existing workflow must keep working when the AI feature is turned off or its service is down.
2. **Human decides.** AI may suggest; owners still accept or reject requests, and admins still take moderation actions.
3. **Privacy first.** Send the minimum data needed to any model. No passwords, emails or session data. Users must be told when their content is processed.
4. **Measured.** Every feature gets an offline evaluation and an on/off setting before launch.

## Candidate features, in suggested order

| # | Feature | What it does | Data used | Approach | Effort |
|---|---|---|---|---|---|
| 1 | Better search | Find "scientific calculator" when the listing says "Casio fx-991" | Item titles and descriptions | Start without AI: MySQL FULLTEXT index and synonyms. Then optionally text embeddings stored per item. | Small → Medium |
| 2 | Listing assistant | Suggest category and condition and tidy the description from a short input | The text the student types | Language model with a fixed prompt; the student edits before saving | Medium |
| 3 | Image checks | Flag photos that are not of an item (selfies, screenshots); strip EXIF | Uploaded image | Pillow for EXIF (no AI needed); optional image classifier for flagging to admins | Medium |
| 4 | Recommendations | "Students who needed this also looked for..." | Completed requests by category (anonymised) | Simple co-occurrence counts first; a model only if data volume justifies it | Medium |
| 5 | Moderation queue | Rank new listings that might break rules for admin review | Item text and image | Classifier output shown to admins only; no automatic removal | Medium |
| 6 | Demand insights | Tell admins which categories are short of supply each term | Aggregated counts already in reports | Plain statistics on existing data; forecasting later | Small |

## Prerequisites before starting

- Enough real usage data (several hundred items and requests) for features 4 to 6 to be meaningful.
- Self-hosted static assets and a Content-Security-Policy before adding any new browser-side code.
- A background task runner (for example Celery or RQ with the existing Redis) so AI calls never block a web request.
- A written data-processing notice for students.

## Evaluation ideas

- Search: precision at 10 on a small hand-labelled query set from real searches.
- Listing assistant: share of suggestions accepted without change; category accuracy against admin corrections.
- Moderation: false-positive rate on a sample reviewed by admins.

## Risks

- Cost and dependency on an external provider; prefer models that can run locally where possible.
- Bias in recommendations toward popular items or active users.
- Students' personal data in photos or descriptions reaching a third party.
