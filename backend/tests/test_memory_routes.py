from fastapi.testclient import TestClient

from app.main import app

MEMORY_ID = "123e4567-e89b-42d3-a456-426614174000"

ROUTES = (
    ("PATCH", f"/api/memories/{MEMORY_ID}", {"text": "x"}),
    ("POST", f"/api/memories/{MEMORY_ID}/merge", {"target_id": MEMORY_ID}),
    ("POST", f"/api/memories/{MEMORY_ID}/topics", {"name": "主题"}),
    (
        "POST",
        "/api/memories/links",
        {"source": MEMORY_ID, "target": MEMORY_ID, "type": "about"},
    ),
    ("DELETE", f"/api/memories/links/{MEMORY_ID}", None),
    ("POST", "/api/memories/topics", {"name": "主题"}),
    ("PATCH", f"/api/memories/topics/{MEMORY_ID}", {"name": "新名"}),
    ("DELETE", f"/api/memories/topics/{MEMORY_ID}", None),
    ("POST", f"/api/memories/topics/{MEMORY_ID}/merge", {"target_id": MEMORY_ID}),
    ("POST", "/api/memories/graph/rebuild", None),
)


def test_memory_graph_routes_require_supabase_bearer_token():
    client = TestClient(app)
    for method, path, payload in ROUTES:
        kwargs = {"json": payload} if payload is not None else {}
        response = client.request(method, path, **kwargs)
        assert response.status_code == 401, (method, path, response.status_code)


def test_memory_graph_routes_are_registered():
    paths = TestClient(app).get("/openapi.json").json()["paths"]

    assert "patch" in paths["/api/memories/{memory_id}"]
    assert "post" in paths["/api/memories/{memory_id}/merge"]
    assert "post" in paths["/api/memories/{memory_id}/topics"]
    assert "post" in paths["/api/memories/links"]
    assert "delete" in paths["/api/memories/links/{link_id}"]
    assert "post" in paths["/api/memories/topics"]
    assert "patch" in paths["/api/memories/topics/{topic_id}"]
    assert "delete" in paths["/api/memories/topics/{topic_id}"]
    assert "post" in paths["/api/memories/topics/{topic_id}/merge"]
    assert "post" in paths["/api/memories/graph/rebuild"]
