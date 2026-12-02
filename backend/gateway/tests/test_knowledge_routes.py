"""Gateway routes for the AI Knowledge Assistant Service (RAG add-on)."""

import importlib.util
from pathlib import Path

# Reuse the location matcher from test_routing.py without needing a package (works from any cwd).
_spec = importlib.util.spec_from_file_location("gateway_routing", Path(__file__).with_name("test_routing.py"))
assert _spec and _spec.loader
_routing = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_routing)
_route_for = _routing._route_for


def test_knowledge_routes_reach_the_rag_service() -> None:
    for path in ("/api/v1/knowledge/ask", "/api/v1/knowledge/suggestions", "/api/v1/knowledge/documents/abc"):
        body = _route_for(path) or ""
        assert "http://ai-knowledge-assistant-service:8000" in body and "proxy_pass $knowledge" in body, path


def test_questions_use_the_ai_rate_limit() -> None:
    assert "zone=ai" in (_route_for("/api/v1/knowledge/ask") or "")
    assert "zone=api" in (_route_for("/api/v1/knowledge/stats") or "")


def test_document_uploads_allow_12mb_other_paths_keep_default() -> None:
    for path in ("/api/v1/knowledge/documents", "/api/v1/knowledge/documents/123/versions"):
        body = _route_for(path) or ""
        assert "client_max_body_size 12m" in body and "zone=upload" in body, path
    for path in ("/api/v1/knowledge/documents/123", "/api/v1/knowledge/ask"):
        assert "client_max_body_size" not in (_route_for(path) or ""), path
