# JARVIS Assistant

JARVIS is a local-first desktop AI assistant prototype for a single user laptop. This repository is intentionally small and modular so it can grow into a production-minded assistant without locking in early implementation choices.

## What Exists Now

- A lightweight local browser UI, with console mode still available
- Environment-variable configuration
- OpenAI Responses API orchestration with deterministic fallback routing
- Safe macOS app and URL opening tools
- Safe local document creation for `.md`, `.txt`, and `.docx`
- Push-to-talk voice input with spoken macOS output
- SQLite local memory for preferences, app aliases, workflows, and history
- Placeholder wake-word module for later always-listening mode
- Starter tests for routing and memory

## Project Structure

```text
jarvis-assistant/
  app/
    main.py              # App entrypoint and dependency wiring
    assistant_service.py # UI-independent backend facade
    config.py            # Environment-driven settings
    state.py             # Shared runtime state
  brain/
    router.py            # Natural language command routing
    orchestrator.py      # Responses API tool-calling loop
    openai_client.py     # Thin OpenAI Responses API wrapper
    prompts.py           # Future system prompts
    system_prompt.md     # Strict local-first assistant prompt
    tools_schema.py      # Responses API tool schemas
  tools/
    app_launcher.py      # Safe macOS app launcher
    browser_tools.py     # Safe URL and browser helpers
    file_writer.py       # Safe approved-folder file output
    document_generator.py # Structured research-to-document workflow
    workflow_tools.py    # Explicit workflow automation
    result.py            # Shared tool result object
    system_tools.py      # Safe local system status tool
  voice/
    audio_recorder.py    # Push-to-talk microphone recording
    speech_to_text.py    # Audio transcription adapter
    text_to_speech.py    # macOS spoken output
    interaction.py       # One-shot voice turn coordinator
    errors.py            # Voice error type
    wake_word.py         # Placeholder wake-word detection
  memory/
    store.py             # SQLite local memory store
  ui/
    web_ui.py            # Local browser interface
    desktop_ui.py        # Tkinter desktop interface
    console_ui.py        # Minimal console interface
  data/                  # Local runtime data
  tests/                 # Starter tests
```

## Local-First Principles

JARVIS starts with local command routing and local storage. OpenAI integration, voice features, and automation hooks are intentionally left as explicit extension points.

The first production safety boundary should be a trusted local tool registry. Before JARVIS can launch apps, browse, run workflows, or change files, each capability should be allowlisted and auditable.

## Setup

Create and activate a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Optional environment variables:

```bash
export JARVIS_APP_NAME="JARVIS"
export JARVIS_ENV="local"
export JARVIS_DATA_DIR="data"
export JARVIS_LOG_LEVEL="INFO"
export JARVIS_UI_MODE="web"
export JARVIS_UI_HOST="127.0.0.1"
export JARVIS_UI_PORT="8765"
export JARVIS_APP_REGISTRY="config/apps.json"
export JARVIS_WORKFLOW_REGISTRY="config/workflows.json"
export OPENAI_API_KEY=""
export OPENAI_MODEL="gpt-5.4"
export JARVIS_VOICE_ENABLED="true"
export JARVIS_VOICE_TRANSCRIPTION_MODEL="gpt-4o-mini-transcribe"
export JARVIS_VOICE_SAMPLE_RATE="16000"
export JARVIS_VOICE_CHANNELS="1"
export JARVIS_VOICE_RECORD_SECONDS="5"
```

## Run

```bash
python app/main.py
```

This opens a local browser UI by default at `http://127.0.0.1:8765`. If that port is busy, JARVIS tries the next available port.

Use console mode when you want terminal-only behavior:

```bash
JARVIS_UI_MODE=console python app/main.py
```

Tkinter mode still exists, but some macOS/Python builds have broken Tcl/Tk frameworks. Use it only if your local Python supports it:

```bash
JARVIS_UI_MODE=tk python app/main.py
```

Try:

```text
help
status
/voice
Jarvis, open browser
Jarvis, open https://example.com
Jarvis, open Spotify
Jarvis, open my work apps
Jarvis, start coding mode
Jarvis, start editing mode
Jarvis, what is a vector database?
remember I prefer local-first automation
remember preference tone = concise
remember app alias notes = Obsidian
remember my editing apps opens Cursor, Spotify
Jarvis, open my editing apps
workflows
memory
quit
```

## Test

```bash
pytest
```

## Architecture Notes

`app.main` wires together config, memory, state, routing, logging, voice, and the selected UI.

`app.assistant_service.AssistantService` is the UI-independent backend facade. Browser, Tkinter, and console UIs call this service for text turns, voice turns, chat history, and speaking the last response. Core assistant behavior stays outside the UI layer.

`ui.web_ui.WebUI` is the default local interface. It shows chat history, current state (`READY`, `LISTENING`, `PROCESSING`, `SPEAKING`), the last executed action, a microphone button, a speak button, and a text input. It runs entirely on localhost.

`ui.desktop_ui.DesktopUI` is an optional Tkinter interface for Python installs with working Tk support.

`ui.console_ui.ConsoleUI` remains available for debugging and terminal-first use.

`learning/` contains the safe self-improving layer. It stores learned commands as declarative SQLite data, not Python code. The flow is split into gap detection, proposal generation, risk policy, registry persistence, matching, execution, and repeated-behavior suggestions.

`brain.router.CommandRouter` is the orchestration boundary. For normal user commands, it first tries `brain.orchestrator.OpenAIOrchestrator`. If OpenAI is not configured or an API call fails, it falls back to deterministic local rules for `open_browser`, `open_url`, `open_app`, `open_work_setup`, named workflows, `answer_general_question`, or `unsupported`.

`brain.openai_client.OpenAIResponsesClient` is the only module that talks to the OpenAI SDK. It reads `OPENAI_API_KEY` and `OPENAI_MODEL` from the environment, sends the strict prompt from `brain/system_prompt.md`, and raises a clear local error when the API is unavailable.

`brain.orchestrator.OpenAIOrchestrator` runs the tool-calling loop:

1. Send the user message to the Responses API with local tool schemas.
2. Execute any requested local tool.
3. Send the tool result back as a function-call output.
4. Return the model's final concise assistant reply.

`tools/` contains local tool adapters. These should stay small, explicit, and safe. Avoid giving the model direct arbitrary shell access without a human-reviewed policy layer.

`safety/` contains the permission and audit layer. Every local action is checked against `config/permissions.json` before execution, and every action attempt is written to `data/actions.jsonl`.

`config/apps.json` maps friendly aliases to macOS application names. The default aliases are:

```json
{
  "browser": "Google Chrome",
  "music": "Spotify",
  "code": "Cursor",
  "chat": "Telegram"
}
```

Customize these names for your machine by editing `config/apps.json`. The values must match the app names macOS understands through `open -a`, such as `Google Chrome`, `Safari`, `Visual Studio Code`, `Cursor`, or `Telegram`. You can also point JARVIS at another registry file:

```bash
export JARVIS_APP_REGISTRY="/absolute/path/to/apps.json"
```

`open_work_setup` reads the `work_setup` list from the same file. By default it opens the browser, Cursor, and Telegram.

For a practical list of voice/text commands, see `docs/COMMANDS.md`.

## Safe Learning System

JARVIS can learn reusable local commands without self-modifying code. Learned commands are stored in SQLite as structured data, not as Python scripts, shell commands, or arbitrary executable code.

Learned commands store:

- command name
- description
- trigger phrases
- required tools
- ordered execution steps
- risk level
- confidence
- original user request
- creation time
- usage count
- last execution result

The learning modules are:

- `learning/gap_detector.py`: detects unsupported requests that look reusable.
- `learning/proposal_engine.py`: turns a reusable request into a safe workflow proposal.
- `learning/policy.py`: classifies low, medium, and high-risk learned commands.
- `learning/registry.py`: persists commands and event history in SQLite.
- `learning/matcher.py`: matches future requests to learned triggers.
- `learning/suggester.py`: suggests saved commands from repeated behavior.

Allowed learned steps map only to existing safe tools:

- `open_browser`
- `open_url`
- `open_app`
- `close_app`
- `adjust_volume`
- `adjust_brightness`
- `run_workflow`

Example:

```text
Jarvis, enter business mode
```

If the command is unknown, JARVIS proposes a declarative workflow and asks for approval. Say `da` to save it or `nu` to reject it. After approval, future requests like `business mode` run the saved command directly.

Useful learning commands:

```text
learned commands
learning history
șterge comanda business mode
editează comanda business mode triggers business, afaceri
învață comanda pauză = închide aplicația Spotify
```

Risk behavior:

- Low risk: can be saved after approval and run normally.
- Medium risk: can be saved and run normally when explicitly requested.
- High risk: rejected for manual developer review.

`config/sites.json` maps spoken website names to browser URLs. Examples:

```json
{
  "youtube": "https://www.youtube.com",
  "gmail": "https://mail.google.com",
  "github": "https://github.com"
}
```

This supports commands like `Jarvis, deschide in browser YouTube`. URL opening still goes through the permission policy and safe URL validation.

## Document Creation

JARVIS can create local documents in approved folders only:

- Desktop
- Documents
- `data/outputs`

Supported formats:

- `.md` by default
- `.txt`
- `.docx`

Example commands:

```text
Search for information about Porsche and create a structured document on my Desktop
Create a document about Porsche on my Desktop
Make a structured file about Apple
Save research about the history of Ferrari as a docx document
Create a markdown document about Tesla in Documents
Preview document about Porsche on my Desktop
```

Example outputs:

```text
Porsche_Overview.md
Porsche_Research.docx
History_Of_Ferrari_Research.docx
```

Safety notes:

- Filenames are sanitized.
- Path traversal is rejected.
- Existing files are not overwritten; JARVIS appends a timestamp when needed.
- Files are opened with exclusive create mode so accidental overwrites fail instead of replacing content.
- Every file creation is logged to `data/file_creations.jsonl`.
- The research pipeline is split into topic extraction, research gathering, summarization, document structuring, rendering, and file output.
- The research provider is currently a structured local placeholder and is ready for future OpenAI Responses API, web search, or local-notes adapters.
- Preview mode shows the planned structured document without saving a file.

Document templates:

- biography / person
- company / brand
- car / product
- general topic

JARVIS also turns song requests into YouTube searches:

```text
Jarvis, deschide cântarea Bohemian Rhapsody pe YouTube
Jarvis, pune melodia Hotel California pe YouTube
Jarvis, caută pe YouTube Billie Jean
```

Local laptop controls are supported on macOS:

```text
Jarvis, ridică volumul
Jarvis, coboară volumul
Jarvis, setează volumul la 35%
Jarvis, oprește sunetul
Jarvis, crește luminozitatea
Jarvis, coboară luminozitatea
```

Brightness control uses macOS brightness key events. If macOS blocks it, grant Accessibility permission to Terminal, Python, or your IDE in System Settings > Privacy & Security > Accessibility.

JARVIS can learn custom phrases by mapping them to existing safe tools:

```text
Jarvis, învață comanda pauză = închide aplicația Spotify
Jarvis, pauză
```

Learned commands are stored locally in SQLite. JARVIS does not learn arbitrary shell commands; new phrases must resolve to a safe tool such as opening or closing an app, opening a URL, changing volume/brightness, or running a named workflow.

Startup greeting and language can be customized in `.env`:

```env
JARVIS_USER_NAME=Mihail
JARVIS_LANGUAGE=ro
```

By default JARVIS greets in Romanian based on the local time of day, for example `Bună ziua, Mihail`.

## Screen Analysis

JARVIS can analyze your current screen when you explicitly ask:

```text
Jarvis, ce vezi pe ecran?
Jarvis, uită-te la ecran și spune-mi ce fac greșit
Jarvis, ce este această problemă?
Jarvis, cum rezolv asta?
```

How it works:

1. JARVIS captures a local screenshot with macOS `screencapture`.
2. The screenshot is saved under `data/screenshots`.
3. The screenshot is sent to OpenAI as an `input_image` only for that request.
4. JARVIS answers in Romanian with concrete next steps.

Configuration:

```env
JARVIS_SCREEN_ENABLED=true
JARVIS_SCREEN_CAPTURE_DIR=data/screenshots
JARVIS_SCREEN_IMAGE_DETAIL=original
JARVIS_SCREEN_MODEL=gpt-5.4
JARVIS_SCREEN_REASONING_EFFORT=xhigh
JARVIS_SCREEN_MAX_OUTPUT_TOKENS=1200
```

macOS may ask for Screen Recording permission. Enable it in System Settings > Privacy & Security > Screen Recording for Terminal, Python, or your IDE. JARVIS does not continuously watch the screen; it captures only when you ask a screen-analysis question.

Screen analysis is configured for accuracy over speed. The prompt tells JARVIS to read visible text first, avoid guessing brands or object identities, and separate certain observations from uncertain ones.

Command logs are written locally to `data/jarvis.log`. The terminal stays focused on the assistant response, while each routed command records its intent, category, handled state, and result.

## Safety And Permissions

The central policy file is `config/permissions.json`.

It contains:

- `safe_tools`: local tools JARVIS may consider running.
- `confirmation_required`: allowed tools that must ask before execution. The default local-first setup leaves this empty so normal commands run immediately.
- `blocked_tools`: tools that must never run.
- `notes`: human-readable policy documentation.

Current safe tools:

```json
[
  "open_browser",
  "open_url",
  "open_app",
  "open_work_setup",
  "run_workflow",
  "create_document",
  "preview_document",
  "save_text_file",
  "save_markdown_file",
  "save_docx_file"
]
```

Current confirmation-required tools:

```json
[]
```

Confirmation flow:

1. User asks for an action marked sensitive in `confirmation_required`.
2. JARVIS returns a confirmation request and does not run the action.
3. User clicks `Confirm` in the browser UI or types `yes`.
4. JARVIS executes the pending action through the same policy-aware executor.
5. JARVIS reports the actual result.

Structured action audit logs are written to `data/actions.jsonl`. Each record includes:

- `timestamp`
- `user_request`
- `selected_tool`
- `arguments`
- `success`
- `result`
- `decision`

Assistant behavior rules live in `brain/system_prompt.md`:

- Never claim success unless the tool result confirms it.
- Never run risky commands silently.
- Ask for confirmation when policy requires it.
- Explain failures clearly.

## Workflow Automation

Built-in workflows live in `config/workflows.json`. The starter workflows are:

- `work_mode`: opens browser, Cursor, and Telegram.
- `coding_mode`: opens browser, Cursor, Telegram, and a predefined URL.
- `editing_mode`: opens browser, Cursor, and Spotify.

Workflow steps are explicit and safe. Supported step tools are:

- `open_browser`
- `open_app`
- `open_url`

Example workflow definition:

```json
{
  "coding_mode": {
    "description": "Open the coding workspace.",
    "steps": [
      {"tool": "open_browser"},
      {"tool": "open_app", "app_name": "Cursor"},
      {"tool": "open_app", "app_name": "Telegram"},
      {"tool": "open_url", "url": "https://github.com"}
    ]
  }
}
```

Run workflows with:

```text
Jarvis, start coding mode
Jarvis, open editing mode
Jarvis, start work mode
workflows
```

If one step fails, JARVIS continues with the remaining steps and reports partial success. Workflow execution is logged to `data/jarvis.log`.

Customize built-ins by editing `config/workflows.json`, or point JARVIS at another registry:

```bash
export JARVIS_WORKFLOW_REGISTRY="/absolute/path/to/workflows.json"
```

Memory-defined workflows still work and are stored in SQLite:

```text
remember my business setup opens browser, Telegram, Cursor
Jarvis, open my business setup
```

## Local Memory

JARVIS stores memory in SQLite at `data/memory.sqlite3`. The database is created automatically on startup if it does not exist.

Schema:

- `metadata`: stores the schema version for migration-safe initialization.
- `app_aliases`: remembers preferred aliases such as `notes -> Obsidian`.
- `workflows`: stores named workflows as JSON lists of app aliases or app names.
- `preferences`: stores user preferences as key/value pairs.
- `command_history`: stores recent commands, intents, results, and success state.
- `notes`: stores free-form remembered notes for compatibility with the original memory command.

Memory helper methods live in `memory/store.py`:

- `save_preference(key, value)`
- `read_preference(key)`
- `save_app_alias(alias, app_name)`
- `read_app_alias(alias)`
- `save_workflow_definition(name, steps, description="")`
- `fetch_workflow(name)`
- `save_command_history(command, intent, result, success)`
- `list_recent_commands(limit=10)`

Example memory commands:

```text
remember preference tone = concise
remember app alias notes = Obsidian
remember my editing apps opens Cursor, Spotify
remember my business setup opens browser, Telegram, Cursor
Jarvis, open my editing apps
Jarvis, open my business setup
workflows
```

Remembered app aliases are checked before `config/apps.json`, so your local preferences can override the default registry without editing source-controlled config.

## Voice Mode

Voice has two modes:

- `Realtime`: low-latency browser microphone input and spoken model output through OpenAI Realtime API.
- `Mic`: fallback batch mode that records a short clip, transcribes it, routes it as text, and optionally speaks with macOS `say`.

Wake mode is optional and off by default. When enabled, JARVIS listens locally for two sharp claps, greets you, asks what you need, records a short command, processes it, and speaks the answer.

Enable voice in `.env`:

```bash
JARVIS_VOICE_ENABLED=true
OPENAI_API_KEY="sk-your-real-key"
JARVIS_VOICE_TRANSCRIPTION_MODEL="gpt-4o-mini-transcribe"
JARVIS_REALTIME_ENABLED=true
OPENAI_REALTIME_MODEL="gpt-realtime"
OPENAI_REALTIME_VOICE="echo"
JARVIS_TTS_PROVIDER="openai"
OPENAI_TTS_MODEL="gpt-4o-mini-tts"
OPENAI_TTS_VOICE="echo"
OPENAI_TTS_INSTRUCTIONS="Vorbește natural, cald și concis în limba română, ca un asistent personal calm."
JARVIS_WAKE_ENABLED=true
JARVIS_WAKE_COMMAND_SECONDS=6
JARVIS_WAKE_CLAP_THRESHOLD=0.12
```

Start JARVIS:

```bash
python app/main.py
```

Then type:

```text
/voice
```

In the browser UI:

- Use `Realtime` for a streaming conversation.
- Use `Mic` for the older batch fallback. It records for `JARVIS_VOICE_RECORD_SECONDS` seconds from the local Python process, then transcribes and processes the command.
- Use `Speak` to repeat the latest assistant response with macOS `say`.
- Use wake mode when you want JARVIS in the background. It still requires the Python app to be running, and it listens only for the double-clap trigger.

Console flow:

1. JARVIS says it is recording.
2. Speak your command.
3. Press Enter to stop.
4. JARVIS transcribes the audio.
5. The transcript is routed through the same assistant pipeline as text.
6. JARVIS speaks the final assistant response with macOS `say`.

Voice dependencies:

- `sounddevice` records microphone audio.
- `soundfile` writes a temporary WAV file.
- `numpy` joins audio frames.
- `openai` sends the WAV file for transcription.
- OpenAI TTS handles natural speech when `JARVIS_TTS_PROVIDER=auto` and `OPENAI_API_KEY` is available.
- macOS `say` is the local fallback if OpenAI TTS is unavailable.
- `OPENAI_TTS_VOICE` controls the natural background voice. Set it to the same value as `OPENAI_REALTIME_VOICE` to keep the wake-mode voice close to the browser Realtime voice.
- `JARVIS_TTS_VOICE` controls the fallback local macOS voice. `Daniel` is a male voice available on this Mac; use `say -v '?'` to list installed voices.

Wake mode notes:

- Wake mode requires `JARVIS_VOICE_ENABLED=true`.
- In the browser UI, two claps request an automatic Realtime start, the same path as the `Realtime` button.
- Keep the JARVIS browser tab open so it can receive the wake request and start WebRTC.
- On macOS, allow microphone access for Terminal, Python, or your IDE.
- If claps are not detected, lower `JARVIS_WAKE_CLAP_THRESHOLD`, for example to `0.08`.
- If random loud sounds trigger JARVIS, raise `JARVIS_WAKE_CLAP_THRESHOLD`.
- To start JARVIS automatically at login in background wake mode, install the LaunchAgent:

```bash
.venv/bin/python scripts/install_launch_agent.py
```

The LaunchAgent runs JARVIS with:

```env
JARVIS_UI_MODE=web
JARVIS_VOICE_ENABLED=true
JARVIS_WAKE_ENABLED=true
```

Because macOS can block background agents from reading projects stored in
`Documents`, `Desktop`, or `Downloads`, the installer syncs a local runtime copy
to:

```text
~/.jarvis-assistant-runtime
```

Run the installer again after code or configuration changes to refresh that
runtime copy. Your working project and `.env` stay in place.

To remove it:

```bash
.venv/bin/python scripts/uninstall_launch_agent.py
```

LaunchAgent logs are written to:

```text
~/.jarvis-assistant-runtime/data/launchd/jarvis.out.log
~/.jarvis-assistant-runtime/data/launchd/jarvis.err.log
```

On macOS, allow Terminal, Python, or your IDE microphone access under System Settings > Privacy & Security > Microphone. If recording, transcription, or speech fails, JARVIS prints or displays the error and returns to text mode.

### macOS App Launcher

Create a local `JARVIS.app` launcher:

```bash
.venv/bin/python scripts/create_macos_app.py
```

The app is created at:

```text
~/Applications/JARVIS.app
```

Open it like any other app. It checks the local JARVIS service, asks launchd to restart it if needed, then opens the browser UI at `http://127.0.0.1:8765`.

## Realtime Voice

Realtime uses a client/server design:

1. The browser asks the local Python backend for a Realtime session.
2. The backend calls OpenAI with the standard `OPENAI_API_KEY`.
3. The backend returns only an ephemeral client secret to the browser.
4. The browser creates a WebRTC session with OpenAI using that ephemeral secret at `/v1/realtime/calls`.
5. Microphone audio streams from the browser to OpenAI.
6. Spoken assistant audio streams back to the browser.
7. If the model requests a local tool, the browser forwards the function call to `/api/realtime/tool`.
8. The local backend executes the tool through the same permission policy and audit log.
9. The browser sends the tool result back into the Realtime session.

The standard API key never goes to the browser.

You do not need a separate "voice" API key. Use a valid OpenAI project key on the local backend, with billing/access enabled for Realtime models, then JARVIS mints short-lived client secrets for the browser. The starter config uses `echo` for a male-sounding voice; change `OPENAI_REALTIME_VOICE` in `.env` to customize it.

Server module:

- `voice/realtime_server.py` creates ephemeral session secrets.
- `ui/web_ui.py` exposes `/api/realtime/session` and `/api/realtime/tool`.

Session lifecycle:

- Click `Realtime` to create a new session.
- Browser requests microphone permission.
- Browser opens a WebRTC peer connection and a data channel.
- Click `Stop` to close the data channel, close the peer connection, and stop microphone tracks.
- If setup fails, JARVIS displays the error and text mode remains available.

Reconnection handling:

- Click `Realtime` again to create a fresh ephemeral session.
- If the peer connection drops, stop the session and reconnect.
- Ephemeral secrets are short-lived and should not be reused across sessions.

Local tool safety remains unchanged:

- Tool calls are never executed in the browser.
- Tool calls go to the trusted local backend.
- `config/permissions.json` still decides allow/confirm/block behavior.
- `data/actions.jsonl` still records every tool attempt.

## OpenAI Setup

Create a local `.env` file from the example:

```bash
cp .env.example .env
```

Then edit `.env`:

```bash
OPENAI_API_KEY="sk-your-real-key"
OPENAI_MODEL="gpt-5.4"
JARVIS_USE_OPENAI=true
```

Do not commit `.env`; it is ignored by git. If `OPENAI_API_KEY` is missing, `JARVIS_USE_OPENAI=false`, the SDK is missing, or the API request fails, JARVIS automatically uses the deterministic local fallback.

`memory/store.py` owns all persistent local memory. Keep memory writes explicit and auditable before allowing model-generated updates.

`voice/` is deliberately modular. `AudioRecorder`, `SpeechToText`, and `TextToSpeech` can be swapped later without changing the router or assistant core.

## Rich Research Reports

JARVIS can create richer local reports in addition to simple Markdown notes. Example:

```text
Jarvis, research Porsche 911 GT3 RS and create a full report on my Desktop with images and charts
```

The rich report pipeline is split into clear stages:

- `tools/report_generator.py`: orchestration for report requests.
- `tools/report_templates.py`: report type detection and section planning.
- `tools/image_manager.py`: local placeholder image assets, ready for future real image sources.
- `tools/statistics_extractor.py`: structured numeric facts when reliable local data is available.
- `tools/chart_generator.py`: chart rendering with `matplotlib` when installed, plus a standard-library PNG fallback.
- `tools/table_builder.py`: key facts and specifications tables.
- `tools/report_exporter.py`: Markdown, DOCX, and PDF export with safe fallbacks.
- `tools/asset_manager.py`: per-report asset folders under `data/report_assets`.

Supported report types:

- `general_topic_report`
- `company_report`
- `product_report`
- `car_report`
- `biography_report`

Supported export formats:

- Markdown: `.md`
- Word document: `.docx`
- PDF: `.pdf`

PDF export uses `reportlab` when available. If PDF rendering is unavailable, JARVIS saves a DOCX fallback and says so clearly.

Images and charts are local-first in this version. JARVIS creates clean placeholder images and chart PNGs locally, embeds them in DOCX/Markdown reports, and records metadata such as caption, source placeholder, attribution placeholder, and relevance. Future integrations can replace these providers with web image retrieval, user-provided assets, live source citations, OpenAI Responses API research, or comparison reports.

Report quality conventions:

- Titles are written as analyst-style report titles, not generic filenames.
- Executive summaries state the main interpretation before the details.
- Car reports separate market positioning, evolution, variants, performance interpretation, aerodynamics, technology, and ownership lens.
- Tables include analyst notes where useful, not only raw values.
- DOCX exports include document styles, spacing, captions, shaded table headers, and embedded chart/image assets.
- Charts are selected only when the system has structured numeric data; otherwise the report stays qualitative.

Filesystem safety stays restricted:

- Output files can only be created in Desktop, Documents, or the dedicated JARVIS output folder.
- Report assets are created only under `data/report_assets`.
- Existing files are not overwritten; duplicate names get a timestamped filename.
- JARVIS does not delete, move, or edit arbitrary files.

## Next Steps

1. Add verified web research and citations to rich reports.
2. Add real image search or curated user-provided image folders.
3. Improve PDF styling beyond the current local fallback path.
4. Add automatic Realtime reconnect on peer connection failure.
