"""Les outils sont exposés et appelables via le protocole MCP (stdio)."""

import asyncio

from client.mcp_session import MCPSession

DESIGN = {"generate_boundary_values", "generate_equivalence_classes", "generate_decision_table",
          "generate_pairwise", "generate_property_tests"}


def _with_session(tmp_path, coro):
    async def go():
        async with MCPSession(trace_path=tmp_path / "t.jsonl", env={"TF_ARTIFACTS": str(tmp_path / "a")}) as s:
            return await coro(s)
    return asyncio.run(go())


def test_design_tools_over_mcp(tmp_path):
    async def f(s):
        assert DESIGN <= set(s.tool_names())
        for t in s.tools:  # descriptions : quand utiliser / quand ne pas utiliser / exemple
            if t.name in DESIGN:
                d = t.description
                assert "Utiliser QUAND" in d and "NE PAS utiliser" in d and "Exemple" in d, t.name
        return await s.call("generate_boundary_values", {"kind": "int", "min": 0, "max": 60, "name": "hours"})

    assert _with_session(tmp_path, f)["list"] == [-1, 0, 1, 59, 60, 61]
