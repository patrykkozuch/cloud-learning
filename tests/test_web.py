from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloudlearn.config import Settings
from cloudlearn.web.app import create_app
from cloudlearn.web.routes.common import lesson_url


@pytest.fixture
def client(tmp_path: Path, course_root: Path) -> TestClient:
    settings = Settings(
        courses_dirs=str(course_root),
        data_dir=tmp_path / "data",
        workspaces_dir=tmp_path / "ws",
        runner_url="http://127.0.0.1:9",  # nothing listens there: the runner is "down"
        cloud_endpoint="",
        allowed_hosts="*",
        content_reload_interval=0,
    )
    with TestClient(create_app(settings), base_url="http://localhost") as c:
        yield c


def catalog(client: TestClient):
    return client.app.state.cl.catalog


def test_pages_render(client: TestClient):
    course = catalog(client).course("test")
    lesson = course.lessons[0]
    lab = course.labs[0]
    urls = [
        "/", "/courses", "/courses/test", lesson_url(course, lesson), "/review", "/review?course=test",
        "/courses/test/exam", "/labs", f"/courses/test/labs/{lab.id}", "/stats", "/achievements", "/notes",
        "/settings", "/courses/scaffolded",
    ]
    for url in urls:
        r = client.get(url)
        assert r.status_code == 200, (url, r.text[:2000])
        assert "<html" in r.text
    assert client.get("/courses/nope").status_code == 404
    assert client.get("/api/review/next?course=nope").status_code in (200, 404)


def test_review_flow_awards_xp(client: TestClient):
    # Nothing is queued until a lesson is completed: lessons first, then spaced review.
    assert client.get("/api/review/next", params={"course": "test"}).json()["item"] is None
    lesson = catalog(client).course("test").lessons[0]
    done = client.post("/api/lessons/complete", json={"course": "test", "lesson": lesson.id}).json()
    assert done["added"] > 0
    first = client.get("/api/review/next", params={"course": "test"}).json()
    item = first["item"]
    assert item is not None
    if item["kind"] == "card":
        body = {"item_id": item["id"], "rating": 3, "context": "review"}
    else:
        body = {"item_id": item["id"], "answer": [0], "confidence": "sure", "context": "review"}
    r = client.post("/api/answer", json=body)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["reward"]["xp"] > 0
    # Same-origin protection: a cross-site POST is refused.
    r = client.post("/api/answer", json=body, headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403


def test_lesson_flow(client: TestClient):
    course = catalog(client).course("test")
    lesson = course.lessons[0]
    pre = client.post("/api/lessons/test", json={"course": "test", "lesson": lesson.id, "phase": "pretest",
                                                 "answers": {"pre-1": [0]}})
    assert pre.status_code == 200, pre.text
    done = client.post("/api/lessons/complete", json={"course": "test", "lesson": lesson.id})
    assert done.status_code == 200, done.text
    assert done.json()["newly"] is True
    again = client.post("/api/lessons/complete", json={"course": "test", "lesson": lesson.id}).json()
    assert again["newly"] is False
    assert client.get(lesson_url(course, lesson)).status_code == 200


def test_exam_flow(client: TestClient):
    r = client.post("/courses/test/exam", follow_redirects=False)
    assert r.status_code == 303
    url = r.headers["location"]
    page = client.get(url)
    assert page.status_code == 200
    attempt = url.rsplit("/", 1)[1]
    submit = client.post(f"/api/exams/{attempt}/submit")
    assert submit.status_code == 200, submit.text
    assert client.get(url).status_code == 200  # the result page


def test_settings_export_import(client: TestClient):
    r = client.post("/api/settings", json={"daily_goal_xp": 80, "timezone": "Europe/Warsaw"})
    assert r.status_code == 200, r.text
    bad = client.post("/api/settings", json={"timezone": "Mars/Base"})
    assert bad.status_code == 422
    exported = client.get("/api/export")
    assert exported.status_code == 200
    assert client.post("/api/import", json=exported.json()).status_code == 200
    assert client.post("/api/reset", json={"confirm": "nope"}).status_code == 422


def test_runner_down_is_reported(client: TestClient):
    assert client.get("/api/runner/info").json()["up"] is False
    r = client.post("/api/labs/test/hello/init", json={})
    assert r.status_code == 502
    assert "runner" in r.json()["detail"].lower()


def test_course_assets_hide_solutions(client: TestClient, course_root: Path):
    lab = course_root / "test" / "labs" / "01-hello"
    (lab / "solution").mkdir()
    (lab / "solution" / "diagram.png").write_bytes(b"\x89PNG")
    (lab / "diagram.png").write_bytes(b"\x89PNG")
    assert client.get("/course-assets/test/labs/01-hello/diagram.png").status_code == 200
    assert client.get("/course-assets/test/labs/01-hello/solution/diagram.png").status_code == 404
    assert client.get("/course-assets/test/course.yaml").status_code == 404


def test_untrusted_host_is_refused(tmp_path: Path, course_root: Path):
    settings = Settings(courses_dirs=str(course_root), data_dir=tmp_path / "d", workspaces_dir=tmp_path / "w")
    with TestClient(create_app(settings), base_url="http://evil.example") as c:
        assert c.get("/").status_code == 400
