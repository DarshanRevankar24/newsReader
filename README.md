# 📰 NewsAI — Personalized Agentic AI News Reader

[![Backend Tests](https://github.com/DarshanRevankar24/newsReader/actions/workflows/test.yml/badge.svg)](https://github.com/DarshanRevankar24/newsReader/actions/workflows/test.yml)
[![Sync to Hugging Face hub](https://github.com/DarshanRevankar24/newsReader/actions/workflows/sync_to_hf.yml/badge.svg)](https://github.com/DarshanRevankar24/newsReader/actions/workflows/sync_to_hf.yml)

An end-to-end, AI-powered news reader and daily briefing platform that fetches live RSS feeds, ranks articles by user interests, summarizes them concurrently with Groq LLMs, and learns from user feedback using semantic embeddings.

🔗 **Live Demo:** https://darshanrevankar24.github.io/newsReader/  

---

## ✨ Features

- **Parallel & Cached AI Summarization:** Checks SQLite for existing article summaries by URL and summarizes only uncached articles concurrently via `ThreadPoolExecutor` + Groq LLM (`summary_agent.py`).
- **Semantic Story Clustering & Hybrid Ranking:** Deduplicates near-identical coverage across outlets via cosine similarity (`all-MiniLM-L6-v2`) with multi-source badges, and ranks articles using both `UserProfile.embedding` and topic heuristics (`rank_agent.py`).
- **Semantic Daily Briefing + Audio (TTS):** Ranks candidate stories by cosine similarity against `UserProfile.embedding` (`briefing_agent.py`) and includes a browser **Listen** button via `window.speechSynthesis`.
- **Background Feed Ingestion, Caching & Rate Limiting:** `APScheduler` refreshes top categories every 30 minutes, while TTL response caching and `slowapi` rate limits protect API latency and Groq quota.
- **"For You" Feed, Interests Modal & Bookmarks:** Generates a personalized multi-topic **For You** feed, persists unique visitor IDs and **Interests** in `localStorage` + `/profile`, shows relative freshness & read-time estimates, and supports **Saved** articles, copy-to-clipboard, Light/Dark theme, and PWA installability.
- **Feedback Loop & CI:** Like / Dislike actions update the user's semantic profile vector in real time, and `pytest` runs automatically on every push via GitHub Actions.

---

## 🏗️ Architecture

```mermaid
flowchart LR
    UI["GitHub Pages Frontend\n(web/index.html)"] -->|HTTPS / CORS| API["FastAPI Backend\n(HF Spaces: hf_space/main.py)"]
    API --> RSS["RSS Fetcher\n(Google News RSS)"]
    API --> Groq["Groq LLM\n(Ranking & Summaries)"]
    API --> Embed["SentenceTransformers\n(all-MiniLM-L6-v2)"]
    API --> DB[("SQLite / SQLAlchemy\nArticles, Profiles, Interactions")]
    Sched["APScheduler\n(30m Background Ingestion)"] --> API
```

---

## 🔌 API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Health check (`{"backend": "up"}`) |
| `GET` | `/news/{topic}?user_id=...` | Fetch, rank, summarize, and cache news for a topic |
| `GET` | `/briefing?user_id=...` | Generate a personalized 1-paragraph daily briefing |
| `GET` | `/profile/{user_id}` | Retrieve saved user interests |
| `POST` | `/profile` | Save/update user interests and profile embedding |
| `POST` | `/feedback` | Record `like` / `dislike` / `click` and update user profile |

---

## 🛠️ Local Development

### 1. Backend
```bash
cd hf_space
pip install -r requirements.txt
# Set GROQ_API_KEY in hf_space/agents/.env or your environment
uvicorn main:app --reload --port 7860
```

### 2. Frontend
Serve `web/` locally (e.g. `python -m http.server 3000 --directory web`) and open `http://localhost:3000`.  
Localhost origins are permitted by the backend CORS policy for testing.

---

## 📁 Project Structure

```text
├── .github/workflows/sync_to_hf.yml   # Auto-syncs backend to Hugging Face Spaces
├── app/                               # Deployment mirror synced to HF Spaces
├── hf_space/                          # FastAPI backend, agents, DB models, scheduler
│   ├── agents/                        # briefing_agent, summary_agent, rank_agent, profile_agent
│   ├── db/                            # SQLAlchemy models & session setup
│   ├── services/                      # RSS feed fetcher
│   └── utils/                         # Embeddings & user identity helpers
├── web/index.html                     # Frontend UI
└── docs/index.html                    # GitHub Pages mirror of frontend UI
```
