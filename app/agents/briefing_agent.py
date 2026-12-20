import ast
import json
import numpy as np
from agents.summary_agent import get_llm
from langchain_core.messages import HumanMessage
from db.core import SessionLocal
from db.models import UserProfile, Article
from utils.embeddings import embed


def _parse_embedding(raw_embedding):
    """Parse a stored JSON or Python-literal embedding string into a numpy float array."""
    if not raw_embedding:
        return None
    try:
        vec = json.loads(raw_embedding)
    except Exception:
        try:
            vec = ast.literal_eval(raw_embedding)
        except Exception:
            return None
    if not isinstance(vec, (list, tuple)) or not vec:
        return None
    arr = np.asarray(vec, dtype=np.float32)
    if arr.ndim != 1 or np.linalg.norm(arr) == 0:
        return None
    return arr


def _cosine_similarity(vec_a, vec_b):
    denom = float(np.linalg.norm(vec_a) * np.linalg.norm(vec_b))
    if denom == 0.0:
        return 0.0
    return float(np.dot(vec_a, vec_b) / denom)


def _rank_articles_for_user(articles, profile):
    """Rank candidate articles by cosine similarity to the user's profile embedding."""
    user_vec = _parse_embedding(profile.embedding) if profile else None
    if user_vec is None:
        return articles[:5]

    scored = []
    for article in articles:
        art_vec = _parse_embedding(article.embedding)
        if art_vec is None:
            art_vec = _parse_embedding(
                json.dumps(embed(f"{article.title or ''}. {article.summary or ''}"))
            )
        score = _cosine_similarity(user_vec, art_vec) if art_vec is not None else 0.0
        scored.append((score, article))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [article for _, article in scored[:5]]


def generate_daily_briefing(user_id: int):
    db = SessionLocal()
    try:
        profile = db.query(UserProfile).filter_by(user_id=user_id).first()

        # Fetch a recent pool of articles, then rank semantically for this user
        candidates = (
            db.query(Article)
            .order_by(Article.published.desc().nullslast())
            .limit(50)
            .all()
        )
        articles = _rank_articles_for_user(candidates, profile)

        if not articles:
            return "No news available to generate a briefing."

        articles_text = "\n".join([f"- {a.title}: {a.summary}" for a in articles])
        profile_text = profile.profile_text if profile else "General Interest"

        prompt = f"""
    You are a personal news assistant.
    User Profile: {profile_text}
    
    Here are the latest headlines:
    {articles_text}
    
    Write a short, engaging 1-paragraph daily briefing for the user.
    Focus on what matches their profile.
    """

        llm = get_llm()
        if not llm:
            return "LLM is unavailable. Here are your top headlines:\n" + articles_text
        try:
            response = llm.invoke([HumanMessage(content=prompt)])
            return response.content
        except Exception as llm_err:
            print(f"Briefing LLM fallback triggered: {llm_err}", flush=True)
            return "Here are your top personalized headlines:\n" + articles_text
    except Exception as e:
        return f"Error generating briefing: {e}"
    finally:
        db.close()
