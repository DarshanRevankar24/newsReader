import os
from fastapi import FastAPI, Query
from agents.briefing_agent import generate_daily_briefing

# ... existing imports ...
from services.rss_fetcher import fetch_rss
from agents.rss_agent import get_articles_for_topic
from agents.rank_agent import rank_articles_with_llm
from agents.summary_agent import summarize_articles
from agents.memory_agent import update_memory, get_user_interests
from utils.user_identity import numeric_user_id

app = FastAPI()

from fastapi.middleware.cors import CORSMiddleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
def home():
    return {"backend":"up"}

@app.get("/debug")
def debug_env():
    key = os.getenv("GROQ_API_KEY", "")
    return {
        "GROQ_API_KEY_set": bool(key),
        "GROQ_API_KEY_prefix": key[:8] + "..." if len(key) > 8 else "NOT SET",
        "GROQ_API_KEY_length": len(key),
    }

@app.get("/briefing")
def get_briefing(user_id: str = "user_1"):
    try:
        briefing = generate_daily_briefing(numeric_user_id(user_id))
        return {"briefing": briefing}
    except Exception as e:
        return {"briefing": f"Error generating briefing: {str(e)}"}

@app.get("/news/{topic}")
def get_news(topic: str, user_id: str = "user_1"):
    try:
        articles = get_articles_for_topic(topic)
        
        if not articles:
            return {"message": f"No articles found for topic: {topic}", "news": []}

        interests = get_user_interests(user_id)
        ranked_articles = rank_articles_with_llm(articles, interests)
        top_articles = ranked_articles[:5]
        summaries = summarize_articles(top_articles)
        update_memory(user_id, top_articles)
        save_articles_to_db(top_articles)

        return {
            "user_id": user_id,
            "interests": interests,
            "news": summaries
        }
    except Exception as e:
        return {"message": f"Error fetching news: {str(e)}", "news": []}

from pydantic import BaseModel

class Feedback(BaseModel):
    user_id: str
    article_link: str
    interaction_type: str  # 'like', 'dislike', 'click'

@app.post("/feedback")
def submit_feedback(feedback: Feedback):
    db = SessionLocal()
    
    # Resolve User Link
    numeric_uid = numeric_user_id(feedback.user_id)
    
    from db.models import UserInteraction, Article
    
    # Log Interaction
    interaction = UserInteraction(
        user_id=numeric_uid,
        article_link=feedback.article_link,
        interaction_type=feedback.interaction_type
    )
    db.add(interaction)
    
    # Process Feedback for Profile Update
    # 1. Fetch article from DB
    article = db.query(Article).filter(Article.id == feedback.article_link).first()
    
    if article:
        # 2. Update Profile
        from agents.profile_agent import update_user_profile
        
        signal = f"User {feedback.interaction_type}ed article: '{article.title}'. Summary: {article.summary}"
        update_user_profile(numeric_uid, signal)
        print(f"Updated profile for user {numeric_uid} based on feedback for {article.title}")
    
    db.commit()
    db.close()
    
    return {"status": "success", "message": "Feedback recorded and profile updated"}

import json
from email.utils import parsedate_to_datetime
from db.models import UserProfile, Article
from db.core import SessionLocal
from utils.embeddings import embed


def _parse_published_date(published_str):
    if not published_str or published_str == "Unknown":
        return None
    try:
        dt = parsedate_to_datetime(published_str)
        return dt.replace(tzinfo=None) if dt.tzinfo else dt
    except Exception:
        return None


def save_articles_to_db(articles):
    db = SessionLocal()
    try:
        for art in articles:
            summary = art.get("summary", "")
            if summary.startswith(("Error summarizing:", "Summary unavailable")):
                continue
            exists = db.query(Article).filter(Article.id == art['link']).first()
            if not exists:
                text_for_embedding = f"{art['title']}. {summary}"
                new_art = Article(
                    id=art['link'],
                    title=art['title'],
                    summary=summary,
                    source=art['source'],
                    published=_parse_published_date(art.get('published')),
                    embedding=json.dumps(embed(text_for_embedding))
                )
                db.add(new_art)
            elif not exists.embedding:
                text_for_embedding = f"{exists.title}. {exists.summary or summary}"
                exists.embedding = json.dumps(embed(text_for_embedding))
        db.commit()
    finally:
        db.close()

def get_user_profile_text(user_id):
    db = SessionLocal()
    uid = numeric_user_id(user_id)
    profile = db.query(UserProfile).filter_by(user_id=uid).first()
    db.close()
    return profile.profile_text if profile else "General news reader"

from datetime import datetime, timedelta
from apscheduler.schedulers.background import BackgroundScheduler
from db.models import Base as _Base
from db.core import engine as _engine

TOP_CATEGORIES = ["Technology", "AI", "World", "Business", "Science"]
_scheduler = BackgroundScheduler(daemon=True)


def ingest_top_categories():
    """Fetch, summarize, and store top-category articles so briefings stay fresh."""
    print("Background ingestion started...", flush=True)
    for category in TOP_CATEGORIES:
        try:
            articles = get_articles_for_topic(category)[:5]
            if not articles:
                continue
            summaries = summarize_articles(articles)
            save_articles_to_db(summaries)
            print(f"Ingested {len(summaries)} articles for '{category}'.", flush=True)
        except Exception as e:
            print(f"Background ingestion error for '{category}': {e}", flush=True)
    print("Background ingestion complete.", flush=True)


@app.on_event("startup")
async def startup_event():
    print("Creating database tables...", flush=True)
    _Base.metadata.create_all(bind=_engine)
    print("Database ready.", flush=True)

    if not _scheduler.running:
        _scheduler.add_job(
            ingest_top_categories,
            trigger="interval",
            minutes=30,
            id="ingest_top_categories",
            replace_existing=True,
            max_instances=1,
            next_run_time=datetime.utcnow() + timedelta(seconds=10),
        )
        _scheduler.start()
        print("Background feed scheduler started.", flush=True)


@app.on_event("shutdown")
async def shutdown_event():
    if _scheduler.running:
        _scheduler.shutdown(wait=False)
        print("Background feed scheduler stopped.", flush=True)
