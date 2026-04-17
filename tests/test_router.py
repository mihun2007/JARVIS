from app.config import Settings
from app.state import AppState
from brain.router import CommandRouter, Intent, IntentCategory
from memory.store import MemoryStore
from tools.file_writer import SafeFileWriter, SafeOutputResolver
from tools.result import ToolResult


class FakeAppLauncher:
    work_setup = ["browser", "code", "chat"]
    visible_apps = []

    def open_app(self, app_name):
        return ToolResult(True, f"Opened {app_name}.", {"target": app_name})

    def close_app(self, app_name):
        return ToolResult(True, f"Closed {app_name}.", {"target": app_name})

    def list_visible_apps(self):
        return list(self.visible_apps)


class FakeBrowserTools:
    def open_browser(self):
        return ToolResult(True, "Opened browser.", {"target": "browser"})

    def open_url(self, url):
        return ToolResult(True, f"Opened {url}.", {"url": url})

    def can_open_target(self, target):
        return target in {"youtube", "gmail"}

    def youtube_search_url(self, query):
        return f"https://www.youtube.com/results?search_query={query.replace(' ', '+')}"


class FakeWorkflowTools:
    def open_work_setup(self):
        return ToolResult(True, "Work setup opened.", {"opened": "browser, code, chat"})

    def open_workflow(self, name, targets):
        return ToolResult(True, f"{name} opened.", {"opened": ", ".join(targets)})

    def run_workflow(self, name):
        return ToolResult(True, f"{name} is ready.", {"workflow": name})

    def list_workflows(self):
        return [
            {
                "name": "coding_mode",
                "description": "Open coding tools.",
                "steps": "browser, Cursor, Telegram",
            }
        ]


class FakeSystemTools:
    def status(self):
        return "JARVIS local status"

    def adjust_volume(self, action, value=None):
        return ToolResult(True, f"Volume {action}.", {"action": action, "value": value})

    def adjust_brightness(self, action, value=None):
        return ToolResult(True, f"Brightness {action}.", {"action": action, "value": value})


def make_router(tmp_path):
    memory = MemoryStore(tmp_path / "memory.sqlite3")
    policy_path = tmp_path / "permissions.json"
    policy_path.write_text(
        '{"safe_tools": ["open_browser", "open_url", "open_app", "close_app", "adjust_volume", "adjust_brightness", "open_work_setup", "run_workflow", "create_document", "preview_document", "create_report", "preview_report", "save_text_file", "save_markdown_file", "save_docx_file"], "confirmation_required": [], "confirmation_exemptions": {"open_url": ["youtube", "gmail"]}, "blocked_tools": []}',
        encoding="utf-8",
    )
    state = AppState(
        settings=Settings(
            data_dir=tmp_path,
            permission_policy_path=policy_path,
        ),
        memory=memory,
    )
    return CommandRouter(
        state,
        app_launcher=FakeAppLauncher(),
        browser_tools=FakeBrowserTools(),
        workflow_tools=FakeWorkflowTools(),
        system_tools=FakeSystemTools(),
        file_writer=SafeFileWriter(
            SafeOutputResolver(data_dir=tmp_path / "data", home_dir=tmp_path / "home")
        ),
    )


def test_status_route(tmp_path):
    router = make_router(tmp_path)

    result = router.route("status")

    assert result.handled is True
    assert "JARVIS local status" in result.message


def test_memory_route(tmp_path):
    router = make_router(tmp_path)

    router.route("remember my favorite shell is zsh")
    result = router.route("memory")

    assert "my favorite shell is zsh" in result.message


def test_save_preference_route(tmp_path):
    router = make_router(tmp_path)

    result = router.route("remember preference tone = concise")

    assert "Preference saved" in result.message
    assert router.state.memory.read_preference("tone") == "concise"


def test_save_app_alias_route(tmp_path):
    router = make_router(tmp_path)

    result = router.route("remember app alias notes = Obsidian")

    assert "App alias saved" in result.message
    assert router.state.memory.read_app_alias("notes") == "Obsidian"


def test_remembered_workflow_route(tmp_path):
    router = make_router(tmp_path)
    router.route("remember my editing apps opens Cursor, Spotify")

    result = router.route("Jarvis, open my editing apps")

    assert result.intent == Intent.OPEN_WORK_SETUP
    assert result.category == IntentCategory.WORKFLOW_COMMAND
    assert result.details["opened"] == "Cursor, Spotify"


def test_command_history_is_saved(tmp_path):
    router = make_router(tmp_path)

    router.route("status")

    recent = router.state.memory.list_recent_commands(1)
    assert recent[0]["command"] == "status"
    assert recent[0]["success"] == 1


def test_open_browser_intent(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Jarvis, open browser")

    assert result.intent == Intent.OPEN_BROWSER
    assert result.category == IntentCategory.LOCAL_ACTION
    assert result.handled is True
    assert result.message == "Opened browser."


def test_open_url_intent(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Jarvis, open https://example.com")

    assert result.intent == Intent.OPEN_URL
    assert result.category == IntentCategory.LOCAL_ACTION
    assert result.details["url"] == "https://example.com"


def test_romanian_browser_site_alias_intent(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Jarvis, deschide în browser YouTube")

    assert result.intent == Intent.OPEN_URL
    assert result.category == IntentCategory.LOCAL_ACTION
    assert result.details["url"] == "youtube"
    assert result.handled is True


def test_romanian_song_opens_youtube_search(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Jarvis, deschide cântarea bohemian rhapsody pe YouTube")

    assert result.intent == Intent.OPEN_URL
    assert result.category == IntentCategory.LOCAL_ACTION
    assert result.handled is True
    assert result.details["url"] == "https://www.youtube.com/results?search_query=bohemian+rhapsody"


def test_open_app_intent(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Jarvis, open Spotify")

    assert result.intent == Intent.OPEN_APP
    assert result.category == IntentCategory.LOCAL_ACTION
    assert result.details["target"] == "Spotify"


def test_romanian_open_app_intent(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Jarvis, deschide aplicația Excel")

    assert result.intent == Intent.OPEN_APP
    assert result.category == IntentCategory.LOCAL_ACTION
    assert result.details["target"] == "Excel"


def test_romanian_close_app_intent_runs_without_confirmation(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Jarvis, închide aplicația Telegram")

    assert result.intent == Intent.CLOSE_APP
    assert result.category == IntentCategory.LOCAL_ACTION
    assert result.handled is True
    assert result.details["target"] == "Telegram"


def test_romanian_open_browser_intent(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Jarvis, deschide browserul")

    assert result.intent == Intent.OPEN_BROWSER
    assert result.category == IntentCategory.LOCAL_ACTION
    assert result.handled is True


def test_romanian_open_work_setup_intent(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Jarvis, pornește modul lucru")

    assert result.intent == Intent.OPEN_WORK_SETUP
    assert result.category == IntentCategory.WORKFLOW_COMMAND


def test_romanian_volume_up_intent(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Jarvis, ridică volumul")

    assert result.intent == Intent.ADJUST_VOLUME
    assert result.category == IntentCategory.LOCAL_ACTION
    assert result.details["action"] == "up"


def test_romanian_volume_set_intent(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Jarvis, setează volumul la 35%")

    assert result.intent == Intent.ADJUST_VOLUME
    assert result.details["action"] == "set"
    assert result.details["value"] == 35


def test_romanian_brightness_down_intent(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Jarvis, coboară luminozitatea")

    assert result.intent == Intent.ADJUST_BRIGHTNESS
    assert result.category == IntentCategory.LOCAL_ACTION
    assert result.details["action"] == "down"


def test_learned_command_maps_to_safe_tool(tmp_path):
    router = make_router(tmp_path)

    learned = router.route("învață comanda pauză = închide aplicația Spotify")
    approved = router.route("da")
    result = router.route("pauză")

    assert "Pot crea o comandă sigură" in learned.message
    assert "Am salvat" in approved.message
    assert "Preview pentru 'pauză'" in approved.message
    assert result.intent == Intent.OPEN_WORK_SETUP
    assert result.handled is True
    assert "Closed Spotify" in result.message


def test_unknown_reusable_request_creates_proposal_then_runs_after_approval(tmp_path):
    router = make_router(tmp_path)

    proposal = router.route("Jarvis, enter business mode")
    approved = router.route("da")
    result = router.route("business mode")

    assert "business mode" in proposal.message
    assert "Am salvat" in approved.message
    assert "Nu am executat-o încă" in approved.message
    assert result.intent == Intent.OPEN_WORK_SETUP
    assert result.handled is True
    assert "business mode" in result.details["command_name"]


def test_learned_command_can_be_deleted(tmp_path):
    router = make_router(tmp_path)
    router.route("Jarvis, enter business mode")
    router.route("da")

    deleted = router.route("șterge comanda business mode")
    result = router.route("business mode")

    assert "dezactivat" in deleted.message
    assert result.handled is False


def test_learning_history_is_reviewable(tmp_path):
    router = make_router(tmp_path)
    router.route("Jarvis, enter business mode")
    router.route("da")

    history = router.route("learning history")

    assert "proposal_created" in history.message or "created" in history.message


def test_direct_teach_mode_saves_recent_setup(tmp_path):
    router = make_router(tmp_path)

    router.route("Jarvis, open browser")
    router.route("Jarvis, open Spotify")
    saved = router.route("Jarvis, save this setup as morning mode")
    result = router.route("Jarvis, start morning mode")

    assert "Am salvat setupul curent" in saved.message
    assert result.intent == Intent.OPEN_WORK_SETUP
    assert result.handled is True
    assert "morning mode" in result.details["command_name"]


def test_learned_command_matches_underscore_name_from_realtime(tmp_path):
    router = make_router(tmp_path)

    router.route("Jarvis, open browser")
    router.route("Jarvis, save this setup as trading mode")
    result = router.route("trading_mode")

    assert result.intent == Intent.OPEN_WORK_SETUP
    assert result.handled is True
    assert result.details["command_name"] == "trading mode"


def test_direct_teach_mode_rejects_name_collision(tmp_path):
    router = make_router(tmp_path)

    router.route("Jarvis, open browser")
    saved = router.route("Jarvis, save this setup as morning mode")
    collision = router.route("Jarvis, save this setup as morning mode")

    assert "Am salvat" in saved.message
    assert collision.handled is False
    assert "deja folosit" in collision.message


def test_direct_teach_mode_requires_current_setup(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Jarvis, remember this as empty mode")

    assert result.handled is False
    assert "Nu văd niciun pas" in result.message


def test_direct_teach_mode_saves_visible_apps_when_no_steps(tmp_path):
    router = make_router(tmp_path)
    router.app_launcher.visible_apps = ["Google Chrome", "Cursor", "Telegram"]

    saved = router.route("Jarvis, salvează toate aplicațiile ca trading mode")
    result = router.route("Jarvis, preview trading mode")

    assert "Am salvat setupul curent" in saved.message
    assert "deschide Google Chrome" in saved.message
    assert "deschide Cursor" in result.message
    assert result.details["dry_run"] == "true"


def test_preview_learned_command_does_not_execute(tmp_path):
    router = make_router(tmp_path)

    router.route("Jarvis, open browser")
    router.route("Jarvis, save this setup as trading mode")
    preview = router.route("Jarvis, preview trading mode")

    assert preview.handled is False
    assert "Nu execut nimic încă" in preview.message
    assert "Tool: open_browser" in preview.message
    assert preview.details["dry_run"] == "true"


def test_preview_builtin_workflow_shows_tools_and_risk(tmp_path):
    router = make_router(tmp_path)

    preview = router.route("Jarvis, dry run coding mode")

    assert preview.handled is False
    assert "workflow built-in" in preview.message
    assert "Tool: open_browser" in preview.message
    assert "Risc: low" in preview.message


def test_open_work_setup_intent(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Jarvis, open my work apps")

    assert result.intent == Intent.OPEN_WORK_SETUP
    assert result.category == IntentCategory.WORKFLOW_COMMAND


def test_builtin_workflow_intent(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Jarvis, start coding mode")

    assert result.intent == Intent.OPEN_WORK_SETUP
    assert result.category == IntentCategory.WORKFLOW_COMMAND
    assert result.handled is True
    assert result.details["workflow"] == "coding_mode"


def test_general_question_intent(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Jarvis, what is a vector database?")

    assert result.intent == Intent.ANSWER_GENERAL_QUESTION
    assert result.category == IntentCategory.GENERAL_AI_QUESTION


def test_create_document_request_defaults_to_markdown(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Create a document about Porsche on my Desktop")

    assert result.intent == Intent.CREATE_DOCUMENT
    assert result.handled is True
    assert result.details["topic"] == "Porsche"
    assert result.details["file_type"] == "md"
    assert result.details["path"].endswith(".md")


def test_research_document_request_extracts_topic(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Search for information about Porsche and create a structured document on my Desktop")

    assert result.intent == Intent.CREATE_DOCUMENT
    assert result.handled is True
    assert result.details["topic"] == "Porsche"
    assert result.details["template"] == "car_product"


def test_preview_document_request_does_not_save(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Preview document about Porsche on my Desktop")

    assert result.intent == Intent.CREATE_DOCUMENT
    assert result.handled is True
    assert result.details["preview"] == "true"
    assert "Nu am salvat nimic" in result.message


def test_create_document_request_supports_docx(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Save research about the history of Ferrari as a docx document")

    assert result.intent == Intent.CREATE_DOCUMENT
    assert result.handled is True
    assert result.details["file_type"] == "docx"
    assert result.details["path"].endswith(".docx")


def test_create_rich_report_request_defaults_to_docx(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Research Porsche 911 GT3 RS and create a full report on my Desktop with images and charts")

    assert result.intent == Intent.CREATE_DOCUMENT
    assert result.handled is True
    assert result.details["topic"] == "Porsche 911 Gt3 Rs"
    assert result.details["file_type"] == "docx"
    assert result.details["images"] == "1"
    assert result.details["charts"] == "2"


def test_unsupported_intent(tmp_path):
    router = make_router(tmp_path)

    result = router.route("Jarvis, make it so")

    assert result.intent == Intent.UNSUPPORTED
    assert result.category == IntentCategory.UNSUPPORTED
    assert result.handled is False
