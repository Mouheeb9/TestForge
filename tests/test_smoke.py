import asyncio

from client.mcp_session import MCPSession


def test_ping_over_stdio(tmp_path):
    async def go():
        async with MCPSession(trace_path=tmp_path / "t.jsonl") as s:
            assert "ping" in s.tool_names()
            return await s.call("ping")

    assert asyncio.run(go()) == "pong"
    assert (tmp_path / "t.jsonl").read_text(encoding="utf-8").count('"tool": "ping"') == 1
