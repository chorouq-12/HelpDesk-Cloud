import worker
from tests.conftest import FakeBody


class Att:
    def __init__(self, filename, content_type, key="k"):
        self.filename, self.content_type, self.object_key = filename, content_type, key


def test_clean_png(monkeypatch):
    monkeypatch.setattr(worker, "download_file", lambda k: FakeBody(b"\x89PNG\r\n\x1a\n" + b"0" * 10))
    status, sha, detail = worker.inspect(Att("a.png", "image/png"))
    assert status == "clean" and len(sha) == 64 and detail is None


def test_mismatched_content_is_rejected(monkeypatch):
    monkeypatch.setattr(worker, "download_file", lambda k: FakeBody(b"MZ\x90\x00 exe"))
    status, _, detail = worker.inspect(Att("photo.png", "image/png"))
    assert status == "rejected" and "incohérent" in detail


def test_forbidden_extension_rejected_without_download(monkeypatch):
    def boom(_):
        raise AssertionError("ne doit pas télécharger")

    monkeypatch.setattr(worker, "download_file", boom)
    assert worker.inspect(Att("virus.exe", "application/octet-stream"))[0] == "rejected"


def test_unknown_type_is_accepted(monkeypatch):
    monkeypatch.setattr(worker, "download_file", lambda k: FakeBody(b"du texte"))
    assert worker.inspect(Att("notes.txt", "text/plain"))[0] == "clean"
