import subprocess

from tools.app_launcher import AppLauncher
from tools.browser_tools import BrowserTools
from tools.system_tools import SystemTools


def test_app_launcher_resolves_alias_and_opens(monkeypatch, tmp_path):
    registry = tmp_path / "apps.json"
    registry.write_text(
        '{"aliases": {"music": "Spotify"}, "work_setup": ["music"]}',
        encoding="utf-8",
    )

    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("tools.app_launcher.platform.system", lambda: "Darwin")
    monkeypatch.setattr("tools.app_launcher.subprocess.run", fake_run)

    launcher = AppLauncher(registry)
    result = launcher.open_app("music")

    assert result.success is True
    assert result.details["app"] == "Spotify"
    assert calls == [["open", "-a", "Spotify"]]


def test_app_launcher_returns_helpful_failure(monkeypatch, tmp_path):
    registry = tmp_path / "apps.json"
    registry.write_text('{"aliases": {}, "work_setup": []}', encoding="utf-8")

    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(command, 1, "", "Unable to find application")

    monkeypatch.setattr("tools.app_launcher.platform.system", lambda: "Darwin")
    monkeypatch.setattr("tools.app_launcher.subprocess.run", fake_run)

    launcher = AppLauncher(registry)
    result = launcher.open_app("Missing App")

    assert result.success is False
    assert "could not open Missing App" in result.message


def test_app_launcher_closes_app(monkeypatch, tmp_path):
    registry = tmp_path / "apps.json"
    registry.write_text(
        '{"aliases": {"chat": "Telegram"}, "work_setup": []}',
        encoding="utf-8",
    )
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("tools.app_launcher.platform.system", lambda: "Darwin")
    monkeypatch.setattr("tools.app_launcher.subprocess.run", fake_run)

    launcher = AppLauncher(registry)
    result = launcher.close_app("chat")

    assert result.success is True
    assert result.details["app"] == "Telegram"
    assert calls == [["osascript", "-e", 'tell application "Telegram" to quit']]


def test_browser_tools_validates_url(monkeypatch, tmp_path):
    launcher = AppLauncher(tmp_path / "missing.json")
    browser = BrowserTools(launcher)

    result = browser.open_url("file:///etc/passwd")

    assert result.success is False
    assert "http or https" in result.message


def test_browser_tools_rejects_spoken_phrase_as_url(tmp_path):
    launcher = AppLauncher(tmp_path / "missing.json")
    browser = BrowserTools(launcher)

    result = browser.open_url("inchide aplicatia telegram")

    assert result.success is False
    assert "http or https" in result.message


def test_browser_tools_opens_https_url(monkeypatch, tmp_path):
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("tools.browser_tools.platform.system", lambda: "Darwin")
    monkeypatch.setattr("tools.browser_tools.subprocess.run", fake_run)

    launcher = AppLauncher(tmp_path / "missing.json")
    browser = BrowserTools(launcher)
    result = browser.open_url("example.com")

    assert result.success is True
    assert result.details["url"] == "https://example.com"
    assert calls == [["open", "https://example.com"]]


def test_browser_tools_resolves_site_alias(monkeypatch, tmp_path):
    registry = tmp_path / "sites.json"
    registry.write_text(
        '{"aliases": {"youtube": "https://www.youtube.com"}}',
        encoding="utf-8",
    )
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("tools.browser_tools.platform.system", lambda: "Darwin")
    monkeypatch.setattr("tools.browser_tools.subprocess.run", fake_run)

    launcher = AppLauncher(tmp_path / "missing.json")
    browser = BrowserTools(launcher, site_registry_path=registry)
    result = browser.open_url("youtube")

    assert result.success is True
    assert result.details["url"] == "https://www.youtube.com"
    assert calls == [["open", "https://www.youtube.com"]]


def test_browser_tools_builds_youtube_search_url(tmp_path):
    launcher = AppLauncher(tmp_path / "missing.json")
    browser = BrowserTools(launcher)

    url = browser.youtube_search_url("bohemian rhapsody live")

    assert url == "https://www.youtube.com/results?search_query=bohemian+rhapsody+live"


def test_system_tools_raises_volume(monkeypatch):
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("tools.system_tools.platform.system", lambda: "Darwin")
    monkeypatch.setattr("tools.system_tools.subprocess.run", fake_run)

    result = SystemTools().adjust_volume("up")

    assert result.success is True
    assert "Raised" in result.message
    assert calls[0][0] == "osascript"


def test_system_tools_mutes_volume(monkeypatch):
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("tools.system_tools.platform.system", lambda: "Darwin")
    monkeypatch.setattr("tools.system_tools.subprocess.run", fake_run)

    result = SystemTools().adjust_volume("mute")

    assert result.success is True
    assert "Muted" in result.message
    assert "output muted" in calls[0][-1]


def test_system_tools_lowers_brightness(monkeypatch):
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("tools.system_tools.platform.system", lambda: "Darwin")
    monkeypatch.setattr("tools.system_tools.subprocess.run", fake_run)

    result = SystemTools().adjust_brightness("down")

    assert result.success is True
    assert "Lowered" in result.message
    assert "key code 145" in calls[0][-1]
