from learning.gap_detector import IntentGapDetector
from learning.models import LearnedCommandProposal, LearnedStep
from learning.policy import LearningRiskPolicy
from learning.proposal_engine import ProposalEngine
from learning.registry import DuplicateLearnedCommandError, LearnedCommandRegistry
from learning.suggester import AutomationSuggester
from learning.teach_mode import DirectTeachMode
from memory.store import MemoryStore


def test_gap_detector_identifies_reusable_mode_request():
    detector = IntentGapDetector()

    assert detector.looks_reusable("Jarvis, enter business mode") is True
    assert detector.looks_reusable("what is a vector database?") is False


def test_proposal_engine_creates_business_mode_proposal():
    proposal = ProposalEngine().propose("Jarvis, enter business mode")

    assert proposal is not None
    assert proposal.command_name == "business mode"
    assert proposal.risk_level == "low"
    assert "open_url" in proposal.required_tools


def test_registry_persists_and_matches_learned_command(tmp_path):
    registry = LearnedCommandRegistry(tmp_path / "memory.sqlite3")
    proposal = LearnedCommandProposal(
        command_name="demo mode",
        description="Open demo workspace.",
        trigger_phrases=["demo mode", "start demo"],
        steps=[LearnedStep("open_browser", {})],
        required_tools=["open_browser"],
        risk_level="low",
        confidence=0.9,
        created_from_request="start demo mode",
    )

    saved = registry.save(proposal)
    matched = registry.find_by_trigger("start demo")
    registry.record_usage(saved.id, "start demo", "ok")

    assert matched is not None
    assert matched.command_name == "demo mode"
    assert registry.get_by_name("demo mode").use_count == 1
    assert registry.history(1)[0]["event_type"] == "executed"


def test_registry_rejects_duplicate_command_names(tmp_path):
    registry = LearnedCommandRegistry(tmp_path / "memory.sqlite3")
    first = LearnedCommandProposal(
        command_name="demo mode",
        description="Open demo workspace.",
        trigger_phrases=["demo mode"],
        steps=[LearnedStep("open_browser", {})],
        required_tools=["open_browser"],
        risk_level="low",
        confidence=0.9,
        created_from_request="start demo mode",
    )
    duplicate = LearnedCommandProposal(
        command_name="demo mode",
        description="Different definition should not overwrite.",
        trigger_phrases=["demo mode"],
        steps=[LearnedStep("open_url", {"url": "example.com"})],
        required_tools=["open_url"],
        risk_level="low",
        confidence=0.9,
        created_from_request="start demo mode",
    )

    registry.save(first)

    try:
        registry.save(duplicate)
    except DuplicateLearnedCommandError as exc:
        assert exc.existing_name == "demo mode"
    else:
        raise AssertionError("duplicate learned command was accepted")

    saved = registry.get_by_name("demo mode")
    assert saved is not None
    assert saved.steps[0].tool == "open_browser"


def test_registry_rejects_duplicate_trigger_phrases(tmp_path):
    registry = LearnedCommandRegistry(tmp_path / "memory.sqlite3")
    registry.save(
        LearnedCommandProposal(
            command_name="research mode",
            description="Open research workspace.",
            trigger_phrases=["research mode", "start research mode"],
            steps=[LearnedStep("open_browser", {})],
            required_tools=["open_browser"],
            risk_level="low",
            confidence=0.9,
            created_from_request="start research mode",
        )
    )

    try:
        registry.save(
            LearnedCommandProposal(
                command_name="deep research",
                description="Conflicting phrase.",
                trigger_phrases=["open research mode"],
                steps=[LearnedStep("open_url", {"url": "google.com"})],
                required_tools=["open_url"],
                risk_level="low",
                confidence=0.9,
                created_from_request="open research mode",
            )
        )
    except DuplicateLearnedCommandError as exc:
        assert exc.existing_name == "research mode"
    else:
        raise AssertionError("duplicate trigger phrase was accepted")


def test_registry_matches_polite_prefixed_trigger(tmp_path):
    registry = LearnedCommandRegistry(tmp_path / "memory.sqlite3")
    registry.save(
        LearnedCommandProposal(
            command_name="demo mode",
            description="Open demo workspace.",
            trigger_phrases=["demo mode"],
            steps=[LearnedStep("open_browser", {})],
            required_tools=["open_browser"],
            risk_level="low",
            confidence=0.9,
            created_from_request="start demo mode",
        )
    )

    matched = registry.find_by_trigger("Jarvis, please start my demo mode")

    assert matched is not None
    assert matched.command_name == "demo mode"


def test_proposal_engine_ignores_low_confidence_request():
    proposal = ProposalEngine().propose("Jarvis, open some random apps setup")

    assert proposal is None


def test_direct_teach_mode_parses_named_setup():
    request = DirectTeachMode().parse("Jarvis, save this setup as coding mode")

    assert request is not None
    assert request.command_name == "coding mode"


def test_direct_teach_mode_parses_romanian_open_apps_setup():
    request = DirectTeachMode().parse("Jarvis, salvează toate aplicațiile ca trading mode")

    assert request is not None
    assert request.command_name == "trading mode"


def test_direct_teach_mode_rejects_generic_name():
    valid, reason = DirectTeachMode().validate_name("setup")

    assert valid is False
    assert "generic" in reason


def test_policy_rejects_unknown_or_high_risk_tools():
    proposal = LearnedCommandProposal(
        command_name="danger",
        description="Dangerous action.",
        trigger_phrases=["danger"],
        steps=[LearnedStep("execute_python", {"code": "print(1)"})],
        required_tools=["execute_python"],
        risk_level="high",
        confidence=0.1,
        created_from_request="danger",
    )

    decision = LearningRiskPolicy().evaluate(proposal)

    assert decision.allowed is False
    assert decision.risk_level == "high"


def test_automation_suggester_flags_repeated_commands(tmp_path):
    memory = MemoryStore(tmp_path / "memory.sqlite3")
    for _ in range(3):
        memory.save_command_history("open youtube", "open_url", "ok", True)

    suggestion = AutomationSuggester(memory).suggestion()

    assert suggestion is not None
    assert "open youtube" in suggestion
