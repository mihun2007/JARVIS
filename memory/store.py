"""SQLite-backed local memory store.

Schema overview:
- metadata: database schema version for migration-safe startup.
- app_aliases: user-defined aliases such as "music" -> "Spotify".
- workflows: named app/workflow groups stored as JSON lists.
- learned_commands: user-taught phrases mapped to safe local tool calls.
- preferences: simple key/value user preferences.
- command_history: recent commands and assistant outcomes.
- notes: compatibility table for free-form remembered notes.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


SCHEMA_VERSION = 2


@dataclass
class MemoryStore:
    """Persist local assistant memory in SQLite."""

    path: Path

    def __post_init__(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def initialize(self) -> None:
        """Create tables if the database does not exist."""
        with self._connect() as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS app_aliases (
                    alias TEXT PRIMARY KEY,
                    app_name TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS workflows (
                    name TEXT PRIMARY KEY,
                    definition_json TEXT NOT NULL,
                    description TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS learned_commands (
                    trigger TEXT PRIMARY KEY,
                    tool_name TEXT NOT NULL,
                    arguments_json TEXT NOT NULL,
                    description TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS preferences (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS command_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    command TEXT NOT NULL,
                    intent TEXT,
                    result TEXT,
                    success INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    note TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            db.execute(
                """
                INSERT INTO metadata (key, value)
                VALUES ('schema_version', ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (str(SCHEMA_VERSION),),
            )

    def save_preference(self, key: str, value: str) -> None:
        """Save a user preference by key."""
        self._upsert_key_value("preferences", key, value)

    def read_preference(self, key: str) -> Optional[str]:
        """Read a user preference by key."""
        return self._read_key_value("preferences", key)

    def save_app_alias(self, alias: str, app_name: str) -> None:
        """Save a preferred app alias, such as 'browser' -> 'Safari'."""
        self._upsert_key_value("app_aliases", alias, app_name, value_column="app_name")

    def read_app_alias(self, alias: str) -> Optional[str]:
        """Read a preferred app alias."""
        return self._read_key_value("app_aliases", alias, value_column="app_name")

    def list_app_aliases(self) -> Dict[str, str]:
        with self._connect() as db:
            rows = db.execute("SELECT alias, app_name FROM app_aliases ORDER BY alias").fetchall()
        return {row["alias"]: row["app_name"] for row in rows}

    def save_workflow_definition(
        self,
        name: str,
        steps: List[str],
        description: str = "",
    ) -> None:
        """Save a named workflow as a list of app aliases or app names."""
        workflow_name = self._normalize_key(name)
        now = self._now()
        payload = json.dumps({"steps": steps}, sort_keys=True)
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO workflows (name, definition_json, description, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    definition_json = excluded.definition_json,
                    description = excluded.description,
                    updated_at = excluded.updated_at
                """,
                (workflow_name, payload, description, now, now),
            )

    def fetch_workflow(self, name: str) -> Optional[Dict[str, Any]]:
        """Fetch a named workflow definition."""
        workflow_name = self._normalize_key(name)
        with self._connect() as db:
            row = db.execute(
                """
                SELECT name, definition_json, description
                FROM workflows
                WHERE name = ?
                """,
                (workflow_name,),
            ).fetchone()
        if row is None:
            return None
        definition = json.loads(row["definition_json"])
        return {
            "name": row["name"],
            "steps": list(definition.get("steps", [])),
            "description": row["description"] or "",
        }

    def list_workflows(self) -> List[Dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT name, definition_json, description FROM workflows ORDER BY name"
            ).fetchall()
        workflows = []
        for row in rows:
            definition = json.loads(row["definition_json"])
            workflows.append(
                {
                    "name": row["name"],
                    "steps": list(definition.get("steps", [])),
                    "description": row["description"] or "",
                }
            )
        return workflows

    def save_learned_command(
        self,
        trigger: str,
        tool_name: str,
        arguments: Dict[str, Any],
        description: str = "",
    ) -> None:
        """Teach JARVIS a phrase that maps to a safe local tool call."""
        normalized_trigger = self._normalize_key(trigger)
        if not normalized_trigger:
            return
        now = self._now()
        payload = json.dumps(arguments, sort_keys=True)
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO learned_commands (
                    trigger, tool_name, arguments_json, description, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(trigger) DO UPDATE SET
                    tool_name = excluded.tool_name,
                    arguments_json = excluded.arguments_json,
                    description = excluded.description,
                    updated_at = excluded.updated_at
                """,
                (
                    normalized_trigger,
                    tool_name.strip(),
                    payload,
                    description.strip(),
                    now,
                    now,
                ),
            )

    def fetch_learned_command(self, trigger: str) -> Optional[Dict[str, Any]]:
        """Fetch a taught command by its trigger phrase."""
        normalized_trigger = self._normalize_key(trigger)
        with self._connect() as db:
            row = db.execute(
                """
                SELECT trigger, tool_name, arguments_json, description
                FROM learned_commands
                WHERE trigger = ?
                """,
                (normalized_trigger,),
            ).fetchone()
        if row is None:
            return None
        return {
            "trigger": row["trigger"],
            "tool_name": row["tool_name"],
            "arguments": json.loads(row["arguments_json"]),
            "description": row["description"] or "",
        }

    def list_learned_commands(self) -> List[Dict[str, Any]]:
        """List taught command phrases."""
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT trigger, tool_name, arguments_json, description
                FROM learned_commands
                ORDER BY trigger
                """
            ).fetchall()
        return [
            {
                "trigger": row["trigger"],
                "tool_name": row["tool_name"],
                "arguments": json.loads(row["arguments_json"]),
                "description": row["description"] or "",
            }
            for row in rows
        ]

    def save_command_history(
        self,
        command: str,
        intent: str,
        result: str,
        success: bool,
    ) -> None:
        """Store a recent command and outcome."""
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO command_history (command, intent, result, success, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (command, intent, result, 1 if success else 0, self._now()),
            )

    def list_recent_commands(self, limit: int = 10) -> List[Dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT command, intent, result, success, created_at
                FROM command_history
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def add_note(self, note: str) -> None:
        """Compatibility helper for free-form notes."""
        note = note.strip()
        if not note:
            return
        with self._connect() as db:
            db.execute(
                "INSERT INTO notes (note, created_at) VALUES (?, ?)",
                (note, self._now()),
            )

    def list_notes(self) -> List[str]:
        with self._connect() as db:
            rows = db.execute("SELECT note FROM notes ORDER BY id").fetchall()
        return [row["note"] for row in rows]

    def _upsert_key_value(
        self,
        table: str,
        key: str,
        value: str,
        value_column: str = "value",
    ) -> None:
        key = self._normalize_key(key)
        now = self._now()
        with self._connect() as db:
            db.execute(
                f"""
                INSERT INTO {table} ({'alias' if table == 'app_aliases' else 'key'}, {value_column}, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT({'alias' if table == 'app_aliases' else 'key'}) DO UPDATE SET
                    {value_column} = excluded.{value_column},
                    updated_at = excluded.updated_at
                """,
                (key, value.strip(), now, now),
            )

    def _read_key_value(
        self,
        table: str,
        key: str,
        value_column: str = "value",
    ) -> Optional[str]:
        key = self._normalize_key(key)
        key_column = "alias" if table == "app_aliases" else "key"
        with self._connect() as db:
            row = db.execute(
                f"SELECT {value_column} FROM {table} WHERE {key_column} = ?",
                (key,),
            ).fetchone()
        if row is None:
            return None
        return str(row[value_column])

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    def _normalize_key(self, key: str) -> str:
        return " ".join(key.strip().lower().split())

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()
