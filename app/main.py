import os
import time
import threading
from fastapi import FastAPI, Query, Request
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from agents.briefing_agent import generate_daily_briefing

# ... existing imports ...
from services.rss_fetcher import fetch_rss
from agents.rss_agent import get_articles_for_topic
from agents.rank_agent import rank_articles_with_llm
from agents.summary_agent import summarize_articles
from agents.memory_agent import update_memory, get_user_interests
from utils.user_identity import numeric_user_id

limiter = Limiter(key_func=get_remote_address)
app = FastAPI()
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

_cache_lock = threading.Lock()
_news_cache = {}       # (topic_lower, user_id) -> (expires_at, payload)
_briefing_cache = {}   # user_id -> (expires_at, payload)
NEWS_CACHE_TTL = 300   # 5 minutes
BRIEFING_CACHE_TTL = 120  # 2 minutes


def _get_cached(cache_dict, key):
    with _cache_lock:
        entry = cache_dict.get(key)
        if not entry:
            return None
        expires_at, payload = entry
        if time.monotonic() > expires_at:
            cache_dict.pop(key, None)
            return None
        return payload


def _set_cached(cache_dict, key, payload, ttl):
    with _cache_lock:
        cache_dict[key] = (time.monotonic() + ttl, payload)


def _invalidate_user_caches(user_id: str):
    with _cache_lock:
        _briefing_cache.pop(user_id, None)
        stale_keys = [k for k in _news_cache if k[1] == user_id]
        for k in stale_keys:
            _news_cache.pop(k, None)

from fastapi.middleware.cors import CORSMiddleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://darshanrevankar24.github.io"],
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)

@app.get("/")
def home():
    return {"backend": "up"}

@app.get("/briefing")
@limiter.limit("15/minute")
def get_briefing(request: Request, user_id: str = "user_1"):
    cached = _get_cached(_briefing_cache, user_id)
    if cached is not None:
        return cached
    try:
        briefing = generate_daily_briefing(numeric_user_id(user_id))
        payload = {"briefing": briefing}
        if not briefing.startswith(("Error ", "No news available")):
            _set_cached(_briefing_cache, user_id, payload, BRIEFING_CACHE_TTL)
        return payload
    except Exception as e:
        return {"briefing": f"Error generating briefing: {str(e)}"}

@app.get("/news/{topic}")
@limiter.limit("30/minute")
def get_news(request: Request, topic: str, user_id: str = "user_1"):
    cache_key = (topic.strip().lower(), user_id)
    cached = _get_cached(_news_cache, cache_key)
    if cached is not None:
        return cached
    try:
        articles = get_articles_for_topic(topic)
        
        if not articles:
            return {"message": f"No articles found for topic: {topic}", "news": []}

        interests = get_user_interests(user_id)
        profile_text, user_embedding = get_user_profile_data(user_id)
        for line in profile_text.splitlines():
            if line.startswith("Interests:"):
                saved_interests = [t.strip() for t in line.split("Interests:", 1)[1].split(",") if t.strip()]
                if saved_interests:
                    interests = saved_interests
                break
        ranked_articles = rank_articles_with_llm(articles, interests, user_embedding=user_embedding)
        top_articles = ranked_articles[:5]
        summaries = summarize_articles(top_articles)
        update_memory(user_id, top_articles)
        save_articles_to_db(summaries)

        payload = {
            "user_id": user_id,
            "interests": interests,
            "news": summaries
        }
        _set_cached(_news_cache, cache_key, payload, NEWS_CACHE_TTL)
        return payload
    except Exception as e:
        return {"message": f"Error fetching news: {str(e)}", "news": []}

from pydantic import BaseModel

class Feedback(BaseModel):
    user_id: str
    article_link: str
    interaction_type: str  # 'like', 'dislike', 'click'


class ProfileUpdate(BaseModel):
    user_id: str
    interests: list[str]


@app.get("/profile/{user_id}")
def get_profile(user_id: str):
    db = SessionLocal()
    try:
        uid = numeric_user_id(user_id)
        profile = db.query(UserProfile).filter_by(user_id=uid).first()
        if not profile:
            return {"user_id": user_id, "profile_text": "", "interests": []}
        text = profile.profile_text or ""
        interests = []
        for line in text.splitlines():
            if line.startswith("Interests:"):
                raw = line.split("Interests:", 1)[1]
                interests = [item.strip() for item in raw.split(",") if item.strip()]
                break
        return {"user_id": user_id, "profile_text": text, "interests": interests}
    finally:
        db.close()


@app.post("/profile")
def save_profile(payload: ProfileUpdate):
    from db.models import User
    from datetime import datetime

    cleaned = [t.strip() for t in payload.interests if t.strip()]
    profile_text = f"Interests: {', '.join(cleaned)}" if cleaned else "General news reader"
    uid = numeric_user_id(payload.user_id)

    db = SessionLocal()
    try:
        user = db.query(User).filter_by(id=uid).first()
        if not user:
            db.add(User(id=uid))
            db.flush()

        profile = db.query(UserProfile).filter_by(user_id=uid).first()
        embedding_str = json.dumps(embed(profile_text))
        if profile:
            # Preserve any feedback signals while updating the Interests header line
            other_lines = [
                line for line in (profile.profile_text or "").splitlines()
                if not line.startswith("Interests:") and line != "General news reader"
            ]
            combined_text = "\n".join([profile_text] + other_lines)
            profile.profile_text = combined_text
            profile.embedding = json.dumps(embed(combined_text))
            profile.updated_at = datetime.utcnow()
        else:
            profile = UserProfile(
                user_id=uid,
                profile_text=profile_text,
                embedding=embedding_str,
                updated_at=datetime.utcnow(),
            )
            db.add(profile)
        db.commit()
        _invalidate_user_caches(payload.user_id)
        return {"status": "success", "user_id": payload.user_id, "interests": cleaned}
    finally:
        db.close()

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
    _invalidate_user_caches(feedback.user_id)
    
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

def get_user_profile_data(user_id):
    db = SessionLocal()
    try:
        uid = numeric_user_id(user_id)
        profile = db.query(UserProfile).filter_by(user_id=uid).first()
        if not profile:
            return "General news reader", None
        emb = None
        if profile.embedding:
            try:
                emb = json.loads(profile.embedding)
            except Exception:
                emb = None
        return (profile.profile_text or "General news reader"), emb
    finally:
        db.close()


def get_user_profile_text(user_id):
    text, _ = get_user_profile_data(user_id)
    return text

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
            articles = get_articles_for_topic(category)[:3]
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
            next_run_time=datetime.now() + timedelta(seconds=10),
        )
        _scheduler.start()
        print("Background feed scheduler started.", flush=True)


@app.on_event("shutdown")
async def shutdown_event():
    if _scheduler.running:
        _scheduler.shutdown(wait=False)
        print("Background feed scheduler stopped.", flush=True)
