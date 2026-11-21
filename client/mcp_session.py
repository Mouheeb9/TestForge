"""Connexion stdio au serveur MCP testforge + conversion des outils MCP au format Anthropic.

Chaque appel d'outil est journalisé dans ``logs/trace.jsonl`` (outil, arguments, durée, statut).
"""

from __future__ import annotations

import json
import os
import sys
import time
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def default_trace_path() -> Path:
    return Path(os.environ.get("TF_TRACE", PROJECT_ROOT / "logs" / "trace.jsonl"))


class MCPSession:
    """Session cliente MCP asynchrone. Usage : ``async with MCPSession() as s: await s.call("ping")``."""

    def __init__(self, env: dict[str, str] | None = None, trace_path: Path | None = None,
                 run_id: str | None = None) -> None:
        self._stack = AsyncExitStack()
        self.session: ClientSession | None = None
        self.env = {**os.environ, **(env or {})}
        self.trace_path = trace_path or default_trace_path()
        self.run_id = run_id or time.strftime("%Y%m%d-%H%M%S")
        self.tools: list[Any] = []
        self.calls: list[dict[str, Any]] = []

    async def __aenter__(self) -> MCPSession:
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "server.main"], cwd=str(PROJECT_ROOT), env=self.env
        )
        read, write = await self._stack.enter_async_context(stdio_client(params))
        self.session = await self._stack.enter_async_context(ClientSession(read, write))
        await self.session.initialize()
        self.tools = (await self.session.list_tools()).tools
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._stack.aclose()

    # ------------------------------------------------------------------ outils
    def tool_names(self) -> list[str]:
        return [t.name for t in self.tools]

    def anthropic_tools(self, allowed: list[str] | None = None) -> list[dict[str, Any]]:
        """Convertit ``tool.inputSchema`` MCP vers le format ``tools`` de l'API Anthropic."""
        out = []
        for t in self.tools:
            if allowed is not None and t.name not in allowed:
                continue
            out.append({"name": t.name, "description": t.description or "", "input_schema": t.inputSchema})
        return out

    async def call(self, name: str, arguments: dict[str, Any] | None = None, agent: str = "") -> Any:
        assert self.session is not None, "session non ouverte"
        t0 = time.perf_counter()
        res = await self.session.call_tool(name, arguments or {})
        dt = time.perf_counter() - t0
        text = "".join(getattr(c, "text", "") for c in res.content)
        try:
            payload: Any = json.loads(text)
        except (json.JSONDecodeError, TypeError):
            payload = text
        record = {
            "run_id": self.run_id, "ts": time.time(), "agent": agent, "tool": name,
            "args": arguments or {}, "duration_s": round(dt, 4), "is_error": bool(res.isError),
            "result_chars": len(text),
        }
        self.calls.append(record)
        self._trace(record)
        if res.isError:
            return {"error": text}
        return payload

    def _trace(self, record: dict[str, Any]) -> None:
        self.trace_path.parent.mkdir(parents=True, exist_ok=True)
        with self.trace_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

    # --------------------------------------------------------------- resources
    async def read_resource(self, uri: str) -> str:
        assert self.session is not None
        res = await self.session.read_resource(uri)  # type: ignore[arg-type]
        return "".join(getattr(c, "text", "") for c in res.contents)

    async def list_prompts(self) -> list[str]:
        assert self.session is not None
        return [p.name for p in (await self.session.list_prompts()).prompts]
