from agents.summary_agent import get_llm
from langchain_core.messages import HumanMessage
from utils.embeddings import embed
import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

def calculate_similarity(vec1_list, vec2_list):
    if not vec1_list or not vec2_list:
        return 0.0
    v1 = np.array(vec1_list).reshape(1, -1)
    v2 = np.array(vec2_list).reshape(1, -1)
    return cosine_similarity(v1, v2)[0][0]



def deduplicate_articles(articles, embeddings=None, similarity_threshold=0.82):
    """Deduplicate by exact title and semantic similarity, attaching cluster source counts."""
    unique_articles = []
    unique_embeddings = []
    seen_titles = set()

    for idx, article in enumerate(articles):
        title = article["title"].strip().lower()
        if title in seen_titles:
            continue

        art_emb = embeddings[idx] if embeddings is not None else None
        matched_idx = None
        if art_emb is not None:
            for u_idx, u_emb in enumerate(unique_embeddings):
                if calculate_similarity(art_emb, u_emb) >= similarity_threshold:
                    matched_idx = u_idx
                    break

        if matched_idx is not None:
            rep = unique_articles[matched_idx]
            sources = rep.setdefault("related_sources", [rep.get("source", "Unknown")])
            src = article.get("source", "Unknown")
            if src not in sources:
                sources.append(src)
            rep["source_count"] = len(sources)
            continue

        seen_titles.add(title)
        clustered = dict(article)
        clustered["source_count"] = 1
        clustered["related_sources"] = [article.get("source", "Unknown")]
        unique_articles.append(clustered)
        unique_embeddings.append(art_emb)

    return unique_articles
     

from datetime import datetime

def score_article(article):
    score = 0

    title = article["title"].lower()

    # Recency boost
    if article.get("published"):
        score += 2

    # Keyword importance
    important_words = ["breaking", "election", "match", "india", "government"]
    for word in important_words:
        if word in title:
            score += 1

    # Source trust
    trusted_sources = ["BBC", "The Hindu"]
    if article["source"] in trusted_sources:
        score += 2

    return score
    

def llm_score_article(article, interests):
    prompt = f"""
You are a news relevance evaluator.

User interests:
{", ".join(interests)}

Article title:
{article['title']}

Article summary:
{article['summary']}

Give a relevance score from 0 to 10.
Respond with ONLY a number.
"""

    try:
        llm = get_llm()
        if not llm:
            return 0
        response = llm.invoke([HumanMessage(content=prompt)])
        try:
            return int(response.content.strip())
        except ValueError:
            return 0
    except Exception as e:
        print(f"Warning: Failed to score article with Groq: {e}")
        return 0

def rank_articles_with_llm(articles, interests, user_embedding=None):
    """Hybrid ranker: semantic similarity (interests + user profile) + heuristics + story clustering."""
    if not articles:
        return []

    # Compute embeddings once for both ranking and semantic deduplication
    article_embeddings = [
        embed(f"{art.get('title', '')} {art.get('summary', '')}")
        for art in articles
    ]

    interest_text = ", ".join(interests) if interests else "Technology"
    interest_embedding = embed(interest_text)

    scored_articles = []
    for article, art_emb in zip(articles, article_embeddings):
        interest_sim = calculate_similarity(interest_embedding, art_emb)
        if user_embedding is not None:
            profile_sim = calculate_similarity(user_embedding, art_emb)
            semantic_score = (0.6 * profile_sim + 0.4 * interest_sim) * 10
        else:
            semantic_score = interest_sim * 10

        total_score = semantic_score + score_article(article)
        scored_articles.append((article, art_emb, total_score))

    scored_articles.sort(key=lambda x: x[2], reverse=True)

    sorted_articles = [item[0] for item in scored_articles]
    sorted_embeddings = [item[1] for item in scored_articles]
    return deduplicate_articles(sorted_articles, embeddings=sorted_embeddings)
