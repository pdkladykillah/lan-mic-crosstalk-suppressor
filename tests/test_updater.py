import hashlib
import http.server
import json
import threading

import pytest

from lan_mic_suppressor import updater
from lan_mic_suppressor.updater import Release, UpdateError

EXE, SUMS = updater.EXE_ASSET, updater.SUMS_ASSET


def release_json(tag="v0.9.0", draft=False, prerelease=False, assets=(EXE, SUMS), base="https://example.invalid"):
    return {
        "tag_name": tag,
        "draft": draft,
        "prerelease": prerelease,
        "html_url": f"{base}/release",
        "assets": [{"name": name, "browser_download_url": f"{base}/{name}"} for name in assets],
    }


def test_parse_version():
    assert updater.parse_version("v0.3.0") == (0, 3, 0)
    assert updater.parse_version("1.10.2") == (1, 10, 2)
    assert updater.parse_version("0.3") is None
    assert updater.parse_version("v1.0.0-beta") is None
    assert (0, 10, 0) > (0, 9, 1)


def test_pick_release():
    release = updater.pick_release(release_json(), current=(0, 3, 0))
    assert release.version == (0, 9, 0) and release.version_text == "0.9.0"
    assert release.exe_url.endswith(EXE) and release.sums_url.endswith(SUMS)
    assert updater.pick_release(release_json(tag="v0.3.0"), current=(0, 3, 0)) is None  # not newer
    assert updater.pick_release(release_json(draft=True), current=(0, 3, 0)) is None
    assert updater.pick_release(release_json(prerelease=True), current=(0, 3, 0)) is None
    assert updater.pick_release(release_json(assets=(EXE,)), current=(0, 3, 0)) is None


def test_parse_sums():
    digest = "a" * 64
    text = f"{'b' * 64}  other.txt\n{digest.upper()} *{EXE}\n"
    assert updater.parse_sums(text) == digest
    assert updater.parse_sums("not a hash  LanMicSuppressor.exe") is None


def test_swap_executable_and_cleanup(tmp_path):
    exe = tmp_path / EXE
    exe.write_bytes(b"old")
    new = updater.new_path(exe)
    new.write_bytes(b"new")
    updater.swap_executable(exe, new)
    assert exe.read_bytes() == b"new"
    assert updater.old_path(exe).read_bytes() == b"old"
    assert updater.cleanup_old(exe, attempts=1)
    assert not updater.old_path(exe).exists()


def test_swap_puts_the_old_program_back_when_the_move_fails(tmp_path):
    exe = tmp_path / EXE
    exe.write_bytes(b"old")
    with pytest.raises(OSError):
        updater.swap_executable(exe, tmp_path / "missing.new")
    assert exe.read_bytes() == b"old"


def test_https_is_required_without_the_test_override(monkeypatch):
    monkeypatch.delenv(updater.URL_OVERRIDE_ENV, raising=False)
    with pytest.raises(UpdateError):
        updater._check_scheme("http://example.invalid/x")
    updater._check_scheme("https://example.invalid/x")


# ---- end to end against a local server ----


class Files(http.server.BaseHTTPRequestHandler):
    routes: dict[str, bytes] = {}

    def do_GET(self):  # noqa: N802 (http.server API)
        body = self.routes.get(self.path)
        if body is None:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def server(monkeypatch):
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Files)
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv(updater.URL_OVERRIDE_ENV, f"{base}/latest")
    yield base
    httpd.shutdown()


def publish(base, payload: bytes, sums_digest: str | None = None):
    digest = sums_digest or hashlib.sha256(payload).hexdigest()
    Files.routes = {
        "/latest": json.dumps(release_json(base=base)).encode(),
        f"/{EXE}": payload,
        f"/{SUMS}": f"{digest}  {EXE}\n".encode(),
    }


def test_fetch_and_install(server, tmp_path):
    publish(server, b"new program" * 1000)
    release = updater.fetch_latest(current=(0, 3, 0))
    assert isinstance(release, Release) and release.version == (0, 9, 0)
    exe = tmp_path / EXE
    exe.write_bytes(b"old program")
    seen = []
    updater.install(release, exe, progress=seen.append, trial=None)
    assert exe.read_bytes() == b"new program" * 1000
    assert updater.old_path(exe).read_bytes() == b"old program"
    assert seen and seen[-1] == 1.0


def test_install_rejects_a_bad_checksum(server, tmp_path):
    publish(server, b"tampered", sums_digest="0" * 64)
    release = updater.fetch_latest(current=(0, 3, 0))
    exe = tmp_path / EXE
    exe.write_bytes(b"old program")
    with pytest.raises(UpdateError) as info:
        updater.install(release, exe, trial=None)
    assert info.value.code == "update.verify_failed"
    assert exe.read_bytes() == b"old program"
    assert not updater.new_path(exe).exists()


def test_install_keeps_the_old_program_when_windows_blocks_the_new_one(server, tmp_path):
    publish(server, b"new program")
    release = updater.fetch_latest(current=(0, 3, 0))
    exe = tmp_path / EXE
    exe.write_bytes(b"old program")

    def blocked(path):
        assert path == updater.new_path(exe)
        raise UpdateError("An Application Control policy has blocked this file", code="update.blocked")

    with pytest.raises(UpdateError) as info:
        updater.install(release, exe, trial=blocked)
    assert info.value.code == "update.blocked"
    assert exe.read_bytes() == b"old program"
    assert not updater.new_path(exe).exists()
    assert not updater.old_path(exe).exists()


def test_trial_run_reports_a_file_windows_will_not_start(tmp_path):
    fake = tmp_path / "not-a-program.exe"
    fake.write_bytes(b"not a program")
    with pytest.raises(UpdateError):
        updater.trial_run(fake)


def test_restart_puts_the_old_program_back_when_the_new_one_cannot_start(tmp_path):
    exe = tmp_path / EXE
    exe.write_bytes(b"not a program")  # Windows refuses to start it
    updater.old_path(exe).write_bytes(b"old program")
    assert updater.restart(exe) is False
    assert exe.read_bytes() == b"old program"
    assert not updater.old_path(exe).exists()


def test_unreachable_server_raises(monkeypatch):
    monkeypatch.setenv(updater.URL_OVERRIDE_ENV, "http://127.0.0.1:9/latest")  # discard port, nothing listens
    with pytest.raises(UpdateError):
        updater.fetch_latest(current=(0, 3, 0), timeout=2.0)


def test_up_to_date_returns_none(server):
    publish(server, b"x")
    assert updater.fetch_latest(current=(0, 9, 0)) is None
