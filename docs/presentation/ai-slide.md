# Slide "AI — Nizami" (text for the slide + speaker notes)

Picture: the AI pipeline image (prompt 4 in `nano-banana-prompts.md`).

## Slide text (keep it short; details go in the speaker notes)

**AI task:** In UC-1 the analyst draws an area. Gemini turns the facts we store about it into a 2–3 sentence risk summary with a risk level.

**Why this approach:** Analysts and NGOs need a plain-language explanation, not raw numbers. An LLM does this well. Risk scores and the ranking still come from our own database formula, so the AI explains the data and does not invent it.

**Output checks (`OutputValidator`, 7 rules):** JSON only with exactly 3 keys · `risk_level` ∈ {LOW, MEDIUM, HIGH, CRITICAL} · summary 15–80 words · every number must come from our data · no claims about data we do not have (SAR, LiDAR…) or promises of safety · priority zones must be real, open zones · risk level at most one step from the data-based level.

**Safe fallback:** invalid output, error or no answer in 30 s → `RuleBasedSummarizer` builds the summary from the same data; the panel shows "Rule-based fallback" and the call is saved as `status = fallback` with the reasons.

**Measured on a test set (24 fixed areas, `backend/eval/test_areas.json`)** — copy the numbers from `backend/eval/results.md` after running `run_eval.py` with a working key:
| Metric | Result |
| --- | --- |
| Replies that passed all checks | [x] % |
| Accepted replies matching the rule baseline | [y] % |
| Fallback rate | [f] % |
| Latency p50 / p95 | [a] s / [b] s |

**Security:** the browser calls our Next.js route, which calls FastAPI; only FastAPI reads `GEMINI_API_KEY` from `.env.local` (git-ignored).

**Tests:** 30 automated tests (`backend/tests/test_ai_analysis.py`) cover every validator rule, timeout, fallback and bad input.

## Speaker notes (≈ 60 seconds)
1. Point to the drawn rectangle in the demo and explain what the AI does there.
2. Explain why: plain-language output for non-GIS users, while the ranking stays rule-based so it is predictable.
3. Show one valid answer, then show one case where the validator rejected the answer and the fallback was shown.
4. Read out the numbers in the table and say how many areas were in the test set.
5. Mention that the AI fallback rate is one of our monitored metrics: above 20 % it sends a Telegram alert.

## Status of the code (rubric: "every slide claim is shown")
- [x] Gemini key moved out of the code into `.env.local`; only the backend reads it.
- [x] Prompt no longer asks Gemini to claim "L-Band SAR interferometry"; the validator rejects such claims.
- [x] Random `anomalies` (`Math.random`) replaced by real zones from PostGIS, drawn on the map.
- [x] Gemini answers in JSON; `OutputValidator` checks format and content.
- [x] Fake "fallback report" replaced by an honest rule-based summary, labelled in the UI.
- [x] Every call is saved in `ai_analyses` (status, latency, validation_errors).
- [ ] **Get a working Gemini key** (the old one returns 401), put it in `.env.local`, run `run_eval.py`, copy the numbers into the table above.
