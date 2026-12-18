"""Run the navigation flow in an installed Chromium browser without a driver."""
import os
from pathlib import Path
import shutil
import subprocess
import threading

from flask import request, send_file
import pytest
from werkzeug.serving import make_server

from tests.conftest import FakeResponse


def browser_executable():
    for name in ("chromium", "chromium-browser", "google-chrome", "msedge", "chrome"):
        if executable := shutil.which(name):
            return executable
    for variable in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        if root := os.environ.get(variable):
            for relative in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
                executable = Path(root) / relative
                if executable.is_file():
                    return str(executable)
    pytest.skip("Chromium, Chrome or Edge is required for the navigation browser test")


def test_navigation_in_browser(client, monkeypatch, tmp_path):
    browser = browser_executable()
    app = client.application
    session = app.service.github.session
    session.responses = [FakeResponse(status=404), FakeResponse({"full_name": "test/empty"}), FakeResponse([])]
    result = {}
    finished = threading.Event()
    for source, destination in (
        ("evaluation.json", "eval.json"),
        ("final_evaluation.json", "final_evaluation.json"),
    ):
        artifact = Path(app.root_path) / "data" / "results" / source
        if artifact.is_file():
            shutil.copyfile(artifact, tmp_path / destination)

    @app.get("/__browser_test")
    def runner():
        return '<iframe title="RepoLM" style="width:1100px;height:850px"></iframe><script src="/__browser_script"></script>'

    @app.get("/__browser_script")
    def script():
        return send_file(Path(__file__).with_name("navigation_browser.js"))

    @app.post("/__browser_result")
    def report():
        result.update(request.get_json())
        finished.set()
        return "", 204

    # The frame is same-origin and exists only for this test server.
    original_headers = app.after_request_funcs[None][0]

    def allow_test_frame(response):
        response = original_headers(response)
        policy = response.headers["Content-Security-Policy"]
        response.headers["Content-Security-Policy"] = policy.replace("frame-ancestors 'none'", "frame-ancestors 'self'")
        return response

    monkeypatch.setitem(app.after_request_funcs, None, [allow_test_frame])
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with (tmp_path / "browser.log").open("w+b") as log:
            process = subprocess.Popen([
                browser, "--headless=new", "--disable-gpu", "--no-first-run",
                f"--user-data-dir={tmp_path / 'profile'}",
                f"http://127.0.0.1:{server.server_port}/__browser_test",
            ], stdout=log, stderr=log)
            try:
                for _ in range(60):
                    if finished.wait(1) or process.poll() is not None:
                        break
                log.seek(0)
                assert finished.is_set(), log.read().decode(errors="replace")[-4000:]
                assert result.get("ok"), result
            finally:
                process.terminate()
                process.wait(timeout=10)
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
    assert len(session.calls) == 3, "Refresh and cached demo selections should avoid GitHub"
