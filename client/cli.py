"""CLI : ``python -m client.cli "besoin..." --profile standard`` ou ``--list-tools``."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from client.mcp_session import MCPSession


async def _list_tools() -> None:
    async with MCPSession() as s:
        for t in s.tools:
            first = (t.description or "").strip().splitlines()[0] if t.description else ""
            print(f"{t.name:28s} {first}")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="client.cli", description="Agents de test TestForge (client MCP)")
    p.add_argument("need", nargs="?", help="Besoin de test en langage naturel")
    p.add_argument("--list-tools", action="store_true")
    p.add_argument("--profile", default="standard", choices=["low", "standard", "critical"])
    p.add_argument("--llm", default=None, help="anthropic | ollama | scripted (défaut : auto)")
    p.add_argument("--max-calls", type=int, default=25)
    p.add_argument("--json", action="store_true", help="Sortie JSON du résultat")
    a = p.parse_args(argv)
    if a.list_tools:
        asyncio.run(_list_tools())
        return 0
    if not a.need:
        p.error("un besoin est requis (ou --list-tools)")
    from client.orchestrator import run_need

    result = asyncio.run(run_need(a.need, profile=a.profile, llm=a.llm, max_calls=a.max_calls))
    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    else:
        print(result.get("summary", ""))
        print(f"\nOutils appelés : {', '.join(result.get('tools_called', []))}")
        if result.get("report_path"):
            print(f"Rapport : {result['report_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
