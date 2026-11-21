"""Baseline : UN seul prompt LLM « écris des tests pytest pour ce code », sans MCP, sans boucle, sans outil.

Le modèle reçoit le code du SUT et les exigences ; la suite produite est ensuite mesurée exactement comme
celle des agents (bugs détectés, faux positifs, score de mutation, couverture des exigences).
"""

from __future__ import annotations

import re
from pathlib import Path

from server import config

PROMPT = """Écris une suite de tests pytest complète pour le code Python ci-dessous (package `payroll_service`,
importable tel quel, ex. `from payroll_service.hours import gross_pay`). Les exigences sont données : les
résultats attendus doivent venir des exigences. Marque chaque test avec @pytest.mark.req("REQ-xxx") pour
l'exigence qu'il vérifie. Réponds UNIQUEMENT avec un bloc ```python contenant le fichier de tests.

# Exigences
{requirements}

# Code
{code}
"""


def build_prompt(target: Path | None = None) -> str:
    tgt = target or (config.sut_dir() / "v1_buggy")
    code = "\n\n".join(f"# --- payroll_service/{f.name}\n{f.read_text(encoding='utf-8')}"
                       for f in sorted((tgt / "payroll_service").glob("*.py")) if f.stem not in ("__init__",))
    return PROMPT.format(requirements=config.requirements_path().read_text(encoding="utf-8"), code=code)


def extract_code(text: str) -> str:
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.S)
    code = max(blocks, key=len) if blocks else text
    if "import pytest" not in code:
        code = "import pytest\n" + code
    return code


async def generate(llm_kind: str, out_dir: Path, seed: int = 0) -> dict:
    """Appelle le LLM une fois et écrit ``out_dir/test_baseline.py``. Renvoie tokens et coût."""
    prompt = build_prompt()
    out_dir.mkdir(parents=True, exist_ok=True)
    if llm_kind == "anthropic":
        import anthropic

        from client.llm import PRICES

        client = anthropic.AsyncAnthropic()
        import os
        model = os.environ.get("TF_MODEL", "claude-opus-5-5")
        async with client.messages.stream(model=model, max_tokens=32000, thinking={"type": "adaptive"},
                                          output_config={"effort": os.environ.get("TF_EFFORT", "medium")},
                                          messages=[{"role": "user", "content": prompt}]) as stream:
            msg = await stream.get_final_message()
        if msg.stop_reason == "refusal":
            text = ""
        else:
            text = "".join(b.text for b in msg.content if b.type == "text")
        pin, pout = PRICES.get(model, (4.0, 20.0))
        tin, tout = msg.usage.input_tokens, msg.usage.output_tokens
        cost = (tin * pin + tout * pout) / 1e6
    elif llm_kind == "ollama":
        import os

        import httpx

        model = os.environ.get("OLLAMA_MODEL", "llama3.2")
        async with httpx.AsyncClient(timeout=900) as c:
            r = await c.post(os.environ.get("OLLAMA_HOST", "http://localhost:11434") + "/api/chat", json={
                "model": model, "stream": False, "messages": [{"role": "user", "content": prompt}],
                "options": {"temperature": 0, "seed": seed, "num_ctx": 16384}})
            r.raise_for_status()
            d = r.json()
        text, tin, tout, cost = d["message"]["content"], d.get("prompt_eval_count", 0), d.get("eval_count", 0), 0.0
    else:
        raise ValueError("la baseline nécessite un vrai LLM (anthropic ou ollama)")
    code = extract_code(text)
    try:
        compile(code, "baseline", "exec")
        syntax_ok = True
    except SyntaxError:
        syntax_ok = False
    (out_dir / "test_baseline.py").write_text(code, encoding="utf-8", newline="\n")
    return {"input_tokens": tin, "output_tokens": tout, "cost_usd": round(cost, 4), "syntax_ok": syntax_ok,
            "llm_requests": 1, "calls": 0}
