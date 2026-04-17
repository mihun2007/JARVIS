"""Responses API tool schemas for local JARVIS tools."""

from __future__ import annotations

import copy
from typing import Any, Dict, List


def get_tool_schemas() -> List[Dict[str, Any]]:
    """Return model-visible tool definitions for safe local actions."""
    return [
        {
            "type": "function",
            "name": "open_browser",
            "description": "Open the user's configured default browser app.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
                "additionalProperties": False,
            },
            "strict": True,
        },
        {
            "type": "function",
            "name": "open_url",
            "description": "Open a safe http or https URL in the user's browser. Known site names such as youtube, gmail, google, github, notion, canva, figma, whatsapp web, and telegram web may also be passed as aliases. Do not use this tool for confirmation words like yes, no, ok, confirm, da, or nu.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "The http or https URL to open.",
                    }
                },
                "required": ["url"],
                "additionalProperties": False,
            },
            "strict": True,
        },
        {
            "type": "function",
            "name": "open_app",
            "description": "Open a configured local macOS app by alias or app name.",
            "parameters": {
                "type": "object",
                "properties": {
                    "app_name": {
                        "type": "string",
                        "description": "The app alias or macOS app name to open.",
                    }
                },
                "required": ["app_name"],
                "additionalProperties": False,
            },
            "strict": True,
        },
        {
            "type": "function",
            "name": "close_app",
            "description": "Ask macOS to quit a configured local app by alias or app name.",
            "parameters": {
                "type": "object",
                "properties": {
                    "app_name": {
                        "type": "string",
                        "description": "The app alias or macOS app name to close.",
                    }
                },
                "required": ["app_name"],
                "additionalProperties": False,
            },
            "strict": True,
        },
        {
            "type": "function",
            "name": "open_work_setup",
            "description": "Open the user's default work setup workflow.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
                "additionalProperties": False,
            },
            "strict": True,
        },
        {
            "type": "function",
            "name": "run_workflow",
            "description": "Run a named local workflow such as work_mode, coding_mode, or editing_mode.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "The workflow name to run.",
                    }
                },
                "required": ["name"],
                "additionalProperties": False,
            },
            "strict": True,
        },
        {
            "type": "function",
            "name": "save_current_setup",
            "description": "Save the current captured local setup as a reusable learned command. Use this only when the user explicitly says to remember or save the current setup as a named mode.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command_name": {
                        "type": "string",
                        "description": "The user-defined name, such as trading mode, business mode, or coding mode.",
                    }
                },
                "required": ["command_name"],
                "additionalProperties": False,
            },
            "strict": True,
        },
        {
            "type": "function",
            "name": "preview_workflow",
            "description": "Preview the steps, tools, risk level, and validation result for a learned command or workflow without executing it.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "The learned command or workflow name to preview.",
                    }
                },
                "required": ["name"],
                "additionalProperties": False,
            },
            "strict": True,
        },
        {
            "type": "function",
            "name": "create_document",
            "description": "Create a structured local document about a topic in an approved output folder. Supports md, txt, and docx.",
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string", "description": "The document topic."},
                    "file_type": {"type": "string", "description": "One of md, txt, or docx."},
                    "location": {"type": "string", "description": "One of desktop, documents, or jarvis."},
                },
                "required": ["topic"],
                "additionalProperties": False,
            },
            "strict": True,
        },
        {
            "type": "function",
            "name": "create_report",
            "description": "Create a rich local research report with sections, tables, local placeholder images, statistics, and charts when reliable numeric data exists. Supports docx, md, and pdf with fallback.",
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string", "description": "The report topic."},
                    "file_type": {"type": "string", "description": "One of docx, md, or pdf."},
                    "location": {"type": "string", "description": "One of desktop, documents, or jarvis."},
                    "include_images": {"type": "boolean", "description": "Whether to include report images."},
                    "include_charts": {"type": "boolean", "description": "Whether to include charts if numeric data is available."},
                },
                "required": ["topic"],
                "additionalProperties": False,
            },
            "strict": True,
        },
        {
            "type": "function",
            "name": "preview_document",
            "description": "Preview a structured research document without saving a file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string", "description": "The document topic."},
                    "file_type": {"type": "string", "description": "One of md, txt, or docx."},
                    "location": {"type": "string", "description": "One of desktop, documents, or jarvis."},
                },
                "required": ["topic"],
                "additionalProperties": False,
            },
            "strict": True,
        },
        {
            "type": "function",
            "name": "preview_report",
            "description": "Preview a rich report without saving a file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string", "description": "The report topic."},
                    "file_type": {"type": "string", "description": "One of docx, md, or pdf."},
                    "location": {"type": "string", "description": "One of desktop, documents, or jarvis."},
                    "include_images": {"type": "boolean"},
                    "include_charts": {"type": "boolean"},
                },
                "required": ["topic"],
                "additionalProperties": False,
            },
            "strict": True,
        },
        {
            "type": "function",
            "name": "save_text_file",
            "description": "Save text content as a .txt file in an approved output folder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filename": {"type": "string"},
                    "content": {"type": "string"},
                    "location": {"type": "string"},
                },
                "required": ["filename", "content"],
                "additionalProperties": False,
            },
            "strict": True,
        },
        {
            "type": "function",
            "name": "save_markdown_file",
            "description": "Save Markdown content as a .md file in an approved output folder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filename": {"type": "string"},
                    "content": {"type": "string"},
                    "location": {"type": "string"},
                },
                "required": ["filename", "content"],
                "additionalProperties": False,
            },
            "strict": True,
        },
        {
            "type": "function",
            "name": "save_docx_file",
            "description": "Save content as a .docx file in an approved output folder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filename": {"type": "string"},
                    "content": {"type": "string"},
                    "location": {"type": "string"},
                },
                "required": ["filename", "content"],
                "additionalProperties": False,
            },
            "strict": True,
        },
        {
            "type": "function",
            "name": "adjust_volume",
            "description": "Safely adjust the local macOS output volume. Supports action values: up, down, mute, unmute, set.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["up", "down", "mute", "unmute", "set"],
                        "description": "The volume action to perform.",
                    },
                    "value": {
                        "type": ["integer", "null"],
                        "description": "Optional percentage for action=set, from 0 to 100. Use null for other actions.",
                    },
                },
                "required": ["action", "value"],
                "additionalProperties": False,
            },
            "strict": True,
        },
        {
            "type": "function",
            "name": "adjust_brightness",
            "description": "Safely raise or lower local macOS screen brightness by a small number of steps.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["up", "down"],
                        "description": "Whether to raise or lower brightness.",
                    },
                    "value": {
                        "type": ["integer", "null"],
                        "description": "Optional number of key-press steps from 1 to 10. Use null for the default.",
                    },
                },
                "required": ["action", "value"],
                "additionalProperties": False,
            },
            "strict": True,
        },
    ]


def get_realtime_tool_schemas() -> List[Dict[str, Any]]:
    """Return Realtime-compatible tool schemas.

    Realtime session creation currently rejects the Responses API `strict`
    field on function tools, so keep strict schemas for Responses and strip
    incompatible fields for Realtime.
    """
    schemas = copy.deepcopy(get_tool_schemas())
    for schema in schemas:
        schema.pop("strict", None)
    return schemas
