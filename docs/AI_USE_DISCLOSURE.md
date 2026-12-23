# AI-use disclosure — MinaR (CSCI 3509, Fall 2026)

Team: Geospatial Command Operations Team — Elvin Azizli, Ramil Khaspoladov, Nizami Guliyev

This page lists every AI tool we used while building the project, where we used it, and how we checked its output.
AI that runs **inside** the product (Gemini) is listed separately at the end.

> Before submitting: each member adds the tools they personally used. Rows marked `[TODO]` must be filled in or deleted. Do not leave a claim the team cannot explain.

## AI tools used during development

| Tool | Used by | Where it was used | How we checked the output |
| --- | --- | --- | --- |
| Claude Code (Anthropic) | Nizami Guliyev | Compared the project proposal with the code; wrote the PostgreSQL/PostGIS schema, the seed generator and demo queries (`backend/db/`); wrote the AI risk-summary backend (`backend/services/`, `backend/api/analyze_routes.py`), the map analysis panel, tests and the evaluation script; drafted the diagram prompts and this page | Ran `schema.sql`, `seed.sql` and `queries.sql` on PostgreSQL + PostGIS and checked row counts, constraints and query results; read every file before committing; checked each number against `src/lib/mock-data.js`; ran the 30 backend tests; tried the whole flow in the browser (draw area → analyze → result on the map) |
| Google Nano Banana (Gemini image model) | Nizami Guliyev | Drew the ER, class and sequence diagrams for the slides from text prompts (`docs/presentation/nano-banana-prompts.md`) | Compared every table, class, method and message in each image against `backend/db/schema.sql` and the backend code; regenerated or edited images with wrong labels |
| `[TODO: tool, e.g. ChatGPT / Gemini / Copilot]` | `[TODO: member]` | `[TODO: e.g. UI components and map layer styling in src/components]` | `[TODO: e.g. ran the page in the browser in light and dark mode, reviewed the diff]` |
| `[TODO]` | `[TODO]` | `[TODO: e.g. helper scripts fix_*.js, update_*.js in the project root]` | `[TODO]` |

## AI inside the product

| Component | Model / service | Task | How the output is controlled |
| --- | --- | --- | --- |
| Area risk summary (FR-06, UC-1) | Google Gemini 2.5 Flash via server-side API call | Writes a short plain-language risk summary for the area the analyst draws | The key stays on the server; the reply must pass the JSON schema and content rules; otherwise a rule-based fallback is shown and logged; fallback rate and latency are monitored with a Telegram alert. Results on our test set are on the AI slide |

## What we did not let AI decide
- Risk scores and the priority ranking come from the database formula (`v_priority_ranking`), not from the LLM.
- The LLM only gets facts from our database and is told not to add any of its own. The validator rejects replies that do not follow the format.
