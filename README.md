# Motora — grounded car-buying assistant

Motora is a local assessment project that helps a customer search, compare, and choose from up to 20 cars sourced from CarDekho. Car facts are stored as structured records in Supabase and retrieved with deterministic filters; GPT-4.1 mini is used only to understand conversational intent and explain grounded results.

## What is included

- One-time CarDekho homepage and detail-page ingestion
- Structured Supabase schema (no vector database)
- FastAPI endpoints for catalogue search, comparison, recommendations, and chat
- GPT-4.1-mini intent extraction and grounded answer generation
- Deterministic fallback when an OpenAI key is absent or temporarily unavailable
- React/Vite conversational UI with a catalogue and comparison tray
- Local seed-data mode so reviewers can run the project before adding credentials

## Architecture

```text
CarDekho public HTML ── one-time scraper ──> Supabase PostgreSQL
                                                   │
React/Vite ──> FastAPI ──> structured tools ───────┤
                      └──> GPT-4.1 mini <──────────┘
```

Customer requests never trigger scraping. The scraper is a separate, manually run command.

## 1. Prerequisites

- Python 3.9+
- Node.js 20+
- A Supabase project
- An OpenAI API key

The app also works in local fallback mode without Supabase or OpenAI credentials.

## 2. Backend setup

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp ../.env.example ../.env
uvicorn app.main:app --reload --port 8000
```

Configuration is read from the repository-level `.env`.

## 3. Frontend setup

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

## 4. Supabase setup

Run [`supabase/schema.sql`](supabase/schema.sql) in the Supabase SQL editor. Then add `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` to `.env`.

The service-role key is backend-only. Never prefix it with `VITE_` or expose it in the browser.

## 5. One-time ingestion

Preview data without writing to Supabase:

```bash
cd backend
python -m scripts.scrape_cardekho --limit 20 --output data/scraped_cars.json
```

Scrape and upsert into Supabase:

```bash
python -m scripts.scrape_cardekho --limit 20 --sync
```

The pipeline selects cars from the “most searched cars” section of the homepage, follows only their public detail links, parses structured JSON-LD, validates each record, and upserts by slug.

## 6. Runtime modes

- With both Supabase and OpenAI configured: full grounded conversational flow.
- With Supabase only: real catalogue with deterministic language fallback.
- With OpenAI only: bundled catalogue with GPT-generated grounded explanations.
- With neither: complete local demo using bundled data and deterministic responses.

Set `USE_LOCAL_DATA=true` to force bundled data.

## Suggested walkthrough

Try:

- “Show me automatic SUVs under 15 lakh.”
- “Compare Tata Punch and Hyundai Creta.”
- “I need a fuel-efficient family car below 10 lakh.”
- “What is the engine and mileage of the Brezza?”
- “Which is better for a family of five: Nexon or Brezza?”

Prices are ex-showroom ranges from the source and may change. Each record contains its source URL and last scrape timestamp.
