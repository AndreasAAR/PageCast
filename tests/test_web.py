"""Tests for the FastAPI Web UI and REST API."""

from pathlib import Path

from fastapi.testclient import TestClient

from pagecast.web.app import create_app


def test_web_ui_and_end_to_end_job(sample_epub: Path, tmp_path: Path) -> None:
    app = create_app(workspace_dir=tmp_path / "web_ws")
    client = TestClient(app)

    # Homepage renders with copyright disclaimer
    home = client.get("/")
    assert home.status_code == 200
    assert "Copyright Disclaimer" in home.text

    # Health check
    health = client.get("/api/health")
    assert health.status_code == 200
    assert "mock" in health.json()["engines"]

    # Inspect uploaded EPUB
    with sample_epub.open("rb") as f:
        inspect_res = client.post(
            "/api/inspect",
            files={"file": ("starlight.epub", f, "application/epub+zip")},
        )
    assert inspect_res.status_code == 200
    data = inspect_res.json()
    assert data["title"] == "The Starlight Compass"
    assert len(data["chapters"]) == 2
    upload_id = data["upload_id"]

    # Reject job without copyright confirmation
    rejected = client.post(
        "/api/jobs",
        json={"upload_id": upload_id, "engine": "mock", "copyright_confirmed": False},
    )
    assert rejected.status_code == 400

    # Start job with confirmation (TestClient runs BackgroundTasks synchronously before returning)
    started = client.post(
        "/api/jobs",
        json={
            "upload_id": upload_id,
            "engine": "mock",
            "output_format": "m4b",
            "chapters": "1",
            "copyright_confirmed": True,
        },
    )
    assert started.status_code == 200
    job_id = started.json()["job_id"]

    status = client.get(f"/api/jobs/{job_id}")
    assert status.status_code == 200
    body = status.json()
    assert body["status"] == "done"
    assert body["chapters_converted"] == 1
    assert body["download_url"] == f"/api/jobs/{job_id}/download"

    # Download finished audiobook
    dl = client.get(body["download_url"])
    assert dl.status_code == 200
    assert len(dl.content) > 1000
