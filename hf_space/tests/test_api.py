from types import SimpleNamespace
from fastapi.testclient import TestClient

import main
from agents.briefing_agent import _rank_articles_for_user
from agents.rank_agent import rank_articles_with_llm


def test_health_and_debug_removed():
    with TestClient(main.app) as client:
        res = client.get("/")
        assert res.status_code == 200
        assert res.json() == {"backend": "up"}
        assert client.get("/debug").status_code == 404


def test_cors_origins():
    with TestClient(main.app) as client:
        ok = client.get("/", headers={"Origin": "https://darshanrevankar24.github.io"})
        assert ok.headers.get("access-control-allow-origin") == "https://darshanrevankar24.github.io"

        local = client.get("/", headers={"Origin": "http://localhost:3000"})
        assert local.headers.get("access-control-allow-origin") == "http://localhost:3000"

        blocked = client.get("/", headers={"Origin": "https://evil.example.com"})
        assert "access-control-allow-origin" not in blocked.headers


def test_profile_roundtrip():
    with TestClient(main.app) as client:
        post = client.post("/profile", json={"user_id": "user_ci_test", "interests": ["AI", "Space"]})
        assert post.status_code == 200
        assert post.json()["interests"] == ["AI", "Space"]

        get = client.get("/profile/user_ci_test")
        assert get.status_code == 200
        assert get.json()["interests"] == ["AI", "Space"]


def test_semantic_deduplication_and_hybrid_ranking():
    articles = [
        {"title": "OpenAI releases GPT-5 model", "summary": "New AI model", "source": "TechCrunch", "published": "2026-12-22"},
        {"title": "OpenAI launches GPT-5 today", "summary": "New AI model", "source": "The Verge", "published": "2026-12-22"},
        {"title": "Best pasta recipes for winter", "summary": "Cooking guide", "source": "FoodBlog", "published": "2026-12-22"},
    ]
    ranked = rank_articles_with_llm(articles, ["AI", "Technology"])
    assert len(ranked) == 2
    assert ranked[0]["source_count"] == 2
    assert "AI" in ranked[0]["title"] or "GPT-5" in ranked[0]["title"]


def test_briefing_semantic_ranking():
    profile = SimpleNamespace(embedding="[1.0, 0.0, 0.0]")
    a_ai = SimpleNamespace(id="1", title="AI News", summary="LLM", embedding="[0.95, 0.05, 0.0]")
    a_cook = SimpleNamespace(id="2", title="Cooking", summary="Pasta", embedding="[0.0, 1.0, 0.0]")
    ranked = _rank_articles_for_user([a_cook, a_ai], profile)
    assert ranked[0].id == "1"


def test_response_cache_invalidation():
    main._set_cached(main._news_cache, ("ai", "u_cache"), {"news": ["cached"]}, 60)
    assert main._get_cached(main._news_cache, ("ai", "u_cache")) == {"news": ["cached"]}
    main._invalidate_user_caches("u_cache")
    assert main._get_cached(main._news_cache, ("ai", "u_cache")) is None
