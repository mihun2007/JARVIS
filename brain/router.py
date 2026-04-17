"""Natural language command routing for the assistant prototype."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from app.state import AppState
from brain.openai_client import OpenAIResponsesClient
from brain.orchestrator import OpenAIOrchestrator
from brain.router_types import Intent, IntentCategory, RouteResult
from learning.gap_detector import IntentGapDetector
from learning.matcher import LearnedCommandMatcher
from learning.models import LearnedCommand, LearnedCommandProposal, LearnedStep
from learning.policy import LearningRiskPolicy
from learning.proposal_engine import MIN_PROPOSAL_CONFIDENCE, ProposalEngine
from learning.registry import DuplicateLearnedCommandError, LearnedCommandRegistry
from learning.suggester import AutomationSuggester
from learning.teach_mode import DirectTeachMode
from safety.audit_log import ActionAuditLog
from safety.policy import PermissionPolicy
from safety.tool_executor import SafeToolExecutor
from tools.app_launcher import AppLauncher
from tools.browser_tools import BrowserTools
from tools.document_generator import DocumentGenerator
from tools.file_writer import SafeFileWriter, SafeOutputResolver
from tools.report_generator import ReportGenerator
from tools.result import ToolResult
from tools.system_tools import SystemTools
from tools.workflow_tools import WorkflowTools


@dataclass(frozen=True)
class IntentMatch:
    """The deterministic routing decision for a user command."""

    intent: Intent
    category: IntentCategory
    app_name: Optional[str] = None
    url: Optional[str] = None
    workflow_name: Optional[str] = None
    workflow_steps: Optional[list[str]] = None
    system_action: Optional[str] = None
    system_value: Optional[int] = None
    document_topic: Optional[str] = None
    document_type: Optional[str] = None
    document_location: Optional[str] = None
    report_rich: bool = False
    report_include_images: bool = True
    report_include_charts: bool = True


class CommandRouter:
    """Route user text to local tools or future AI orchestration."""

    def __init__(
        self,
        state: AppState,
        app_launcher: Optional[AppLauncher] = None,
        browser_tools: Optional[BrowserTools] = None,
        workflow_tools: Optional[WorkflowTools] = None,
        system_tools: Optional[SystemTools] = None,
        file_writer: Optional[SafeFileWriter] = None,
        document_generator: Optional[DocumentGenerator] = None,
        report_generator: Optional[ReportGenerator] = None,
        openai_client: Optional[OpenAIResponsesClient] = None,
    ) -> None:
        self.state = state
        self.logger = logging.getLogger(__name__)
        self.app_launcher = app_launcher or AppLauncher(
            state.settings.app_registry_path,
            memory=state.memory,
        )
        self.browser_tools = browser_tools or BrowserTools(
            self.app_launcher,
            site_registry_path=state.settings.site_registry_path,
        )
        self.system_tools = system_tools or SystemTools()
        self.workflow_tools = workflow_tools or WorkflowTools(
            self.app_launcher,
            self.browser_tools,
            registry_path=state.settings.workflow_registry_path,
        )
        self.file_writer = file_writer or SafeFileWriter(
            SafeOutputResolver(state.settings.data_dir),
            log_path=state.settings.data_dir / "file_creations.jsonl",
        )
        self.document_generator = document_generator or DocumentGenerator(self.file_writer)
        self.report_generator = report_generator or ReportGenerator(self.file_writer)
        self.learning_registry = LearnedCommandRegistry(state.settings.data_dir / "memory.sqlite3")
        self.learning_registry.seed_examples()
        self.learned_matcher = LearnedCommandMatcher(self.learning_registry)
        self.learning_policy = LearningRiskPolicy()
        self.proposal_engine = ProposalEngine(self.learning_policy)
        self.teach_mode = DirectTeachMode(self.learning_policy)
        self.gap_detector = IntentGapDetector()
        self.automation_suggester = AutomationSuggester(state.memory)
        self.pending_learning_proposal: Optional[LearnedCommandProposal] = None
        self.pending_learned_execution: Optional[LearnedCommand] = None
        self.tool_executor = SafeToolExecutor(
            handlers={
                "open_browser": lambda: self.browser_tools.open_browser(),
                "open_url": self.browser_tools.open_url,
                "open_app": self.app_launcher.open_app,
                "close_app": self.app_launcher.close_app,
                "adjust_volume": self.system_tools.adjust_volume,
                "adjust_brightness": self.system_tools.adjust_brightness,
                "open_work_setup": lambda: self.workflow_tools.open_work_setup(),
                "run_workflow": self.workflow_tools.run_workflow,
                "save_text_file": self.file_writer.save_text_file,
                "save_markdown_file": self.file_writer.save_markdown_file,
                "save_docx_file": self.file_writer.save_docx_file,
                "create_document": self.document_generator.create_document,
                "preview_document": self._preview_document_tool,
                "create_report": self.report_generator.create_report,
                "preview_report": self._preview_report_tool,
            },
            policy=PermissionPolicy(state.settings.permission_policy_path),
            audit_log=ActionAuditLog(state.settings.data_dir / "actions.jsonl"),
        )
        self.openai_orchestrator = OpenAIOrchestrator(
            state=state,
            tool_handlers={
                "open_browser": self.browser_tools.open_browser,
                "open_url": self.browser_tools.open_url,
                "open_app": self.app_launcher.open_app,
                "close_app": self.app_launcher.close_app,
                "adjust_volume": self.system_tools.adjust_volume,
                "adjust_brightness": self.system_tools.adjust_brightness,
                "open_work_setup": self.workflow_tools.open_work_setup,
                "run_workflow": self.workflow_tools.run_workflow,
                "save_text_file": self.file_writer.save_text_file,
                "save_markdown_file": self.file_writer.save_markdown_file,
                "save_docx_file": self.file_writer.save_docx_file,
                "create_document": self.document_generator.create_document,
                "preview_document": self._preview_document_tool,
                "create_report": self.report_generator.create_report,
                "preview_report": self._preview_report_tool,
            },
            tool_executor=self.tool_executor.execute,
            client=openai_client,
        )

    def route(self, user_input: str) -> RouteResult:
        cleaned_input = user_input.strip()
        normalized = self._normalize(cleaned_input)

        if not normalized:
            return self._record_and_return(
                cleaned_input,
                self._unsupported("I am listening. Give me a command when ready."),
            )

        if self.pending_learned_execution is not None:
            command = self.pending_learned_execution
            if self._is_execution_approval(normalized, command):
                self.pending_learned_execution = None
                return self._record_and_return(
                    cleaned_input,
                    self._execute_learned_command(command, command.created_from_request, confirmed=True),
                )
            if self._is_rejection(normalized):
                self.pending_learned_execution = None
                return self._record_and_return(
                    cleaned_input,
                    RouteResult(
                        intent=Intent.UNSUPPORTED,
                        category=IntentCategory.LOCAL_ACTION,
                        message=f"Am anulat rularea comenzii '{command.command_name}'.",
                        details={"command_name": command.command_name},
                    ),
                )
            return self._record_and_return(
                cleaned_input,
                RouteResult(
                    intent=Intent.OPEN_WORK_SETUP,
                    category=IntentCategory.WORKFLOW_COMMAND,
                    message=(
                        f"Am o rulare cu risc mediu în așteptare pentru '{command.command_name}'. "
                        f"Spune 'rulează {command.command_name}' pentru confirmare sau 'nu' pentru anulare."
                    ),
                    handled=False,
                    details={"command_name": command.command_name},
                ),
            )

        if self.pending_learning_proposal is not None:
            proposal = self.pending_learning_proposal
            if self._is_approval_for_proposal(normalized, proposal):
                return self._record_and_return(
                    cleaned_input,
                    self._approve_pending_learning(cleaned_input),
                )
            if self._is_rejection(normalized):
                self.pending_learning_proposal = None
                self.learning_registry.record_event(
                    None,
                    "proposal_rejected",
                    proposal.created_from_request,
                    "user rejected proposal",
                )
                return self._record_and_return(
                    cleaned_input,
                    RouteResult(
                        intent=Intent.UNSUPPORTED,
                        category=IntentCategory.LOCAL_ACTION,
                        message="În regulă. Nu am salvat comanda propusă.",
                        details={"command_name": proposal.command_name},
                    ),
                )
            if normalized in {"details", "detalii", "arată detalii", "arata detalii"}:
                decision = self.learning_policy.evaluate(proposal)
                return self._record_and_return(
                    cleaned_input,
                    RouteResult(
                        intent=Intent.UNSUPPORTED,
                        category=IntentCategory.WORKFLOW_COMMAND,
                        message=self._format_learning_proposal(proposal, decision.reason),
                        handled=False,
                        details={"command_name": proposal.command_name},
                    ),
                )
            return self._record_and_return(
                cleaned_input,
                RouteResult(
                    intent=Intent.UNSUPPORTED,
                    category=IntentCategory.WORKFLOW_COMMAND,
                    message=(
                        f"Am o propunere în așteptare pentru '{proposal.command_name}'. "
                        f"Spune 'salvează {proposal.command_name}' ca să o salvez, "
                        "'detalii' ca să o vezi din nou sau 'nu' ca să o anulez."
                    ),
                    handled=False,
                    details={"command_name": proposal.command_name},
                ),
            )

        if normalized in {"help", "?"}:
            return self._record_and_return(
                cleaned_input,
                RouteResult(
                    intent=Intent.UNSUPPORTED,
                    category=IntentCategory.UNSUPPORTED,
                    message=self._help_text(),
                ),
            )

        if normalized in {"status", "system status"}:
            return self._record_and_return(
                cleaned_input,
                RouteResult(
                    intent=Intent.UNSUPPORTED,
                    category=IntentCategory.LOCAL_ACTION,
                    message=self.system_tools.status(),
                ),
            )

        document_preview = self._extract_document_preview_request(normalized)
        if document_preview is not None:
            topic, file_type, location, is_rich, include_images, include_charts = document_preview
            return self._record_and_return(
                cleaned_input,
                self._handle_report_preview(topic, file_type, location, include_images, include_charts)
                if is_rich
                else self._handle_document_preview(topic, file_type, location),
            )

        preview_target = self._extract_preview_target(normalized)
        if preview_target:
            return self._record_and_return(
                cleaned_input,
                self._handle_preview(preview_target),
            )

        teach_request = self.teach_mode.parse(cleaned_input)
        if teach_request is not None:
            return self._record_and_return(
                cleaned_input,
                self._handle_direct_teach(teach_request.command_name, cleaned_input),
            )

        if normalized.startswith(
            (
                "learn ",
                "teach ",
                "invata ",
                "învață ",
                "te rog invata ",
                "te rog învață ",
            )
        ):
            return self._record_and_return(
                cleaned_input,
                self._handle_learn(cleaned_input),
            )

        if normalized.startswith("remember "):
            return self._record_and_return(
                cleaned_input,
                self._handle_remember(cleaned_input),
            )

        if normalized in {"memory", "show memory", "notes"}:
            notes = self.state.memory.list_notes()
            if not notes:
                return self._record_and_return(
                    cleaned_input,
                    RouteResult(
                        intent=Intent.UNSUPPORTED,
                        category=IntentCategory.LOCAL_ACTION,
                        message="No local notes yet.",
                    ),
                )
            return self._record_and_return(
                cleaned_input,
                RouteResult(
                    intent=Intent.UNSUPPORTED,
                    category=IntentCategory.LOCAL_ACTION,
                    message="\n".join(f"- {note}" for note in notes),
                ),
            )

        if normalized in {"workflows", "show workflows", "list workflows"}:
            return self._record_and_return(
                cleaned_input,
                self._handle_list_workflows(),
            )

        if normalized in {"learned commands", "show learned commands", "comenzi invatate", "comenzi învățate"}:
            return self._record_and_return(
                cleaned_input,
                self._handle_list_learned_commands(),
            )

        if normalized in {"learned history", "learning history", "istoric comenzi invatate", "istoric comenzi învățate"}:
            return self._record_and_return(
                cleaned_input,
                self._handle_learning_history(),
            )

        if normalized.startswith(("delete learned command ", "sterge comanda ", "șterge comanda ")):
            return self._record_and_return(
                cleaned_input,
                self._handle_delete_learned_command(cleaned_input),
            )

        if normalized.startswith(("edit learned command ", "editeaza comanda ", "editează comanda ")):
            return self._record_and_return(
                cleaned_input,
                self._handle_edit_learned_command(cleaned_input),
            )

        local_match = self.classify(cleaned_input)
        if local_match.intent not in {
            Intent.ANSWER_GENERAL_QUESTION,
            Intent.UNSUPPORTED,
        }:
            return self._record_and_return(
                cleaned_input,
                self._handle(local_match, cleaned_input),
            )

        if local_match.intent == Intent.UNSUPPORTED and self.gap_detector.looks_reusable(cleaned_input):
            proposal_result = self._propose_learned_command(cleaned_input)
            if proposal_result is not None:
                return self._record_and_return(cleaned_input, proposal_result)

        ai_result = self.openai_orchestrator.respond(cleaned_input)
        if ai_result is not None:
            return self._record_and_return(cleaned_input, ai_result)

        result = self._handle(local_match, cleaned_input)
        return self._record_and_return(cleaned_input, result)

    def route_with_rules(self, user_input: str) -> RouteResult:
        """Deterministic fallback path when OpenAI is unavailable."""
        match = self.classify(user_input)
        return self._handle(match, user_input)

    def save_current_setup_as(self, command_name: str, user_input: str) -> RouteResult:
        """Explicit teach-mode entrypoint for UI and Realtime callers."""

        return self._handle_direct_teach(command_name, user_input)

    def preview_workflow_or_command(self, name: str) -> RouteResult:
        """Explicit dry-run entrypoint for UI and Realtime callers."""

        return self._handle_preview(name)

    def preview_document(self, topic: str, file_type: str = "md", location: str = "desktop") -> RouteResult:
        """Explicit document preview entrypoint for UI and Realtime callers."""

        return self._handle_document_preview(topic, file_type, location)

    def workflow_or_learned_command_exists(self, name: str) -> bool:
        normalized = self._normalize(name)
        spaced_name = normalized.replace("_", " ")
        if self.learning_registry.find_by_trigger(spaced_name) is not None:
            return True
        if self.state.memory.fetch_workflow(spaced_name) is not None:
            return True
        builtin_name = spaced_name.replace(" ", "_")
        known = {workflow["name"] for workflow in self.workflow_tools.list_workflows()}
        return builtin_name in known

    def _record_and_return(self, user_input: str, result: RouteResult) -> RouteResult:
        self.logger.info(
            "command=%r intent=%s category=%s handled=%s result=%r",
            user_input,
            result.intent.value,
            result.category.value,
            result.handled,
            result.message,
        )
        try:
            self.state.memory.save_command_history(
                command=user_input,
                intent=result.intent.value,
                result=result.message,
                success=result.handled,
            )
        except Exception as exc:
            self.logger.warning("could not save command history: %s", exc)
        self._capture_teachable_result(user_input, result)
        return result

    def _capture_teachable_result(self, user_input: str, result: RouteResult) -> None:
        """Keep a small local snapshot of the latest safe setup.

        Most local handlers capture exact steps before returning. This fallback
        exists for future AI/tool paths that return the same structured result
        without going through the deterministic handlers.
        """

        if not result.handled or not result.details:
            return
        if result.intent == Intent.OPEN_BROWSER:
            self._append_teachable_step(LearnedStep("open_browser", {}), user_input)
        elif result.intent == Intent.OPEN_URL and result.details.get("url"):
            self._append_teachable_step(
                LearnedStep("open_url", {"url": result.details["url"]}),
                user_input,
            )
        elif result.intent == Intent.OPEN_APP and result.details.get("target"):
            self._append_teachable_step(
                LearnedStep("open_app", {"app_name": result.details["target"]}),
                user_input,
            )

    def _set_teachable_steps(self, steps: list[LearnedStep], source_request: str) -> None:
        clean_steps = [step for step in steps if step.tool]
        if not clean_steps:
            return
        self.state.context["teachable_steps"] = [step.to_dict() for step in clean_steps[-8:]]
        self.state.context["teachable_source_request"] = source_request

    def _append_teachable_step(self, step: LearnedStep, source_request: str) -> None:
        current = self._current_teachable_steps()
        if current and current[-1] == step:
            self.state.context["teachable_source_request"] = source_request
            return
        current.append(step)
        self._set_teachable_steps(current[-8:], source_request)

    def _current_teachable_steps(self) -> list[LearnedStep]:
        raw_steps = self.state.context.get("teachable_steps", [])
        steps = []
        for raw_step in raw_steps:
            if isinstance(raw_step, LearnedStep):
                steps.append(raw_step)
            elif isinstance(raw_step, dict):
                steps.append(LearnedStep.from_dict(raw_step))
        return [step for step in steps if step.tool]

    def _visible_app_steps(self) -> list[LearnedStep]:
        apps = self.app_launcher.list_visible_apps()
        steps = []
        seen = set()
        for app_name in apps:
            key = self._normalize(app_name)
            if not key or key in seen:
                continue
            seen.add(key)
            steps.append(LearnedStep("open_app", {"app_name": app_name}))
        return steps

    def _direct_teach_steps(self) -> list[LearnedStep]:
        steps = []
        seen = set()
        for step in [*self._current_teachable_steps(), *self._visible_app_steps()]:
            key = (step.tool, tuple(sorted((step.arguments or {}).items())))
            if key in seen:
                continue
            seen.add(key)
            steps.append(step)
        return steps

    def _steps_from_workflow_targets(self, targets: list[str]) -> list[LearnedStep]:
        steps = []
        for target in targets:
            normalized = self._normalize(target)
            if normalized == "browser":
                steps.append(LearnedStep("open_browser", {}))
            else:
                steps.append(LearnedStep("open_app", {"app_name": target}))
        return steps

    def _steps_from_builtin_workflow(self, workflow_name: str) -> list[LearnedStep]:
        registry = getattr(self.workflow_tools, "registry", None)
        if registry is None:
            return []
        workflow = registry.get(workflow_name)
        if workflow is None:
            return []
        steps = []
        for step in workflow.steps:
            if step.tool == "open_browser":
                steps.append(LearnedStep("open_browser", {}))
            elif step.tool == "open_url" and step.url:
                steps.append(LearnedStep("open_url", {"url": step.url}))
            elif step.tool == "open_app" and step.app_name:
                steps.append(LearnedStep("open_app", {"app_name": step.app_name}))
        return steps

    def _direct_teach_name_collision(self, command_name: str) -> str | None:
        if self.learning_registry.find_conflict(command_name, [command_name]) is not None:
            return "o comandă învățată existentă"
        if self.state.memory.fetch_workflow(command_name) is not None:
            return "un workflow salvat în memorie"
        builtin_name = command_name.replace(" ", "_")
        known_workflows = {workflow["name"] for workflow in self.workflow_tools.list_workflows()}
        if builtin_name in known_workflows:
            return "un workflow built-in"
        return None

    def _describe_learned_step(self, step: LearnedStep) -> str:
        if step.tool == "open_browser":
            return "deschide browserul"
        if step.tool == "open_url":
            return f"deschide {step.arguments.get('url', 'url')}"
        if step.tool == "open_app":
            return f"deschide {step.arguments.get('app_name', 'aplicația')}"
        if step.tool == "run_workflow":
            return f"rulează workflow-ul {step.arguments.get('name', '')}".strip()
        return step.tool

    def _extract_preview_target(self, normalized: str) -> str:
        prefixes = (
            "preview ",
            "dry run ",
            "dry-run ",
            "show steps for ",
            "show me steps for ",
            "previzualizeaza ",
            "previzualizează ",
            "arata pasii pentru ",
            "arată pașii pentru ",
            "arata-mi pasii pentru ",
            "arată-mi pașii pentru ",
        )
        for prefix in prefixes:
            if normalized.startswith(prefix):
                return normalized[len(prefix) :].strip()
        return ""

    def _handle_preview(self, target_name: str) -> RouteResult:
        clean_name = self._normalize(target_name)
        if not clean_name:
            return self._unsupported("Spune-mi ce comandă sau workflow vrei să previzualizez.")

        learned_command = self.learning_registry.find_by_trigger(clean_name)
        if learned_command is not None:
            proposal = LearnedCommandProposal(
                command_name=learned_command.command_name,
                description=learned_command.description,
                trigger_phrases=learned_command.trigger_phrases,
                steps=learned_command.steps,
                required_tools=learned_command.required_tools,
                risk_level=learned_command.risk_level,
                confidence=learned_command.confidence,
                created_from_request=learned_command.created_from_request,
            )
            decision = self.learning_policy.evaluate(proposal)
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.WORKFLOW_COMMAND,
                message=self._format_dry_run_preview(
                    name=learned_command.command_name,
                    steps=learned_command.steps,
                    risk_level=decision.risk_level,
                    validation=decision.reason,
                    source="comandă învățată",
                    confidence=learned_command.confidence,
                ),
                handled=False,
                details={
                    "dry_run": "true",
                    "command_name": learned_command.command_name,
                    "risk": decision.risk_level,
                },
            )

        remembered = self.state.memory.fetch_workflow(clean_name)
        if remembered is not None:
            steps = self._steps_from_workflow_targets(remembered["steps"])
            proposal = LearnedCommandProposal(
                command_name=remembered["name"],
                description=remembered.get("description", "") or "Memory workflow.",
                trigger_phrases=[remembered["name"]],
                steps=steps,
                required_tools=self.learning_policy.required_tools(steps),
                risk_level="low",
                confidence=1.0,
                created_from_request="memory workflow preview",
            )
            decision = self.learning_policy.evaluate(proposal)
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.WORKFLOW_COMMAND,
                message=self._format_dry_run_preview(
                    name=remembered["name"],
                    steps=steps,
                    risk_level=decision.risk_level,
                    validation=decision.reason,
                    source="workflow din memorie",
                ),
                handled=False,
                details={"dry_run": "true", "workflow": remembered["name"], "risk": decision.risk_level},
            )

        builtin_name = clean_name.replace(" ", "_")
        steps = self._steps_from_builtin_workflow(builtin_name)
        source_name = builtin_name
        if not steps:
            listed = next(
                (
                    workflow
                    for workflow in self.workflow_tools.list_workflows()
                    if workflow["name"] == builtin_name
                ),
                None,
            )
            if listed:
                source_name = listed["name"]
                steps = self._steps_from_workflow_targets(
                    [part.strip() for part in listed["steps"].split(",") if part.strip()]
                )
        if steps:
            proposal = LearnedCommandProposal(
                command_name=source_name,
                description="Built-in workflow preview.",
                trigger_phrases=[source_name],
                steps=steps,
                required_tools=self.learning_policy.required_tools(steps),
                risk_level="low",
                confidence=1.0,
                created_from_request="built-in workflow preview",
            )
            decision = self.learning_policy.evaluate(proposal)
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.WORKFLOW_COMMAND,
                message=self._format_dry_run_preview(
                    name=source_name,
                    steps=steps,
                    risk_level=decision.risk_level,
                    validation=decision.reason,
                    source="workflow built-in",
                ),
                handled=False,
                details={"dry_run": "true", "workflow": source_name, "risk": decision.risk_level},
            )

        return RouteResult(
            intent=Intent.UNSUPPORTED,
            category=IntentCategory.WORKFLOW_COMMAND,
            message=f"Nu am găsit o comandă sau workflow numit '{clean_name}' pentru preview.",
            handled=False,
            details={"dry_run": "true", "target": clean_name},
        )

    def _format_dry_run_preview(
        self,
        name: str,
        steps: list[LearnedStep],
        risk_level: str,
        validation: str,
        source: str,
        confidence: float | None = None,
    ) -> str:
        step_lines = "\n".join(
            (
                f"{index}. {self._describe_learned_step(step)}\n"
                f"   Tool: {step.tool}\n"
                f"   Argumente: {step.arguments or {}}"
            )
            for index, step in enumerate(steps, start=1)
        )
        confidence_line = f"\nÎncredere: {confidence:.2f}." if confidence is not None else ""
        return (
            f"Preview pentru '{name}' ({source}). Nu execut nimic încă.\n"
            f"Pași:\n{step_lines}\n"
            f"Risc: {risk_level}.{confidence_line}\n"
            f"Validare: {validation}\n"
            f"Pentru execuție, spune: rulează {name}."
        )

    def classify(self, user_input: str) -> IntentMatch:
        """Classify user input with deterministic local rules.

        Future OpenAI integration:
        The Responses API can later augment this method by classifying ambiguous
        requests, extracting structured arguments, and selecting tool calls.
        Keep this rule-based layer as a fast local fallback.
        """
        normalized = self._normalize(user_input)

        learned_command = self.learned_matcher.match(user_input)
        if learned_command is not None:
            return IntentMatch(
                intent=Intent.OPEN_WORK_SETUP,
                category=IntentCategory.WORKFLOW_COMMAND,
                workflow_name=learned_command.command_name,
            )

        learned = self.state.memory.fetch_learned_command(normalized)
        if learned is not None:
            return self._intent_match_for_tool(
                learned["tool_name"],
                learned.get("arguments", {}),
            )

        remembered_workflow = self._find_remembered_workflow(normalized)
        if remembered_workflow is not None:
            return IntentMatch(
                intent=Intent.OPEN_WORK_SETUP,
                category=IntentCategory.WORKFLOW_COMMAND,
                workflow_name=remembered_workflow["name"],
                workflow_steps=remembered_workflow["steps"],
            )

        builtin_workflow = self._find_builtin_workflow(normalized)
        if builtin_workflow is not None:
            return IntentMatch(
                intent=Intent.OPEN_WORK_SETUP,
                category=IntentCategory.WORKFLOW_COMMAND,
                workflow_name=builtin_workflow,
            )

        if self._mentions_work_setup(normalized):
            return IntentMatch(
                intent=Intent.OPEN_WORK_SETUP,
                category=IntentCategory.WORKFLOW_COMMAND,
                workflow_name="work setup",
            )

        if self._mentions_browser(normalized):
            return IntentMatch(
                intent=Intent.OPEN_BROWSER,
                category=IntentCategory.LOCAL_ACTION,
            )

        volume_action = self._extract_volume_action(normalized)
        if volume_action:
            action, value = volume_action
            return IntentMatch(
                intent=Intent.ADJUST_VOLUME,
                category=IntentCategory.LOCAL_ACTION,
                system_action=action,
                system_value=value,
            )

        brightness_action = self._extract_brightness_action(normalized)
        if brightness_action:
            action, value = brightness_action
            return IntentMatch(
                intent=Intent.ADJUST_BRIGHTNESS,
                category=IntentCategory.LOCAL_ACTION,
                system_action=action,
                system_value=value,
            )

        youtube_search_url = self._extract_youtube_search_url(normalized)
        if youtube_search_url:
            return IntentMatch(
                intent=Intent.OPEN_URL,
                category=IntentCategory.LOCAL_ACTION,
                url=youtube_search_url,
            )

        url = self._extract_url(normalized)
        if url:
            return IntentMatch(
                intent=Intent.OPEN_URL,
                category=IntentCategory.LOCAL_ACTION,
                url=url,
            )

        document_request = self._extract_document_request(normalized)
        if document_request is not None:
            topic, file_type, location, is_rich, include_images, include_charts = document_request
            return IntentMatch(
                intent=Intent.CREATE_DOCUMENT,
                category=IntentCategory.LOCAL_ACTION,
                document_topic=topic,
                document_type=file_type,
                document_location=location,
                report_rich=is_rich,
                report_include_images=include_images,
                report_include_charts=include_charts,
            )

        app_name = self._extract_app_name(user_input)
        if app_name:
            return IntentMatch(
                intent=Intent.OPEN_APP,
                category=IntentCategory.LOCAL_ACTION,
                app_name=app_name,
            )

        close_app_name = self._extract_close_app_name(user_input)
        if close_app_name:
            return IntentMatch(
                intent=Intent.CLOSE_APP,
                category=IntentCategory.LOCAL_ACTION,
                app_name=close_app_name,
            )

        if self._looks_like_question(normalized):
            return IntentMatch(
                intent=Intent.ANSWER_GENERAL_QUESTION,
                category=IntentCategory.GENERAL_AI_QUESTION,
            )

        return IntentMatch(intent=Intent.UNSUPPORTED, category=IntentCategory.UNSUPPORTED)

    def _handle(self, match: IntentMatch, user_input: str) -> RouteResult:
        handlers = {
            Intent.OPEN_BROWSER: self._handle_open_browser,
            Intent.OPEN_URL: self._handle_open_url,
            Intent.OPEN_APP: self._handle_open_app,
            Intent.CLOSE_APP: self._handle_close_app,
            Intent.ADJUST_VOLUME: self._handle_adjust_volume,
            Intent.ADJUST_BRIGHTNESS: self._handle_adjust_brightness,
            Intent.CREATE_DOCUMENT: self._handle_create_document,
            Intent.OPEN_WORK_SETUP: self._handle_open_work_setup,
            Intent.ANSWER_GENERAL_QUESTION: self._handle_general_question,
            Intent.UNSUPPORTED: self._handle_unsupported,
        }
        return handlers[match.intent](match, user_input)

    def _handle_open_browser(self, match: IntentMatch, user_input: str) -> RouteResult:
        tool_result = self.tool_executor.execute(user_input, "open_browser")
        if tool_result.success:
            self._append_teachable_step(LearnedStep("open_browser", {}), user_input)
        return self.result_from_tool(tool_result, "open_browser")

    def _handle_open_url(self, match: IntentMatch, user_input: str) -> RouteResult:
        tool_result = self.tool_executor.execute(
            user_input,
            "open_url",
            {"url": match.url or ""},
        )
        if tool_result.success and match.url:
            self._append_teachable_step(LearnedStep("open_url", {"url": match.url}), user_input)
        return self.result_from_tool(tool_result, "open_url")

    def _handle_open_app(self, match: IntentMatch, user_input: str) -> RouteResult:
        app_name = match.app_name or "requested app"
        tool_result = self.tool_executor.execute(
            user_input,
            "open_app",
            {"app_name": app_name},
        )
        if tool_result.success and match.app_name:
            self._append_teachable_step(LearnedStep("open_app", {"app_name": match.app_name}), user_input)
        return self.result_from_tool(tool_result, "open_app")

    def _handle_close_app(self, match: IntentMatch, user_input: str) -> RouteResult:
        app_name = match.app_name or "requested app"
        tool_result = self.tool_executor.execute(
            user_input,
            "close_app",
            {"app_name": app_name},
        )
        return self.result_from_tool(tool_result, "close_app")

    def _handle_adjust_volume(self, match: IntentMatch, user_input: str) -> RouteResult:
        tool_result = self.tool_executor.execute(
            user_input,
            "adjust_volume",
            {
                "action": match.system_action or "",
                "value": match.system_value,
            },
        )
        return self.result_from_tool(tool_result, "adjust_volume")

    def _handle_adjust_brightness(self, match: IntentMatch, user_input: str) -> RouteResult:
        tool_result = self.tool_executor.execute(
            user_input,
            "adjust_brightness",
            {
                "action": match.system_action or "",
                "value": match.system_value,
            },
        )
        return self.result_from_tool(tool_result, "adjust_brightness")

    def _handle_create_document(self, match: IntentMatch, user_input: str) -> RouteResult:
        topic = match.document_topic or ""
        file_type = match.document_type or "md"
        location = match.document_location or "desktop"
        if match.report_rich:
            tool_result = self.tool_executor.execute(
                user_input,
                "create_report",
                {
                    "topic": topic,
                    "file_type": file_type,
                    "location": location,
                    "include_images": match.report_include_images,
                    "include_charts": match.report_include_charts,
                },
            )
            return self.result_from_tool(tool_result, "create_report")

        tool_result = self.tool_executor.execute(
            user_input,
            "create_document",
            {
                "topic": topic,
                "file_type": file_type,
                "location": location,
            },
        )
        result = self.result_from_tool(tool_result, "create_document")
        if result.handled:
            path = (result.details or {}).get("path", "")
            summary = (
                f"Am creat documentul structurat despre {topic}.\n"
                f"Format: .{file_type}\n"
                f"Locație cerută: {location}\n"
                f"Fișier salvat: {path}"
            )
            return RouteResult(
                intent=result.intent,
                category=result.category,
                message=f"{summary}\n{result.message}",
                handled=True,
                details=result.details,
            )
        return result

    def _handle_document_preview(self, topic: str, file_type: str, location: str) -> RouteResult:
        request = self.document_generator.prepare_request(topic, file_type, location)
        tool_result = self.document_generator.preview_document(request)
        return self.result_from_tool(tool_result, "create_document")

    def _handle_report_preview(
        self,
        topic: str,
        file_type: str,
        location: str,
        include_images: bool = True,
        include_charts: bool = True,
    ) -> RouteResult:
        tool_result = self.report_generator.preview_report(
            topic,
            file_type=file_type,
            location=location,
            include_images=include_images,
            include_charts=include_charts,
        )
        return self.result_from_tool(tool_result, "create_report")

    def _preview_document_tool(
        self,
        topic: str,
        file_type: str = "md",
        location: str = "desktop",
    ) -> ToolResult:
        request = self.document_generator.prepare_request(topic, file_type, location)
        return self.document_generator.preview_document(request)

    def _preview_report_tool(
        self,
        topic: str,
        file_type: str = "docx",
        location: str = "desktop",
        include_images: bool = True,
        include_charts: bool = True,
    ) -> ToolResult:
        return self.report_generator.preview_report(
            topic,
            file_type=file_type,
            location=location,
            include_images=include_images,
            include_charts=include_charts,
        )

    def _handle_open_work_setup(self, match: IntentMatch, user_input: str) -> RouteResult:
        learned_command = (
            self.learning_registry.get_by_name(match.workflow_name)
            if match.workflow_name
            else None
        )
        if learned_command is not None:
            return self._execute_learned_command(learned_command, user_input)

        if match.workflow_steps:
            tool_result = self.workflow_tools.open_workflow(
                match.workflow_name or "workflow",
                match.workflow_steps,
            )
            if tool_result.success:
                self._set_teachable_steps(
                    self._steps_from_workflow_targets(match.workflow_steps),
                    user_input,
                )
        elif match.workflow_name:
            tool_result = self.tool_executor.execute(
                user_input,
                "run_workflow",
                {"name": match.workflow_name},
            )
            if tool_result.success:
                self._set_teachable_steps(
                    self._steps_from_builtin_workflow(match.workflow_name)
                    or [LearnedStep("run_workflow", {"name": match.workflow_name})],
                    user_input,
                )
        else:
            tool_result = self.tool_executor.execute(user_input, "open_work_setup")
            if tool_result.success:
                self._set_teachable_steps(
                    self._steps_from_builtin_workflow("work_mode")
                    or [LearnedStep("run_workflow", {"name": "work_mode"})],
                    user_input,
                )
        return self.result_from_tool(tool_result, match.workflow_name and "run_workflow" or "open_work_setup")

    def _execute_learned_command(
        self,
        command: LearnedCommand,
        user_input: str,
        confirmed: bool = False,
    ) -> RouteResult:
        proposal_view = LearnedCommandProposal(
            command_name=command.command_name,
            description=command.description,
            trigger_phrases=command.trigger_phrases,
            steps=command.steps,
            required_tools=command.required_tools,
            risk_level=command.risk_level,
            confidence=command.confidence,
            created_from_request=command.created_from_request,
        )
        decision = self.learning_policy.evaluate(proposal_view)
        if not decision.allowed or decision.risk_level == "high":
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.UNSUPPORTED,
                message=(
                    f"Nu rulez comanda învățată '{command.command_name}'. "
                    f"Politica de siguranță a blocat-o: {decision.reason}"
                ),
                handled=False,
                details={"command_name": command.command_name, "risk": decision.risk_level},
            )
        if command.confidence < MIN_PROPOSAL_CONFIDENCE:
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.UNSUPPORTED,
                message=(
                    f"Nu rulez comanda învățată '{command.command_name}' deoarece are "
                    f"încredere prea mică ({command.confidence:.2f}). Te rog creeaz-o din nou "
                    "cu pași mai clari."
                ),
                handled=False,
                details={"command_name": command.command_name, "confidence": str(command.confidence)},
            )

        effective_risk = decision.risk_level
        step_messages = []
        step_details = {}
        success = True
        for index, step in enumerate(command.steps, start=1):
            tool_result = self.tool_executor.execute(
                user_input,
                step.tool,
                step.arguments,
                confirmed=confirmed or effective_risk in {"low", "medium"},
            )
            step_messages.append(f"{index}. {step.tool}: {tool_result.message}")
            step_details[f"step_{index}"] = tool_result.message
            if tool_result.requires_confirmation:
                success = False
                message = (
                    f"Comanda învățată '{command.command_name}' are nevoie de confirmare "
                    f"pentru pasul {index}: {tool_result.message}"
                )
                self.learning_registry.record_usage(command.id, user_input, message)
                return RouteResult(
                    intent=Intent.OPEN_WORK_SETUP,
                    category=IntentCategory.WORKFLOW_COMMAND,
                    message=message,
                    handled=False,
                    details={
                        "command_name": command.command_name,
                        "risk": effective_risk,
                        **step_details,
                    },
                )
            if not tool_result.success:
                success = False

        message = (
            f"Am rulat comanda învățată '{command.command_name}'."
            if success
            else f"Am rulat parțial comanda învățată '{command.command_name}'."
        )
        full_result = f"{message}\n" + "\n".join(step_messages)
        self.learning_registry.record_usage(command.id, user_input, full_result)
        if success:
            self._set_teachable_steps(command.steps, user_input)
        return RouteResult(
            intent=Intent.OPEN_WORK_SETUP,
            category=IntentCategory.WORKFLOW_COMMAND,
            message=full_result,
            handled=success,
            details={
                "command_name": command.command_name,
                "risk": effective_risk,
                "use_count": str(command.use_count + 1),
                **step_details,
            },
        )

    def result_from_tool(self, tool_result: ToolResult, tool_name: str) -> RouteResult:
        intent, category = self._intent_for_tool(tool_name)
        return RouteResult(
            intent=intent,
            category=category,
            message=tool_result.message,
            handled=tool_result.success,
            details=tool_result.details,
        )

    def _intent_for_tool(self, tool_name: str) -> tuple[Intent, IntentCategory]:
        if tool_name == "open_browser":
            return Intent.OPEN_BROWSER, IntentCategory.LOCAL_ACTION
        if tool_name == "open_url":
            return Intent.OPEN_URL, IntentCategory.LOCAL_ACTION
        if tool_name == "open_app":
            return Intent.OPEN_APP, IntentCategory.LOCAL_ACTION
        if tool_name == "close_app":
            return Intent.CLOSE_APP, IntentCategory.LOCAL_ACTION
        if tool_name == "adjust_volume":
            return Intent.ADJUST_VOLUME, IntentCategory.LOCAL_ACTION
        if tool_name == "adjust_brightness":
            return Intent.ADJUST_BRIGHTNESS, IntentCategory.LOCAL_ACTION
        if tool_name in {"create_document", "create_report", "save_text_file", "save_markdown_file", "save_docx_file"}:
            return Intent.CREATE_DOCUMENT, IntentCategory.LOCAL_ACTION
        if tool_name in {"open_work_setup", "run_workflow"}:
            return Intent.OPEN_WORK_SETUP, IntentCategory.WORKFLOW_COMMAND
        return Intent.UNSUPPORTED, IntentCategory.UNSUPPORTED

    def _handle_general_question(self, match: IntentMatch, user_input: str) -> RouteResult:
        # Future OpenAI integration:
        # Send the user question to the OpenAI Responses API here. Tool schemas
        # from brain.tools_schema can be supplied when model-assisted tool use is
        # enabled.
        return RouteResult(
            intent=match.intent,
            category=match.category,
            message=(
                "That is a general question. The AI answer path is not connected yet."
            ),
            details={"question": user_input},
        )

    def _handle_direct_teach(self, command_name: str, user_input: str) -> RouteResult:
        is_valid, validation_result = self.teach_mode.validate_name(command_name)
        if not is_valid:
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.WORKFLOW_COMMAND,
                message=(
                    f"Nu pot salva comanda cu acest nume. {validation_result} "
                    "Exemplu bun: 'business mode' sau 'editing setup'."
                ),
                handled=False,
                details={"command_name": command_name},
            )

        clean_name = validation_result
        collision = self._direct_teach_name_collision(clean_name)
        if collision is not None:
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.WORKFLOW_COMMAND,
                message=(
                    f"Nu pot salva '{clean_name}' deoarece numele este deja folosit de {collision}. "
                    "Alege un nume mai specific."
                ),
                handled=False,
                details={"command_name": clean_name, "collision": collision},
            )

        steps = self._direct_teach_steps()
        if not steps:
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.WORKFLOW_COMMAND,
                message=(
                    "Nu văd niciun pas sau nicio aplicație vizibilă de salvat acum. "
                    "Deschide aplicațiile dorite sau cere-mi să le deschid, apoi spune din nou "
                    f"'Jarvis, save this setup as {clean_name}'."
                ),
                handled=False,
                details={"command_name": clean_name},
            )

        proposal = self.teach_mode.proposal_from_steps(clean_name, steps, user_input)
        if proposal is None:
            return self._unsupported("Nu am putut construi o comandă sigură din setupul curent.")

        decision = self.learning_policy.evaluate(proposal)
        proposal = LearnedCommandProposal(
            command_name=proposal.command_name,
            description=proposal.description,
            trigger_phrases=proposal.trigger_phrases,
            steps=proposal.steps,
            required_tools=proposal.required_tools,
            risk_level=decision.risk_level,
            confidence=proposal.confidence,
            created_from_request=proposal.created_from_request,
        )
        if not decision.allowed:
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.WORKFLOW_COMMAND,
                message=f"Nu pot salva acest setup. {decision.reason}",
                handled=False,
                details={"command_name": clean_name, "risk": decision.risk_level},
            )

        try:
            command = self.learning_registry.save(proposal)
        except DuplicateLearnedCommandError as exc:
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.WORKFLOW_COMMAND,
                message=(
                    f"Nu pot salva '{clean_name}' deoarece intră în conflict cu "
                    f"'{exc.existing_name}' prin fraza '{exc.conflict_value}'."
                ),
                handled=False,
                details={
                    "command_name": clean_name,
                    "conflict": exc.existing_name,
                    "conflict_value": exc.conflict_value,
                },
            )

        source_request = self.state.context.get("teachable_source_request", "setup curent")
        self._set_teachable_steps(command.steps, user_input)
        self.learning_registry.record_event(
            command.id,
            "direct_teach_created",
            user_input,
            f"captured from: {source_request}",
        )
        step_lines = "\n".join(
            f"- {index}. {self._describe_learned_step(step)}"
            for index, step in enumerate(command.steps, start=1)
        )
        return RouteResult(
            intent=Intent.UNSUPPORTED,
            category=IntentCategory.WORKFLOW_COMMAND,
            message=(
                f"Am salvat setupul curent ca '{command.command_name}'.\n"
                f"Îl voi recunoaște după: {', '.join(command.trigger_phrases)}.\n"
                f"Pași salvați:\n{step_lines}"
            ),
            details={
                "command_name": command.command_name,
                "risk": command.risk_level,
                "steps": str(len(command.steps)),
            },
        )

    def _propose_learned_command(self, user_input: str) -> Optional[RouteResult]:
        proposal = self.proposal_engine.propose(user_input)
        if proposal is None:
            return None

        decision = self.learning_policy.evaluate(proposal)
        conflict = self.learning_registry.find_conflict(
            proposal.command_name,
            proposal.trigger_phrases,
        )
        self.learning_registry.record_event(
            None,
            "proposal_created",
            user_input,
            f"{proposal.command_name} risk={decision.risk_level} allowed={decision.allowed}",
        )
        if conflict is not None:
            existing_name, conflict_value = conflict
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.WORKFLOW_COMMAND,
                message=(
                    f"Nu salvez o comandă nouă pentru '{proposal.command_name}' deoarece seamănă "
                    f"cu comanda existentă '{existing_name}' prin fraza '{conflict_value}'. "
                    "Poți edita frazele comenzii existente sau alege un nume mai specific."
                ),
                handled=False,
                details={
                    "command_name": proposal.command_name,
                    "conflict": existing_name,
                    "conflict_value": conflict_value,
                },
            )
        if not decision.allowed:
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.UNSUPPORTED,
                message=(
                    "Am identificat o comandă posibil reutilizabilă, dar nu o pot salva automat. "
                    f"{decision.reason}"
                ),
                handled=False,
                details={"command_name": proposal.command_name, "risk": decision.risk_level},
            )

        self.pending_learning_proposal = proposal
        return RouteResult(
            intent=Intent.UNSUPPORTED,
            category=IntentCategory.WORKFLOW_COMMAND,
            message=self._format_learning_proposal(proposal, decision.reason),
            handled=False,
            details={
                "command_name": proposal.command_name,
                "risk": proposal.risk_level,
                "confidence": str(proposal.confidence),
            },
        )

    def _approve_pending_learning(self, user_input: str) -> RouteResult:
        proposal = self.pending_learning_proposal
        self.pending_learning_proposal = None
        if proposal is None:
            return self._unsupported("Nu am nicio propunere de comandă de aprobat.")

        try:
            command = self.learning_registry.save(proposal)
        except DuplicateLearnedCommandError as exc:
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.WORKFLOW_COMMAND,
                message=(
                    f"Nu am salvat '{proposal.command_name}' deoarece intră în conflict cu "
                    f"'{exc.existing_name}' prin fraza '{exc.conflict_value}'. "
                    "Alege un nume sau o frază declanșatoare mai specifică."
                ),
                handled=False,
                details={
                    "command_name": proposal.command_name,
                    "conflict": exc.existing_name,
                    "conflict_value": exc.conflict_value,
                },
            )
        message = (
            f"Am salvat comanda '{command.command_name}'. "
            "O voi recunoaște data viitoare după frazele propuse. Nu am executat-o încă."
        )
        preview = self._handle_preview(command.command_name)
        message = f"{message}\n{preview.message}"

        return RouteResult(
            intent=Intent.UNSUPPORTED,
            category=IntentCategory.LOCAL_ACTION,
            message=message,
            details={
                "command_name": command.command_name,
                "risk": command.risk_level,
                "triggers": ", ".join(command.trigger_phrases),
            },
        )

    def _format_learning_proposal(
        self,
        proposal: LearnedCommandProposal,
        policy_reason: str,
    ) -> str:
        steps = "\n".join(
            f"- {index}. {step.tool} {step.arguments}"
            for index, step in enumerate(proposal.steps, start=1)
        )
        triggers = ", ".join(proposal.trigger_phrases)
        return (
            f"Nu am încă o comandă salvată pentru '{proposal.command_name}'.\n"
            "Pot crea o comandă sigură declarativă. Nu voi salva cod Python și nu voi rula scripturi arbitrare.\n"
            f"Descriere: {proposal.description}\n"
            f"Fraze declanșatoare: {triggers}\n"
            f"Tool-uri necesare: {', '.join(proposal.required_tools)}\n"
            f"Pași:\n{steps}\n"
            f"Risc: {proposal.risk_level}. Încredere: {proposal.confidence:.2f}.\n"
            f"Politică: {policy_reason}\n"
            f"Spune 'salvează {proposal.command_name}' ca să o salvez sau 'nu' ca să o ignor."
        )

    def _handle_remember(self, user_input: str) -> RouteResult:
        payload = user_input.strip()[len("remember ") :].strip()
        normalized_payload = self._normalize(payload)

        if normalized_payload.startswith("preference "):
            key_value = payload[len("preference ") :].strip()
            key, value = self._split_key_value(key_value)
            if key and value:
                self.state.memory.save_preference(key, value)
                return RouteResult(
                    intent=Intent.UNSUPPORTED,
                    category=IntentCategory.LOCAL_ACTION,
                    message=f"Preference saved: {key}.",
                    details={"preference": key, "value": value},
                )

        if normalized_payload.startswith("app alias "):
            key_value = payload[len("app alias ") :].strip()
            alias, app_name = self._split_key_value(key_value)
            if alias and app_name:
                self.state.memory.save_app_alias(alias, app_name)
                return RouteResult(
                    intent=Intent.UNSUPPORTED,
                    category=IntentCategory.LOCAL_ACTION,
                    message=f"App alias saved: {alias} opens {app_name}.",
                    details={"alias": alias, "app": app_name},
                )

        workflow = self._parse_workflow_memory(payload)
        if workflow is not None:
            name, steps = workflow
            self.state.memory.save_workflow_definition(name, steps)
            preview_steps = self._steps_from_workflow_targets(steps)
            preview = self._format_dry_run_preview(
                name=name,
                steps=preview_steps,
                risk_level="low",
                validation="Workflow salvat în memorie. Pașii folosesc tool-uri locale permise.",
                source="workflow nou salvat",
            )
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.LOCAL_ACTION,
                message=f"Workflow saved: {name}.\n{preview}",
                details={"workflow": name, "steps": ", ".join(steps)},
            )

        self.state.memory.add_note(payload)
        return RouteResult(
            intent=Intent.UNSUPPORTED,
            category=IntentCategory.LOCAL_ACTION,
            message="Noted. I saved that locally.",
        )

    def _handle_learn(self, user_input: str) -> RouteResult:
        payload = self._strip_learn_prefix(user_input)
        if self._normalize(payload) in {
            "cum sa inchizi o aplicatie",
            "cum să închizi o aplicație",
            "cum sa inchizi aplicatii",
            "cum să închizi aplicații",
            "to close an app",
        }:
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.LOCAL_ACTION,
                message=(
                    "Am învățat comanda sigură pentru închiderea aplicațiilor. "
                    "Spune: Jarvis, închide aplicația Telegram. Voi cere confirmare înainte."
                ),
            )

        trigger, action_text = self._split_learning_payload(payload)
        if not trigger or not action_text:
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.UNSUPPORTED,
                message=(
                    "Pot învăța comenzi sigure în forma: "
                    "învață comanda pauză = închide aplicația Spotify."
                ),
                handled=False,
            )

        action_match = self.classify(action_text)
        learned = self._learnable_tool_payload(action_match)
        if learned is None:
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.UNSUPPORTED,
                message=(
                    "Nu pot învăța acea acțiune încă. Pot învăța doar comenzi care se traduc "
                    "în tool-uri sigure: open_app, close_app, open_url, adjust_volume, "
                    "adjust_brightness sau run_workflow."
                ),
                handled=False,
            )

        tool_name, arguments = learned
        proposal = LearnedCommandProposal(
            command_name=trigger,
            description=action_text,
            trigger_phrases=[trigger],
            steps=[self._learned_step(tool_name, arguments)],
            required_tools=[tool_name],
            risk_level="low",
            confidence=0.9,
            created_from_request=user_input,
        )
        decision = self.learning_policy.evaluate(proposal)
        proposal = LearnedCommandProposal(
            command_name=proposal.command_name,
            description=proposal.description,
            trigger_phrases=proposal.trigger_phrases,
            steps=proposal.steps,
            required_tools=proposal.required_tools,
            risk_level=decision.risk_level,
            confidence=proposal.confidence,
            created_from_request=proposal.created_from_request,
        )
        if not decision.allowed:
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.UNSUPPORTED,
                message=f"Nu pot salva această comandă. {decision.reason}",
                handled=False,
                details={"trigger": trigger, "risk": decision.risk_level},
            )
        conflict = self.learning_registry.find_conflict(
            proposal.command_name,
            proposal.trigger_phrases,
        )
        if conflict is not None:
            existing_name, conflict_value = conflict
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.WORKFLOW_COMMAND,
                message=(
                    f"Nu pot salva '{proposal.command_name}' deoarece există deja o comandă "
                    f"compatibilă: '{existing_name}' prin fraza '{conflict_value}'."
                ),
                handled=False,
                details={
                    "trigger": trigger,
                    "conflict": existing_name,
                    "conflict_value": conflict_value,
                },
            )
        self.pending_learning_proposal = proposal
        return RouteResult(
            intent=Intent.UNSUPPORTED,
            category=IntentCategory.WORKFLOW_COMMAND,
            message=self._format_learning_proposal(proposal, decision.reason),
            handled=False,
            details={"trigger": trigger, "tool": tool_name, "risk": decision.risk_level},
        )

    def _handle_list_workflows(self) -> RouteResult:
        workflows = self.state.memory.list_workflows()
        builtin_workflows = self.workflow_tools.list_workflows()
        if not workflows and not builtin_workflows:
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.LOCAL_ACTION,
                message="No remembered workflows yet.",
            )

        lines = [
            f"- {workflow['name']}: {', '.join(workflow['steps'])}"
            for workflow in workflows
        ]
        lines.extend(
            f"- {workflow['name']}: {workflow['steps']}"
            for workflow in builtin_workflows
        )
        return RouteResult(
            intent=Intent.UNSUPPORTED,
            category=IntentCategory.LOCAL_ACTION,
            message="\n".join(lines),
        )

    def _handle_list_learned_commands(self) -> RouteResult:
        registry_commands = self.learning_registry.list_all()
        legacy_commands = self.state.memory.list_learned_commands()
        if not registry_commands and not legacy_commands:
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.LOCAL_ACTION,
                message="Nu am comenzi învățate încă.",
            )

        lines = [
            (
                f"- {command.command_name}: triggers={command.trigger_phrases}; "
                f"tools={command.required_tools}; risc={command.risk_level}; "
                f"folosiri={command.use_count}; enabled={command.enabled}"
            )
            for command in registry_commands
        ]
        lines.extend(
            f"- {command['trigger']}: {command['tool_name']} {command['arguments']}"
            for command in legacy_commands
        )
        return RouteResult(
            intent=Intent.UNSUPPORTED,
            category=IntentCategory.LOCAL_ACTION,
            message="\n".join(lines),
        )

    def _handle_learning_history(self) -> RouteResult:
        events = self.learning_registry.history(20)
        if not events:
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.LOCAL_ACTION,
                message="Nu există istoric pentru comenzi învățate.",
            )
        lines = [
            (
                f"- {event['created_at']}: {event['event_type']} "
                f"{event.get('command_name') or ''} -> {event.get('result') or ''}"
            )
            for event in events
        ]
        return RouteResult(
            intent=Intent.UNSUPPORTED,
            category=IntentCategory.LOCAL_ACTION,
            message="\n".join(lines),
        )

    def _handle_delete_learned_command(self, user_input: str) -> RouteResult:
        command_name = self._strip_any_prefix(
            user_input,
            ("delete learned command ", "sterge comanda ", "șterge comanda "),
        )
        if not command_name:
            return self._unsupported("Spune ce comandă învățată să șterg.")
        deleted = self.learning_registry.delete(command_name)
        if not deleted:
            return self._unsupported(f"Nu am găsit comanda învățată '{command_name}'.")
        return RouteResult(
            intent=Intent.UNSUPPORTED,
            category=IntentCategory.LOCAL_ACTION,
            message=f"Am dezactivat comanda învățată '{command_name}'.",
            details={"command_name": command_name},
        )

    def _handle_edit_learned_command(self, user_input: str) -> RouteResult:
        payload = self._strip_any_prefix(
            user_input,
            ("edit learned command ", "editeaza comanda ", "editează comanda "),
        )
        lowered = payload.lower()
        marker = " triggers "
        if marker not in lowered:
            return self._unsupported(
                "Pot edita trigger-ele așa: editează comanda business mode triggers business, afaceri."
            )
        index = lowered.find(marker)
        command_name = payload[:index].strip()
        triggers = [
            trigger.strip()
            for trigger in payload[index + len(marker) :].replace(" și ", ",").split(",")
            if trigger.strip()
        ]
        try:
            updated = self.learning_registry.update_triggers(command_name, triggers)
        except DuplicateLearnedCommandError as exc:
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.LOCAL_ACTION,
                message=(
                    f"Nu pot actualiza frazele pentru '{command_name}'. Fraza "
                    f"'{exc.conflict_value}' este deja folosită de '{exc.existing_name}'."
                ),
                handled=False,
                details={
                    "command_name": command_name,
                    "conflict": exc.existing_name,
                    "conflict_value": exc.conflict_value,
                },
            )
        if not updated:
            return self._unsupported(f"Nu am putut edita comanda '{command_name}'.")
        return RouteResult(
            intent=Intent.UNSUPPORTED,
            category=IntentCategory.LOCAL_ACTION,
            message=f"Am actualizat frazele pentru '{command_name}'.",
            details={"command_name": command_name, "triggers": ", ".join(triggers)},
        )

    def _handle_unsupported(self, match: IntentMatch, user_input: str) -> RouteResult:
        suggestion = self.automation_suggester.suggestion()
        message = "I cannot route that locally yet."
        if suggestion:
            message = f"{message}\n{suggestion}"
        return self._unsupported(message)

    def _is_approval(self, normalized: str) -> bool:
        return normalized in {
            "yes",
            "y",
            "confirm",
            "approve",
            "save it",
            "run it",
            "da",
            "confirm",
            "aprob",
            "salveaza",
            "salvează",
        }

    def _is_approval_for_proposal(
        self,
        normalized: str,
        proposal: LearnedCommandProposal,
    ) -> bool:
        command_name = self._normalize(proposal.command_name)
        return self._is_approval(normalized) or normalized in {
            f"save {command_name}",
            f"approve {command_name}",
            f"salveaza {command_name}",
            f"salvează {command_name}",
            f"da salveaza {command_name}",
            f"da salvează {command_name}",
        }

    def _is_execution_approval(
        self,
        normalized: str,
        command: LearnedCommand,
    ) -> bool:
        command_name = self._normalize(command.command_name)
        return self._is_approval(normalized) or normalized in {
            f"run {command_name}",
            f"execute {command_name}",
            f"ruleaza {command_name}",
            f"rulează {command_name}",
            f"porneste {command_name}",
            f"pornește {command_name}",
            f"da ruleaza {command_name}",
            f"da rulează {command_name}",
        }

    def _is_rejection(self, normalized: str) -> bool:
        return normalized in {"no", "n", "cancel", "nu", "anuleaza", "anulează"}

    def _strip_any_prefix(self, user_input: str, prefixes: tuple[str, ...]) -> str:
        stripped = self._strip_jarvis_prefix(user_input.strip())
        lowered = stripped.lower()
        for prefix in prefixes:
            if lowered.startswith(prefix):
                return stripped[len(prefix) :].strip()
        return ""

    def _legacy_handle_list_learned_commands(self) -> RouteResult:
        commands = self.state.memory.list_learned_commands()
        if not commands:
            return RouteResult(
                intent=Intent.UNSUPPORTED,
                category=IntentCategory.LOCAL_ACTION,
                message="Nu am comenzi învățate încă.",
            )

        lines = [
            f"- {command['trigger']}: {command['tool_name']} {command['arguments']}"
            for command in commands
        ]
        return RouteResult(
            intent=Intent.UNSUPPORTED,
            category=IntentCategory.LOCAL_ACTION,
            message="\n".join(lines),
        )

    def _unsupported(self, message: str) -> RouteResult:
        return RouteResult(
            intent=Intent.UNSUPPORTED,
            category=IntentCategory.UNSUPPORTED,
            message=message,
            handled=False,
        )

    def _normalize(self, user_input: str) -> str:
        normalized = user_input.strip().lower().replace("_", " ").replace("-", " ")
        for prefix in ("jarvis,", "jarvis"):
            if normalized.startswith(prefix):
                normalized = normalized[len(prefix) :].strip()
        return " ".join(normalized.split())

    def _mentions_work_setup(self, normalized: str) -> bool:
        work_phrases = {
            "open my work apps",
            "open work apps",
            "start work setup",
            "open work setup",
            "setup work",
            "start my workday",
            "start workday",
            "deschide aplicatiile de lucru",
            "deschide aplicațiile de lucru",
            "deschide aplicatiile mele de lucru",
            "deschide aplicațiile mele de lucru",
            "porneste modul lucru",
            "pornește modul lucru",
            "porneste setup de lucru",
            "pornește setup de lucru",
        }
        return normalized in work_phrases or (
            "work" in normalized
            and any(word in normalized for word in {"apps", "setup", "workday"})
        ) or (
            "lucru" in normalized
            and any(word in normalized for word in {"aplicatii", "aplicații", "setup", "modul"})
        )

    def _find_remembered_workflow(self, normalized: str) -> Optional[dict]:
        workflow_name = self._extract_workflow_name(normalized)
        if not workflow_name:
            return None
        return self.state.memory.fetch_workflow(workflow_name)

    def _find_builtin_workflow(self, normalized: str) -> Optional[str]:
        workflow_name = self._extract_workflow_name(normalized) or normalized
        workflow_name = workflow_name.replace(" ", "_")
        known = {workflow["name"] for workflow in self.workflow_tools.list_workflows()}
        if workflow_name in known:
            return workflow_name
        return None

    def _extract_workflow_name(self, normalized: str) -> Optional[str]:
        prefixes = (
            "open my ",
            "start my ",
            "launch my ",
            "deschide ",
            "deschide-mi ",
            "porneste ",
            "pornește ",
            "lanseaza ",
            "lansează ",
            "open ",
            "start ",
            "launch ",
        )
        for prefix in prefixes:
            if normalized.startswith(prefix):
                candidate = normalized[len(prefix) :].strip()
                if candidate:
                    return candidate
        return None

    def _mentions_browser(self, normalized: str) -> bool:
        return normalized in {
            "open browser",
            "open the browser",
            "launch browser",
            "launch the browser",
            "start browser",
            "start the browser",
            "deschide browser",
            "deschide browserul",
            "deschide navigatorul",
            "porneste browser",
            "pornește browser",
            "porneste browserul",
            "pornește browserul",
            "lanseaza browser",
            "lansează browser",
        }

    def _extract_url(self, normalized: str) -> Optional[str]:
        prefixes = (
            "open in browser ",
            "open on browser ",
            "open url ",
            "open website ",
            "open site ",
            "go to ",
            "visit ",
            "deschide in browser ",
            "deschide în browser ",
            "deschide pe browser ",
            "deschide in navigator ",
            "deschide în navigator ",
            "deschide url ",
            "deschide website ",
            "deschide site ",
            "intra pe ",
            "intră pe ",
            "mergi pe ",
            "deschide ",
            "open ",
        )
        candidate = normalized
        for prefix in prefixes:
            if normalized.startswith(prefix):
                candidate = normalized[len(prefix) :].strip()
                break

        if candidate.startswith(("http://", "https://")):
            return candidate

        if "." in candidate and " " not in candidate:
            return candidate

        can_open = getattr(self.browser_tools, "can_open_target", None)
        if callable(can_open) and can_open(candidate):
            return candidate

        return None

    def _extract_document_request(self, normalized: str) -> Optional[tuple[str, str, str, bool, bool, bool]]:
        if normalized.startswith(("preview ", "dry run ", "dry-run ")):
            return None
        if not any(word in normalized for word in {"document", "file", "fisier", "fișier", "report", "raport"}):
            return None
        if not any(word in normalized for word in {"search", "research", "create", "make", "save", "scrie", "creeaza", "creează"}):
            return None

        file_type = self._extract_document_type(normalized)
        location = self._extract_document_location(normalized)
        is_rich = self._extract_rich_report_requested(normalized)
        if is_rich and file_type == "md" and not any(word in normalized for word in {"markdown", ".md", " md "}):
            file_type = "docx"
        include_images = not any(phrase in normalized for phrase in {"without images", "fara imagini", "fără imagini"})
        include_charts = not any(phrase in normalized for phrase in {"without charts", "fara charts", "fără charts", "fara grafice", "fără grafice"})
        topic = ""

        about_markers = (
            "information about ",
            "research about ",
            "document about ",
            "report about ",
            "raport despre ",
            "file about ",
            "despre ",
            "about ",
        )
        for marker in about_markers:
            if marker in normalized:
                topic = normalized.split(marker, 1)[1]
                break
        if not topic:
            prefixes = (
                "create a document ",
                "create document ",
                "create a full report ",
                "create full report ",
                "create a report ",
                "create report ",
                "research ",
                "make a structured file ",
                "make a report ",
                "make a file ",
                "save research ",
                "creeaza raport ",
                "creează raport ",
                "creeaza document ",
                "creează document ",
                "scrie document ",
            )
            for prefix in prefixes:
                if normalized.startswith(prefix):
                    topic = normalized[len(prefix) :]
                    break

        topic = self._clean_document_topic(topic)
        if not topic:
            return None
        return topic, file_type, location, is_rich, include_images, include_charts

    def _extract_document_preview_request(self, normalized: str) -> Optional[tuple[str, str, str, bool, bool, bool]]:
        prefixes = ("preview ", "dry run ", "dry-run ", "previzualizeaza ", "previzualizează ")
        stripped = ""
        for prefix in prefixes:
            if normalized.startswith(prefix):
                stripped = normalized[len(prefix) :]
                break
        if not stripped:
            return None
        if not any(word in stripped for word in {"document", "file", "fisier", "fișier", "report", "raport"}):
            return None
        request = self._extract_document_request(f"create {stripped}")
        return request

    def _extract_rich_report_requested(self, normalized: str) -> bool:
        return any(
            phrase in normalized
            for phrase in {
                "report",
                "raport",
                "full report",
                "complete report",
                "rich report",
                "raport complet",
                "raport detaliat",
                "with images",
                "with charts",
                "with statistics",
                "cu imagini",
                "cu grafice",
                "cu statistici",
                "well-designed layout",
                "layout",
            }
        )

    def _extract_document_type(self, normalized: str) -> str:
        if any(word in normalized for word in {"docx", "word document", "word file"}):
            return "docx"
        if any(word in normalized for word in {"pdf", ".pdf"}):
            return "pdf"
        if any(word in normalized for word in {"txt", "text file", "plain text"}):
            return "txt"
        if any(word in normalized for word in {"markdown", ".md", " md "}):
            return "md"
        return "md"

    def _extract_document_location(self, normalized: str) -> str:
        if any(phrase in normalized for phrase in {"documents", "documente"}):
            return "documents"
        if any(phrase in normalized for phrase in {"jarvis output", "jarvis outputs", "output folder"}):
            return "jarvis"
        return "desktop"

    def _clean_document_topic(self, topic: str) -> str:
        return self.document_generator.topic_extractor.clean(topic)

    def _extract_youtube_search_url(self, normalized: str) -> Optional[str]:
        prefixes = (
            "deschide in youtube ",
            "deschide în youtube ",
            "deschide pe youtube ",
            "pune pe youtube ",
            "cauta pe youtube ",
            "caută pe youtube ",
            "cauta in youtube ",
            "caută în youtube ",
            "deschide cantarea ",
            "deschide cântarea ",
            "deschide cintecul ",
            "deschide cântecul ",
            "deschide melodia ",
            "pune cantarea ",
            "pune cântarea ",
            "pune cintecul ",
            "pune cântecul ",
            "pune melodia ",
            "play song ",
            "play the song ",
            "play music ",
            "open song ",
            "open the song ",
            "open youtube song ",
            "search youtube for ",
            "search on youtube ",
        )
        query = ""
        for prefix in prefixes:
            if normalized.startswith(prefix):
                query = normalized[len(prefix) :].strip()
                break

        if not query:
            return None

        suffixes = (
            " pe youtube",
            " in youtube",
            " în youtube",
            " on youtube",
            " youtube",
        )
        for suffix in suffixes:
            if query.endswith(suffix):
                query = query[: -len(suffix)].strip()
                break

        if not query or query in {"youtube", "music", "muzica", "muzică"}:
            return None

        builder = getattr(self.browser_tools, "youtube_search_url", None)
        if callable(builder):
            return builder(query)
        return f"https://www.youtube.com/results?search_query={query.replace(' ', '+')}"

    def _extract_volume_action(self, normalized: str) -> Optional[tuple[str, Optional[int]]]:
        if any(
            phrase in normalized
            for phrase in {
                "mute",
                "mute volume",
                "mute the volume",
                "opreste sunetul",
                "oprește sunetul",
                "inchide sunetul",
                "închide sunetul",
                "da pe mut",
                "dă pe mut",
            }
        ):
            return "mute", None

        if any(
            phrase in normalized
            for phrase in {
                "unmute",
                "unmute volume",
                "unmute the volume",
                "porneste sunetul",
                "pornește sunetul",
                "scoate de pe mut",
            }
        ):
            return "unmute", None

        level = self._extract_percent(normalized)
        if level is not None and any(
            word in normalized
            for word in {"volume", "volum", "volumul", "sunet", "sunetul"}
        ):
            return "set", level

        if any(
            phrase in normalized
            for phrase in {
                "volume up",
                "turn up volume",
                "turn the volume up",
                "raise volume",
                "raise the volume",
                "increase volume",
                "increase the volume",
                "ridica volumul",
                "ridică volumul",
                "mareste volumul",
                "mărește volumul",
                "creste volumul",
                "crește volumul",
                "da volumul mai tare",
                "dă volumul mai tare",
                "da mai tare",
                "dă mai tare",
            }
        ):
            return "up", None

        if any(
            phrase in normalized
            for phrase in {
                "volume down",
                "turn down volume",
                "turn the volume down",
                "lower volume",
                "lower the volume",
                "decrease volume",
                "decrease the volume",
                "coboara volumul",
                "coboară volumul",
                "scade volumul",
                "redu volumul",
                "da volumul mai incet",
                "dă volumul mai încet",
                "da mai incet",
                "dă mai încet",
            }
        ):
            return "down", None

        return None

    def _extract_brightness_action(self, normalized: str) -> Optional[tuple[str, Optional[int]]]:
        if any(
            phrase in normalized
            for phrase in {
                "brightness up",
                "turn up brightness",
                "raise brightness",
                "increase brightness",
                "ridica luminozitatea",
                "ridică luminozitatea",
                "mareste luminozitatea",
                "mărește luminozitatea",
                "creste luminozitatea",
                "crește luminozitatea",
                "fa ecranul mai luminos",
                "fă ecranul mai luminos",
            }
        ):
            return "up", None

        if any(
            phrase in normalized
            for phrase in {
                "brightness down",
                "turn down brightness",
                "lower brightness",
                "decrease brightness",
                "coboara luminozitatea",
                "coboară luminozitatea",
                "scade luminozitatea",
                "redu luminozitatea",
                "fa ecranul mai intunecat",
                "fă ecranul mai întunecat",
            }
        ):
            return "down", None

        return None

    def _extract_percent(self, normalized: str) -> Optional[int]:
        words = normalized.replace("%", " %").split()
        for index, word in enumerate(words):
            if word == "%" and index > 0 and words[index - 1].isdigit():
                return max(0, min(100, int(words[index - 1])))
            if word.endswith("%") and word[:-1].isdigit():
                return max(0, min(100, int(word[:-1])))
            if word.isdigit() and 0 <= int(word) <= 100:
                return int(word)
        return None

    def _extract_app_name(self, user_input: str) -> Optional[str]:
        normalized = self._normalize(user_input)
        prefixes = (
            "open app ",
            "open application ",
            "open ",
            "launch ",
            "start ",
            "deschide aplicatia ",
            "deschide aplicația ",
            "deschide app ",
            "deschide ",
            "porneste aplicatia ",
            "pornește aplicația ",
            "porneste ",
            "pornește ",
            "lanseaza aplicatia ",
            "lansează aplicația ",
            "lanseaza ",
            "lansează ",
        )
        raw_input = self._strip_jarvis_prefix(user_input.strip())
        for prefix in prefixes:
            if normalized.startswith(prefix):
                raw_app = raw_input[len(prefix) :].strip()
                if raw_app and raw_app.lower() not in {
                    "browser",
                    "the browser",
                    "browserul",
                    "navigatorul",
                    "my work apps",
                    "aplicatiile de lucru",
                    "aplicațiile de lucru",
                }:
                    return raw_app
        return None

    def _extract_close_app_name(self, user_input: str) -> Optional[str]:
        normalized = self._normalize(user_input)
        prefixes = (
            "close app ",
            "close application ",
            "close ",
            "quit app ",
            "quit application ",
            "quit ",
            "inchide aplicatia ",
            "închide aplicația ",
            "inchide aplicația ",
            "închide aplicatia ",
            "inchide app ",
            "închide app ",
            "inchide ",
            "închide ",
            "opreste aplicatia ",
            "oprește aplicația ",
            "opreste ",
            "oprește ",
        )
        raw_input = self._strip_jarvis_prefix(user_input.strip())
        for prefix in prefixes:
            if normalized.startswith(prefix):
                raw_app = raw_input[len(prefix) :].strip()
                if raw_app and raw_app.lower() not in {"app", "aplicatia", "aplicația"}:
                    return raw_app
        return None

    def _intent_match_for_tool(self, tool_name: str, arguments: dict) -> IntentMatch:
        if tool_name == "open_browser":
            return IntentMatch(Intent.OPEN_BROWSER, IntentCategory.LOCAL_ACTION)
        if tool_name == "open_url":
            return IntentMatch(
                Intent.OPEN_URL,
                IntentCategory.LOCAL_ACTION,
                url=str(arguments.get("url", "")),
            )
        if tool_name == "open_app":
            return IntentMatch(
                Intent.OPEN_APP,
                IntentCategory.LOCAL_ACTION,
                app_name=str(arguments.get("app_name", "")),
            )
        if tool_name == "close_app":
            return IntentMatch(
                Intent.CLOSE_APP,
                IntentCategory.LOCAL_ACTION,
                app_name=str(arguments.get("app_name", "")),
            )
        if tool_name == "adjust_volume":
            return IntentMatch(
                Intent.ADJUST_VOLUME,
                IntentCategory.LOCAL_ACTION,
                system_action=str(arguments.get("action", "")),
                system_value=arguments.get("value"),
            )
        if tool_name == "adjust_brightness":
            return IntentMatch(
                Intent.ADJUST_BRIGHTNESS,
                IntentCategory.LOCAL_ACTION,
                system_action=str(arguments.get("action", "")),
                system_value=arguments.get("value"),
            )
        if tool_name == "run_workflow":
            return IntentMatch(
                Intent.OPEN_WORK_SETUP,
                IntentCategory.WORKFLOW_COMMAND,
                workflow_name=str(arguments.get("name", "")),
            )
        return IntentMatch(Intent.UNSUPPORTED, IntentCategory.UNSUPPORTED)

    def _learnable_tool_payload(self, match: IntentMatch) -> Optional[tuple[str, dict]]:
        if match.intent == Intent.OPEN_BROWSER:
            return "open_browser", {}
        if match.intent == Intent.OPEN_URL and match.url:
            return "open_url", {"url": match.url}
        if match.intent == Intent.OPEN_APP and match.app_name:
            return "open_app", {"app_name": match.app_name}
        if match.intent == Intent.CLOSE_APP and match.app_name:
            return "close_app", {"app_name": match.app_name}
        if match.intent == Intent.ADJUST_VOLUME and match.system_action:
            return "adjust_volume", {
                "action": match.system_action,
                "value": match.system_value,
            }
        if match.intent == Intent.ADJUST_BRIGHTNESS and match.system_action:
            return "adjust_brightness", {
                "action": match.system_action,
                "value": match.system_value,
            }
        if match.intent == Intent.OPEN_WORK_SETUP and match.workflow_name:
            return "run_workflow", {"name": match.workflow_name}
        return None

    def _learned_step(self, tool_name: str, arguments: dict) -> LearnedStep:
        return LearnedStep(tool=tool_name, arguments=arguments)

    def _strip_learn_prefix(self, user_input: str) -> str:
        normalized = self._strip_jarvis_prefix(user_input.strip())
        lowered = normalized.lower()
        for prefix in (
            "learn ",
            "teach ",
            "invata ",
            "învață ",
            "te rog invata ",
            "te rog învață ",
        ):
            if lowered.startswith(prefix):
                return normalized[len(prefix) :].strip()
        return normalized

    def _split_learning_payload(self, payload: str) -> tuple[Optional[str], Optional[str]]:
        normalized = payload.strip()
        lowered = normalized.lower()
        for prefix in ("command ", "comanda "):
            if lowered.startswith(prefix):
                normalized = normalized[len(prefix) :].strip()
                lowered = normalized.lower()
                break

        for separator in (" = ", " ca ", " să ", " sa ", " means ", " as "):
            if separator in lowered:
                index = lowered.find(separator)
                trigger = normalized[:index].strip().strip("'\"")
                action = normalized[index + len(separator) :].strip().strip("'\"")
                return trigger or None, action or None
        return None, None

    def _strip_jarvis_prefix(self, user_input: str) -> str:
        normalized = user_input.strip()
        lowered = normalized.lower()
        if lowered.startswith("jarvis,"):
            return normalized[len("jarvis,") :].strip()
        if lowered.startswith("jarvis"):
            return normalized[len("jarvis") :].strip()
        return normalized

    def _looks_like_question(self, normalized: str) -> bool:
        question_starters = (
            "what ",
            "why ",
            "how ",
            "who ",
            "when ",
            "where ",
            "explain ",
            "define ",
            "tell me ",
        )
        return normalized.endswith("?") or normalized.startswith(question_starters)

    def _split_key_value(self, text: str) -> tuple[Optional[str], Optional[str]]:
        for separator in ("=", " is ", " as "):
            if separator in text:
                key, value = text.split(separator, 1)
                return key.strip(), value.strip()
        return None, None

    def _parse_workflow_memory(self, payload: str) -> Optional[tuple[str, list[str]]]:
        normalized = self._normalize(payload)
        lowered_payload = payload.lower()
        if " opens " in normalized:
            marker = " opens "
        elif " means " in normalized:
            marker = " means "
        elif " is " in normalized and " apps" in normalized:
            marker = " is "
        else:
            return None

        marker_index = lowered_payload.find(marker)
        if marker_index < 0:
            return None
        raw_name = payload[:marker_index]
        raw_steps = payload[marker_index + len(marker) :]
        name = raw_name.strip()
        if name.lower().startswith("my "):
            name = name[3:].strip()
        steps = [
            step.strip()
            for step in raw_steps.replace(" and ", ",").split(",")
            if step.strip()
        ]
        if not name or not steps:
            return None
        return name, steps

    def _help_text(self) -> str:
        return "\n".join(
            [
                "Ready.",
                "Try:",
                "- Jarvis, open browser",
                "- Jarvis, open https://example.com",
                "- Jarvis, open Spotify",
                "- Jarvis, deschide Excel",
                "- Jarvis, pornește WhatsApp",
                "- Jarvis, open my work apps",
                "- remember my editing apps opens Cursor, Spotify",
                "- Jarvis, open my editing apps",
                "- remember preference tone = concise",
                "- remember app alias notes = Obsidian",
                "- Jarvis, what is a vector database?",
                "- status",
                "- quit",
            ]
        )
