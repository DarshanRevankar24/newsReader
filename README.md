# 📰 NewsAI — Personalized Agentic AI News Reader

An end-to-end, AI-powered news reader and daily briefing platform that fetches live RSS feeds, ranks articles by user interests, summarizes them concurrently with Groq LLMs, and learns from user feedback using semantic embeddings.

🔗 **Live Demo:** https://darshanrevankar24.github.io/newsReader/  
🚀 **Backend API (Hugging Face Spaces):** https://darshanrevankar-newsai.hf.space

---

## ✨ Features

- **Parallel & Cached AI Summarization:** Checks SQLite for existing article summaries by URL and summarizes only uncached articles concurrently via `ThreadPoolExecutor` + Groq LLM (`summary_agent.py`).
- **Semantic Daily Briefing:** Computes `all-MiniLM-L6-v2` sentence embeddings for articles and ranks candidate stories by cosine similarity against each user's `UserProfile.embedding` (`briefing_agent.py`).
- **Background Feed Ingestion:** Uses `APScheduler` to periodically fetch, summarize, and embed top categories (`Technology`, `AI`, `World`, `Business`, `Science`) so `/briefing` stays fresh even on a cold start.
- **Persistent User Profiles & Onboarding:** Generates a unique visitor ID in `localStorage` (with optional custom username) and provides an **Interests** modal synced to `/profile`.
- **Bookmarks & Article Freshness:** Displays relative published timestamps (`2h ago`, `1d ago`, etc.) and includes a **Saved** (Read Later) view backed by `localStorage`.
- **Feedback Loop:** Like / Dislike actions log interactions and update the user's semantic profile vector in real time.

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

## 📸 Screenshots

> _Add screenshots of the NewsAI feed, Interests modal, and Daily AI Briefing here._
<!-- Example:
![NewsAI Feed](docs/screenshots/feed.png)
-->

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
