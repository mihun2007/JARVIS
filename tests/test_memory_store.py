from memory.store import MemoryStore


def test_memory_store_preferences_aliases_workflows_and_history(tmp_path):
    memory = MemoryStore(tmp_path / "memory.sqlite3")

    memory.save_preference("tone", "concise")
    memory.save_app_alias("notes", "Obsidian")
    memory.save_workflow_definition("editing apps", ["Cursor", "Spotify"])
    memory.save_learned_command("pauza", "close_app", {"app_name": "Spotify"})
    memory.save_command_history("open notes", "open_app", "Opened Obsidian.", True)

    assert memory.read_preference("tone") == "concise"
    assert memory.read_app_alias("notes") == "Obsidian"
    assert memory.fetch_workflow("editing apps")["steps"] == ["Cursor", "Spotify"]
    assert memory.fetch_learned_command("pauza")["tool_name"] == "close_app"
    assert memory.list_learned_commands()[0]["trigger"] == "pauza"
    assert memory.list_recent_commands(1)[0]["command"] == "open notes"
