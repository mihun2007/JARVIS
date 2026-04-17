import plistlib

from scripts.launch_agent import LABEL, launch_agent_payload, write_plist


def test_launch_agent_payload_runs_web_wake_mode():
    payload = launch_agent_payload()

    assert payload["Label"] == LABEL
    assert payload["ProgramArguments"][0] == "/bin/zsh"
    assert payload["ProgramArguments"][-1].endswith("run_jarvis_background.sh")
    assert payload["EnvironmentVariables"]["JARVIS_UI_MODE"] == "web"
    assert payload["EnvironmentVariables"]["JARVIS_WAKE_ENABLED"] == "true"
    assert payload["EnvironmentVariables"]["JARVIS_VOICE_ENABLED"] == "true"
    assert payload["RunAtLoad"] is True
    assert payload["KeepAlive"] is True


def test_write_plist(tmp_path):
    plist_path = tmp_path / "com.mihail.jarvis.plist"

    write_plist(plist_path)

    with plist_path.open("rb") as file:
        payload = plistlib.load(file)
    assert payload["Label"] == LABEL
