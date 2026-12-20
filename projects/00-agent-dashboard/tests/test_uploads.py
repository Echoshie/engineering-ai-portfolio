import os
import time

import pytest
from fastapi.testclient import TestClient

from backend import config, uploads
from backend.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path)
    return TestClient(app, base_url="http://127.0.0.1:8765")


def upload(client, name, body):
    return client.post("/api/uploads", params={"name": name}, content=body)


def test_upload_is_stored_and_found(client, tmp_path):
    saved = upload(client, "ölçüm.csv", b"a,b\n1,2\n").json()
    path = uploads.find(tmp_path, saved["id"])
    assert (saved["name"], saved["size"]) == ("ölçüm.csv", 8)
    assert path.read_bytes() == b"a,b\n1,2\n"
    assert str(path) in uploads.with_attachments("hi", [path])


@pytest.mark.parametrize("name, expected", [
    ("../../evil.py", "evil.py"),
    ("C:\\Windows\\x.txt", "x.txt"),
    ("a.txt:stream", "a.txt_stream"),
    ("con.txt", "_con.txt"),
    ("..", "file"),
])
def test_names_cannot_leave_the_folder(name, expected):
    assert uploads.safe_name(name) == expected


def test_rejects_unreadable_empty_and_large_files(client, tmp_path, monkeypatch):
    assert upload(client, "part.sldprt", b"\xd0\xcf\x00\x01").status_code == 400
    assert upload(client, "empty.txt", b"").status_code == 400
    assert upload(client, "photo.png", b"\x89PNG\x00").status_code == 200
    monkeypatch.setattr(uploads, "MAX_BYTES", 10)
    assert upload(client, "big.txt", b"x" * 11).status_code == 400
    assert len(list(tmp_path.iterdir())) == 1  # rejected files leave nothing behind


def test_chat_rejects_bad_file_ids(client):
    def post(files):
        return client.post("/api/chat", json={"agent": "main", "message": "hi", "files": files}).status_code
    assert post(["../../secret"]) == 422
    assert post(["0" * 32]) == 404
    assert post(["0" * 32] * 6) == 422


def test_old_uploads_are_removed(tmp_path):
    for name in ("old", "new"):
        (tmp_path / name).mkdir()
    past = time.time() - 8 * 86400
    os.utime(tmp_path / "old", (past, past))
    uploads.remove_old(tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["new"]
