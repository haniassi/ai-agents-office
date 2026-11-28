# AI Agents Office

**Built by [Hani Assi](https://www.linkedin.com/in/hani-assi/)**

A personal AI team of five agents built on the Claude API. The agents work in a live isometric office where you can watch every task, every LLM call and every cent they spend.

The core idea is **code first, LLM last.** Checks, thresholds, filters and dates are handled by ordinary code at zero cost. Claude is called only when a task needs judgement or writing, and the cheapest model that can do the job is the one that runs it.

![The office](media/preview.jpg)

▶️ Video: [`media/my-ai-office.mp4`](media/my-ai-office.mp4)

## The team

| Agent | Job | Code does (free) | Claude does |
|---|---|---|---|
| **HANI** (director) | Runs the team and writes the daily brief | Skips the brief when nothing changed | Sonnet: one brief from every report |
| **AI Investor** | Gold, NVDA, ANT | Quotes, P/L, ±3% threshold | Sonnet: explains a move, only when an alert fires |
| **AI ATC** | Work email + team tasks | Filters newsletters/no-reply, fast-tracks VIPs & urgent keywords, de-duplicates | Haiku: sorts the unclear emails in one batch · Sonnet: drafts replies + extracts tasks |
| **AI Learning** | Leeds MSc, NVIDIA, Johns Hopkins | Deadlines, progress, detects changed notes (hash) | Haiku: summarises new notes + quiz questions |
| **AI Assistant** | Daily life | Calendar + reminders, detects agenda changes | Haiku: a short plan for tomorrow, only when the agenda changed |

## How cost is kept down

1. **Rules before models.** Every agent runs a plain-code check first. Most checks end there and are logged as *solved by code*, together with an estimate of the call they avoided.
2. **Model routing.** `Tier.FAST` uses Haiku and `Tier.SMART` uses Sonnet. Routing is decided per call, not per agent. For example, AI ATC sorts emails with Haiku and writes replies with Sonnet.
3. **Prompt caching.** System prompts are sent with `cache_control`, so repeat calls read them at the cache price.
4. **Response cache.** The same question within the TTL returns the stored answer, recorded as a cache hit.
5. **Change detection.** Notes and agendas are hashed, so unchanged input never reaches the model.
6. **Budget guard.** A daily cap (`MONTHLY_BUDGET_USD / 30`) stops LLM calls once it is reached.
7. **Live metering.** Token usage from each API response is priced (`app/pricing.py`) and stored in a per-day ledger. The office shows spend, savings and the code-vs-LLM split as they happen.

## Safety by design

- AI Investor is read-only. The project has no trading code.
- AI ATC can only save **drafts** in Outlook. The Outlook module has no send function.
- Agents run in isolation, so one failing integration becomes an `error` event and never stops the rest of the team.

## Architecture

```
            ┌──────────── scheduler (office.py) ────────────┐
            │  per-agent intervals · daily brief · breaks   │
            └───────┬───────────────────────────────────────┘
                    ▼
  agents/*.py  ── code check ──► solved? ──yes──► CODE event (+ saved $)
                    │ no
                    ▼
  llm.py  ── route (Haiku/Sonnet) → response cache → prompt cache → Claude API
                    │  usage → pricing.py → ledger.py
                    ▼
  events.py (EventBus) ──► WebSocket /ws ──► office/index.html (live office)
                    │
                    └─► reports ──► HANI ──► daily brief
```

```
backend/
  app/
    main.py            FastAPI: office page, REST API, WebSocket
    office.py          wires the team and runs the schedules
    llm.py             the only Claude client: routing, caching, tool loop, structured output, metering
    pricing.py         $ per million tokens + cost maths
    ledger.py          per-day spend/savings, persisted
    cache.py           response cache with TTL
    events.py          typed events + pub/sub bus
    agents/            director (HANI), investor, atc, learning, assistant
    integrations/      market (Finnhub), outlook (Microsoft Graph), store (JSON)
  tests/               28 tests, no network or API key needed
office/index.html      the live office (canvas, no dependencies); demo mode when no backend
video/                 the promo video: scene.html + render.py
```

## Run it

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # add ANTHROPIC_API_KEY (+ optional Finnhub / Graph)
uvicorn app.main:app --reload
# open http://localhost:8000
```

Or with Docker: `docker build -t ai-agents-office . && docker run -p 8000:8000 --env-file backend/.env ai-agents-office`

If you open `office/index.html` without the backend, it runs a demo with sample events.

### API

| Method | Path | |
|---|---|---|
| GET | `/api/state` | Agents, last reports, costs, last brief |
| GET | `/api/costs` | Today's ledger |
| POST | `/api/agents/{id}/run` | Run one agent now (`dir`, `inv`, `atc`, `learn`, `asst`) |
| POST | `/api/brief` | Run every agent, then HANI writes the brief |
| WS | `/ws` | Live event stream |

### Your data

- `backend/data/portfolio.json`: copy it from `portfolio.example.json` and fill in your holdings.
- `backend/data/notes/`: your lecture notes.
- `deadlines.json`, `courses.json`, `reminders.json`: plain JSON files.

Personal data, `.env` and runtime state are git-ignored.

## Tests

```bash
cd backend && pip install -r requirements-dev.txt && pytest -q
```

The tests cover cost maths, model routing, the response cache, the tool-use loop, forced structured output, the budget guard, the email triage funnel, alert rules, note change detection, the director skipping unchanged briefs, and error isolation. Claude is replaced by a scripted fake client, so the tests need no API key.

## Pricing note

Prices in `app/pricing.py` were taken from Anthropic's pricing page in November 2026. Check https://claude.com/pricing and update them if they change. Savings are **estimates** of the calls the code avoided.

## License

MIT
