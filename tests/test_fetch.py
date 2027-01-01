import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import fetch
import pytest

ROOT = Path(__file__).resolve().parent.parent
PDF = b"%PDF-1.7 pretend this is a change order"


@pytest.fixture
def site():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            body, status = (PDF, 200) if self.path == "/co.pdf" else (b"<html>access denied</html>", 200 if self.path == "/block" else 403)
            self.send_response(status)
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=lambda: server.serve_forever(poll_interval=0.02), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def test_fetch_keeps_going_when_a_host_says_no(site, tmp_path, capsys):
    good = hashlib.sha256(PDF).hexdigest()[:16]
    docs = [{"id": "ok", "url": f"{site}/co.pdf", "sha256": good}, {"id": "moved", "url": f"{site}/co.pdf", "sha256": "0" * 16},
            {"id": "denied", "url": f"{site}/nope.pdf", "sha256": good}, {"id": "blockpage", "url": f"{site}/block", "sha256": good}]
    (tmp_path / "manifest.json").write_text(json.dumps({"documents": docs}))
    assert fetch.main(tmp_path) == 0
    assert sorted(p.name for p in tmp_path.glob("*.pdf")) == ["moved.pdf", "ok.pdf"]
    log = capsys.readouterr().err
    assert "ok  fetched" in log and "moved  fetched, but it is not the file that was labelled" in log
    assert "denied  skipped: HTTPError" in log and "blockpage  skipped: ValueError: not a pdf" in log
    assert "2 of 4 documents" in log and "1 identical" in log
    fetch.main(tmp_path)  # a second run downloads nothing
    assert "ok  already here" in capsys.readouterr().err


def test_the_manifest_is_complete():
    entries = json.loads((ROOT / "samples" / "public" / "manifest.json").read_text())["documents"]
    assert len({e["id"] for e in entries}) == len(entries) >= 15
    for e in entries:
        assert e["url"].startswith("http") and len(e["sha256"]) == 64 and e["split"] in ("dev", "test")
