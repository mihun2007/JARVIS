"""Local browser UI for JARVIS.

This avoids native GUI dependencies while still giving the assistant a clean
desktop-like interface at localhost.
"""

from __future__ import annotations

import json
import logging
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict

from app.assistant_service import AssistantService, AssistantTurn, ChatMessage
from brain.router_types import Intent, IntentCategory, RouteResult
from safety.tool_executor import PendingAction
from voice.background_wake import BackgroundWakeListener
from voice.realtime_server import RealtimeSessionServer
from voice.wake_word import WakeWordDetector


class WebUI:
    """Serve a lightweight local UI over HTTP."""

    def __init__(self, service: AssistantService) -> None:
        self.service = service
        self.logger = logging.getLogger(__name__)
        self.state = "READY"
        self.last_action = "none"
        self.lock = threading.Lock()
        self.realtime_wake_request_id = 0
        self.realtime_server = RealtimeSessionServer(service.state.settings)
        self.wake_listener = BackgroundWakeListener(
            service=service,
            detector=WakeWordDetector(service.state.settings),
            on_status=self._append_system_message,
            on_wake=self._request_realtime_from_wake,
        )

    def run(self) -> None:
        settings = self.service.state.settings
        handler = self._make_handler()
        server = self._create_server(settings.ui_host, settings.ui_port, handler)
        host, port = server.server_address
        url = f"http://{host}:{port}"

        print(f"JARVIS web UI: {url}")
        print("Press Ctrl+C to stop.")
        webbrowser.open(url)

        try:
            self.wake_listener.start()
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nJARVIS: Standing by.")
        finally:
            self.wake_listener.stop()
            server.server_close()

    def _create_server(self, host: str, port: int, handler) -> ThreadingHTTPServer:
        for candidate in range(port, port + 20):
            try:
                return ThreadingHTTPServer((host, candidate), handler)
            except OSError:
                continue
        raise OSError(f"No free UI port found from {port} to {port + 19}.")

    def _make_handler(self):
        ui = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if self.path == "/":
                    self._send_html(HTML)
                    return
                if self.path == "/api/state":
                    self._send_json(ui._state_payload())
                    return
                self.send_error(404)

            def do_POST(self) -> None:
                if self.path == "/api/chat":
                    data = self._read_json()
                    text = str(data.get("message", "")).strip()
                    if not text:
                        self._send_json({"ok": False, "error": "Message is empty."}, status=400)
                        return
                    ui._set_state("PROCESSING")
                    try:
                        turn = ui.service.send_text(text)
                        ui._remember_turn(turn)
                        self._send_json({"ok": True, "turn": ui._turn_payload(turn)})
                    except Exception as exc:
                        ui._set_state("READY")
                        self._send_json({"ok": False, "error": str(exc)}, status=500)
                    return

                if self.path == "/api/voice":
                    seconds = ui.service.state.settings.voice_record_seconds
                    ui._set_state("LISTENING")
                    try:
                        turn = ui.service.listen_for_seconds(seconds)
                        ui._remember_turn(turn)
                        self._send_json({"ok": True, "turn": ui._turn_payload(turn)})
                    except Exception as exc:
                        ui._set_state("READY")
                        self._send_json(
                            {"ok": False, "error": ui.service.describe_voice_failure(exc)},
                            status=500,
                        )
                    return

                if self.path == "/api/speak":
                    ui._set_state("SPEAKING")
                    try:
                        ui.service.speak_last()
                        ui._set_state("READY")
                        self._send_json({"ok": True})
                    except Exception as exc:
                        ui._set_state("READY")
                        self._send_json(
                            {"ok": False, "error": ui.service.describe_voice_failure(exc)},
                            status=500,
                        )
                    return

                if self.path == "/api/realtime/session":
                    try:
                        session = ui.realtime_server.create_client_secret()
                        self._send_json({"ok": True, "session": session})
                    except Exception as exc:
                        self._send_json({"ok": False, "error": str(exc)}, status=503)
                    return

                if self.path == "/api/realtime/tool":
                    data = self._read_json()
                    tool_name = str(data.get("name", "")).strip()
                    arguments = data.get("arguments", {})
                    if not isinstance(arguments, dict):
                        arguments = {}
                    user_request = str(data.get("user_request", "Realtime voice tool call"))
                    try:
                        if tool_name == "save_current_setup":
                            result = ui.service.router.save_current_setup_as(
                                str(arguments.get("command_name", "")),
                                user_request,
                            )
                        elif tool_name == "preview_workflow":
                            result = ui.service.router.preview_workflow_or_command(
                                str(arguments.get("name", "")),
                            )
                        elif tool_name == "preview_document":
                            result = ui.service.router.preview_document(
                                str(arguments.get("topic", "")),
                                str(arguments.get("file_type", "md")),
                                str(arguments.get("location", "desktop")),
                            )
                        elif tool_name == "preview_report":
                            tool_result = ui.service.router.report_generator.preview_report(
                                str(arguments.get("topic", "")),
                                str(arguments.get("file_type", "docx")),
                                str(arguments.get("location", "desktop")),
                                bool(arguments.get("include_images", True)),
                                bool(arguments.get("include_charts", True)),
                            )
                            result = ui.service.router.result_from_tool(tool_result, "create_report")
                        elif tool_name == "create_document":
                            tool_result = ui.service.router.tool_executor.execute(
                                user_request=user_request,
                                tool_name=tool_name,
                                arguments=arguments,
                                confirmed=False,
                            )
                            if tool_result.requires_confirmation and tool_result.details:
                                ui.service.pending_action = PendingAction(
                                    user_request=user_request,
                                    tool_name=tool_name,
                                    arguments=arguments,
                                )
                            result = ui.service.router.result_from_tool(
                                tool_result,
                                tool_name,
                            )
                        elif tool_name == "run_workflow" and not ui.service.router.workflow_or_learned_command_exists(
                            str(arguments.get("name", ""))
                        ):
                            workflow_name = str(arguments.get("name", "")).replace("_", " ")
                            result = RouteResult(
                                intent=Intent.OPEN_WORK_SETUP,
                                category=IntentCategory.WORKFLOW_COMMAND,
                                message=(
                                    f"Nu cunosc workflow-ul '{workflow_name}'. Dacă vrei să salvez setupul curent, "
                                    f"spune: 'Jarvis, save this setup as {workflow_name}'."
                                ),
                                handled=False,
                                details={"workflow": workflow_name},
                            )
                        elif tool_name == "run_workflow":
                            result = ui.service.router.route(str(arguments.get("name", "")))
                            if result.details and result.details.get("decision") == "requires_confirmation":
                                ui.service.pending_action = PendingAction(
                                    user_request=user_request,
                                    tool_name=tool_name,
                                    arguments=arguments,
                                )
                        elif tool_name == "open_url" and str(arguments.get("url", "")).strip().lower() in {
                            "yes",
                            "y",
                            "no",
                            "n",
                            "ok",
                            "confirm",
                            "da",
                            "nu",
                            "sigur",
                        }:
                            result = RouteResult(
                                intent=Intent.UNSUPPORTED,
                                category=IntentCategory.UNSUPPORTED,
                                message="Am ignorat confirmarea ca URL. Spune-mi site-ul sau comanda exactă.",
                                handled=False,
                                details={"ignored_tool": "open_url"},
                            )
                        else:
                            tool_result = ui.service.router.tool_executor.execute(
                                user_request=user_request,
                                tool_name=tool_name,
                                arguments=arguments,
                                confirmed=False,
                            )
                            if tool_result.requires_confirmation and tool_result.details:
                                ui.service.pending_action = PendingAction(
                                    user_request=user_request,
                                    tool_name=tool_name,
                                    arguments=arguments,
                                )
                            result = ui.service.router.result_from_tool(tool_result, tool_name)
                        ui._set_last_action(f"{tool_name} / realtime")
                        self._send_json(
                            {
                                "ok": True,
                                "tool_result": {
                                    "success": result.handled,
                                    "message": result.message,
                                    "details": result.details or {},
                                    "requires_confirmation": bool(
                                        result.details
                                        and result.details.get("decision") == "requires_confirmation"
                                    ),
                                },
                            }
                        )
                    except Exception as exc:
                        self._send_json({"ok": False, "error": str(exc)}, status=500)
                    return

                self.send_error(404)

            def log_message(self, format: str, *args: Any) -> None:
                ui.logger.debug(format, *args)

            def _read_json(self) -> Dict[str, Any]:
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0:
                    return {}
                raw = self.rfile.read(length).decode("utf-8")
                return json.loads(raw or "{}")

            def _send_html(self, html: str) -> None:
                body = html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _send_json(self, payload: Dict[str, Any], status: int = 200) -> None:
                body = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        return Handler

    def _state_payload(self) -> Dict[str, Any]:
        with self.lock:
            return {
                "state": self.state,
                "last_action": self.last_action,
                "pending_confirmation": self.service.pending_action is not None,
                "realtime_available": self.realtime_server.is_available(),
                "realtime_model": self.service.state.settings.realtime_model,
                "realtime_wake_request_id": self.realtime_wake_request_id,
                "screen_available": (
                    self.service.screen_analyzer is not None
                    and self.service.screen_analyzer.is_available()
                ),
                "startup_greeting": self.service.startup_greeting(),
                "history": [
                    {
                        "role": message.role,
                        "content": message.content,
                        "created_at": message.created_at.isoformat(),
                    }
                    for message in self.service.history
                ],
            }

    def _remember_turn(self, turn: AssistantTurn) -> None:
        with self.lock:
            self._set_last_action_locked(f"{turn.result.intent.value} / {turn.result.category.value}")
            self.state = "READY"

    def _append_system_message(self, message: str) -> None:
        with self.lock:
            self.service.history.append(ChatMessage("assistant", message))

    def _request_realtime_from_wake(self) -> None:
        with self.lock:
            self.realtime_wake_request_id += 1
            self.state = "WAKE"
            self.service.history.append(
                ChatMessage(
                    "assistant",
                    "Am auzit palmele. Pornesc conversația Realtime în browser.",
                )
            )

    def _turn_payload(self, turn: AssistantTurn) -> Dict[str, Any]:
        return {
            "user_text": turn.user_text,
            "assistant": turn.result.message,
            "intent": turn.result.intent.value,
            "category": turn.result.category.value,
            "handled": turn.result.handled,
            "details": turn.result.details or {},
        }

    def _set_state(self, state: str) -> None:
        with self.lock:
            self.state = state

    def _set_last_action(self, value: str) -> None:
        with self.lock:
            self._set_last_action_locked(value)

    def _set_last_action_locked(self, value: str) -> None:
        self.last_action = value


HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>JARVIS</title>
  <style>
    :root {
      color-scheme: dark;
      --bg: #071014;
      --panel: #0a171c;
      --panel-2: #0d1f25;
      --text: #e8feff;
      --muted: #84b8c2;
      --cyan: #9af7ff;
      --line: #16404a;
      --warn: #ffc66d;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100vh;
      background: var(--bg);
      color: var(--text);
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      letter-spacing: 0;
    }
    main {
      min-height: 100vh;
      display: grid;
      grid-template-rows: auto 1fr auto;
      padding: 22px;
      gap: 16px;
    }
    header {
      display: flex;
      align-items: end;
      justify-content: space-between;
      border-bottom: 1px solid var(--line);
      padding-bottom: 14px;
    }
    h1 {
      margin: 0;
      font-size: 30px;
      line-height: 1;
      color: var(--text);
    }
    .sub {
      margin-top: 6px;
      color: var(--muted);
      font-size: 14px;
    }
    .state {
      border: 1px solid var(--line);
      color: var(--cyan);
      padding: 8px 12px;
      border-radius: 8px;
      min-width: 128px;
      text-align: center;
      font-weight: 700;
    }
    #chat {
      overflow: auto;
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 18px;
    }
    .msg {
      max-width: 860px;
      margin: 0 0 18px;
      white-space: pre-wrap;
      line-height: 1.5;
    }
    .role {
      color: var(--cyan);
      font-size: 12px;
      font-weight: 800;
      margin-bottom: 4px;
      text-transform: uppercase;
    }
    .user .role { color: var(--warn); }
    footer {
      display: grid;
      grid-template-columns: 1fr auto auto auto;
      gap: 10px;
      align-items: center;
    }
    #lastAction {
      grid-column: 1 / -1;
      color: var(--muted);
      font-size: 13px;
      min-height: 18px;
    }
    input {
      width: 100%;
      border: 1px solid var(--line);
      background: var(--panel-2);
      color: var(--text);
      border-radius: 8px;
      padding: 14px;
      font-size: 15px;
      outline: none;
    }
    input:focus { border-color: var(--cyan); }
    button {
      border: 1px solid var(--line);
      background: #12333d;
      color: var(--text);
      border-radius: 8px;
      padding: 14px 16px;
      font-size: 14px;
      font-weight: 800;
      cursor: pointer;
    }
    button:hover { border-color: var(--cyan); }
    button:disabled { opacity: 0.55; cursor: wait; }
  </style>
</head>
<body>
  <main>
    <header>
      <div>
        <h1>JARVIS</h1>
        <div class="sub">local assistant interface</div>
      </div>
      <div class="state" id="state">READY</div>
    </header>
    <section id="chat" aria-live="polite"></section>
    <footer>
      <div id="lastAction">Last action: none</div>
      <input id="message" placeholder="Type a command..." autocomplete="off">
      <button id="confirm">Confirm</button>
      <button id="realtime">Realtime</button>
      <button id="mic">Mic</button>
      <button id="speak">Speak</button>
      <button id="send">Send</button>
    </footer>
  </main>
  <script>
    const chat = document.querySelector("#chat");
    const input = document.querySelector("#message");
    const state = document.querySelector("#state");
    const lastAction = document.querySelector("#lastAction");
    const buttons = [...document.querySelectorAll("button")];
    let loadedHistoryCount = 0;
    let lastWakeRealtimeRequestId = 0;
    let realtime = {
      pc: null,
      dc: null,
      stream: null,
      connected: false,
      handledCalls: new Set()
    };

    function setBusy(busy) {
      buttons.forEach(button => button.disabled = busy);
      input.disabled = busy;
    }

    function add(role, content) {
      const item = document.createElement("div");
      item.className = `msg ${role}`;
      const label = document.createElement("div");
      label.className = "role";
      label.textContent = role === "user" ? "You" : "JARVIS";
      const body = document.createElement("div");
      body.textContent = content;
      item.append(label, body);
      chat.append(item);
      chat.scrollTop = chat.scrollHeight;
    }

    async function refresh() {
      const res = await fetch("/api/state");
      const data = await res.json();
      state.textContent = data.state;
      lastAction.textContent = `Last action: ${data.last_action}`;
      document.querySelector("#confirm").style.display = data.pending_confirmation ? "inline-block" : "none";
      document.querySelector("#realtime").style.display = data.realtime_available ? "inline-block" : "none";
      if (!chat.dataset.loaded) {
        data.history.forEach(message => add(message.role, message.content));
        loadedHistoryCount = data.history.length;
        if (!data.history.length) add("assistant", data.startup_greeting);
        chat.dataset.loaded = "true";
      } else if (data.history.length > loadedHistoryCount) {
        data.history.slice(loadedHistoryCount).forEach(message => add(message.role, message.content));
        loadedHistoryCount = data.history.length;
      }
      if (
        data.realtime_wake_request_id &&
        data.realtime_wake_request_id !== lastWakeRealtimeRequestId
      ) {
        lastWakeRealtimeRequestId = data.realtime_wake_request_id;
        if (data.realtime_available && !realtime.connected) {
          startRealtime("wake");
        } else if (!data.realtime_available) {
          add("assistant", "Realtime nu este disponibil. Verifică OPENAI_API_KEY și setările Realtime.");
        }
      }
    }

    async function post(url, payload = {}) {
      setBusy(true);
      await refresh();
      try {
        const res = await fetch(url, {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (!data.ok) {
          add("assistant", data.error || "Request failed.");
          return;
        }
        if (data.turn) {
          if (url === "/api/voice") add("user", data.turn.user_text);
          add("assistant", data.turn.assistant);
        }
      } finally {
        setBusy(false);
        await refresh();
        input.focus();
      }
    }

    document.querySelector("#send").addEventListener("click", () => {
      const message = input.value.trim();
      if (!message) return;
      input.value = "";
      add("user", message);
      post("/api/chat", {message});
    });
    document.querySelector("#mic").addEventListener("click", () => {
      add("assistant", "Listening now.");
      post("/api/voice");
    });
    document.querySelector("#realtime").addEventListener("click", () => {
      if (realtime.connected) stopRealtime();
      else startRealtime();
    });
    document.querySelector("#confirm").addEventListener("click", () => post("/api/chat", {message: "yes"}));
    document.querySelector("#speak").addEventListener("click", () => post("/api/speak"));
    input.addEventListener("keydown", event => {
      if (event.key === "Enter") document.querySelector("#send").click();
    });
    refresh();
    setInterval(refresh, 2500);

    async function startRealtime(reason = "manual") {
      setBusy(true);
      try {
        const isWakeStart = reason === "wake";
        add("assistant", isWakeStart ? "Realtime pornește automat." : "Starting Realtime voice session.");
        const sessionRes = await fetch("/api/realtime/session", {method: "POST"});
        const sessionPayload = await sessionRes.json();
        if (!sessionPayload.ok) throw new Error(sessionPayload.error || "Realtime unavailable.");

        const clientSecret = extractClientSecret(sessionPayload.session);
        if (!clientSecret) throw new Error("Realtime session did not include a client secret.");

        realtime.pc = new RTCPeerConnection();
        realtime.dc = realtime.pc.createDataChannel("oai-events");
        realtime.dc.addEventListener("message", event => handleRealtimeEvent(JSON.parse(event.data)));

        const audio = document.createElement("audio");
        audio.autoplay = true;
        realtime.pc.ontrack = event => audio.srcObject = event.streams[0];

        realtime.stream = await navigator.mediaDevices.getUserMedia({audio: true});
        realtime.stream.getTracks().forEach(track => realtime.pc.addTrack(track, realtime.stream));

        const offer = await realtime.pc.createOffer();
        await realtime.pc.setLocalDescription(offer);

        const sdpRes = await fetch("https://api.openai.com/v1/realtime/calls", {
          method: "POST",
          body: offer.sdp,
          headers: {
            "Authorization": `Bearer ${clientSecret}`,
            "Content-Type": "application/sdp"
          }
        });
        if (!sdpRes.ok) {
          const errorText = await sdpRes.text();
          throw new Error(`Realtime WebRTC failed: ${sdpRes.status} ${errorText}`);
        }

        await realtime.pc.setRemoteDescription({type: "answer", sdp: await sdpRes.text()});
        realtime.connected = true;
        document.querySelector("#realtime").textContent = "Stop";
        state.textContent = "LISTENING";
        add("assistant", "Realtime ascultă. Vorbește natural.");
      } catch (error) {
        add("assistant", `${error.message} Text mode is still available.`);
        stopRealtime();
      } finally {
        setBusy(false);
      }
    }

    function stopRealtime() {
      if (realtime.dc) realtime.dc.close();
      if (realtime.pc) realtime.pc.close();
      if (realtime.stream) realtime.stream.getTracks().forEach(track => track.stop());
      realtime = {pc: null, dc: null, stream: null, connected: false, handledCalls: new Set()};
      document.querySelector("#realtime").textContent = "Realtime";
      state.textContent = "READY";
    }

    function extractClientSecret(session) {
      return session?.client_secret?.value || session?.client_secret || session?.value || "";
    }

    async function handleRealtimeEvent(event) {
      if (event.type === "response.audio_transcript.done" && event.transcript) {
        add("assistant", event.transcript);
      }
      if (event.type === "conversation.item.input_audio_transcription.completed" && event.transcript) {
        add("user", event.transcript);
      }

      const call = extractFunctionCall(event);
      if (!call || realtime.handledCalls.has(call.call_id)) return;
      realtime.handledCalls.add(call.call_id);
      await runRealtimeTool(call);
    }

    function extractFunctionCall(event) {
      if (event.type === "response.function_call_arguments.done") {
        return {
          call_id: event.call_id,
          name: event.name,
          arguments: parseArguments(event.arguments)
        };
      }
      const item = event.item;
      if (event.type === "response.output_item.done" && item?.type === "function_call") {
        return {
          call_id: item.call_id,
          name: item.name,
          arguments: parseArguments(item.arguments)
        };
      }
      return null;
    }

    function parseArguments(value) {
      if (!value) return {};
      if (typeof value === "object") return value;
      try { return JSON.parse(value); }
      catch { return {}; }
    }

    async function runRealtimeTool(call) {
      const res = await fetch("/api/realtime/tool", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          name: call.name,
          arguments: call.arguments,
          user_request: "Realtime voice request"
        })
      });
      const payload = await res.json();
      const result = payload.ok ? payload.tool_result : {success: false, message: payload.error || "Tool failed."};
      lastAction.textContent = `Last action: ${call.name} / realtime`;

      realtime.dc.send(JSON.stringify({
        type: "conversation.item.create",
        item: {
          type: "function_call_output",
          call_id: call.call_id,
          output: JSON.stringify(result)
        }
      }));
      realtime.dc.send(JSON.stringify({type: "response.create"}));
      if (result.requires_confirmation) add("assistant", result.message);
    }
  </script>
</body>
</html>
"""
