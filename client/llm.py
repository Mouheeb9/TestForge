"""Interface LLM abstraite + implémentations Anthropic, Ollama (local) et Scripted (déterministe, hors-ligne).

Chaque ``step`` = un tour du modèle : il renvoie du texte et/ou des appels d'outils. La boucle tool-use
(exécuter les outils via MCP et réinjecter les résultats) est dans ``client/agents.py``.
"""

from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class LLMResponse:
    text: str
    tool_calls: list[ToolCall]
    stop_reason: str
    assistant_message: dict[str, Any]  # message à réinjecter tel quel dans l'historique
    input_tokens: int = 0
    output_tokens: int = 0
    raw: Any = None


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    requests: int = 0

    def add(self, r: LLMResponse) -> None:
        self.input_tokens += r.input_tokens
        self.output_tokens += r.output_tokens
        self.requests += 1


class LLMClient(ABC):
    name = "abstract"
    model = ""

    @abstractmethod
    async def step(self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]],
                   agent: str = "") -> LLMResponse: ...

    @staticmethod
    def tool_results_message(results: list[tuple[ToolCall, str, bool]]) -> list[dict[str, Any]]:
        """Messages à ajouter après exécution des outils (format Anthropic par défaut)."""
        return [{"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": c.id, "content": out, "is_error": err} for c, out, err in results]}]

    def cost_usd(self, usage: Usage) -> float:
        return 0.0


# ----------------------------------------------------------------- Anthropic

PRICES = {  # $ / 1M tokens (entrée, sortie)
    "claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50),
    "claude-fable-5-2": (8.0, 40.0),
}


class AnthropicLLM(LLMClient):
    """Boucle tool-use sur l'API Messages (thinking adaptatif, repli serveur en cas de refus)."""

    name = "anthropic"

    def __init__(self, model: str | None = None, effort: str | None = None, max_tokens: int = 16000) -> None:
        import anthropic

        self.client = anthropic.AsyncAnthropic()  # ANTHROPIC_API_KEY ou profil `ant auth login`
        self.model = model or os.environ.get("TF_MODEL", "claude-opus-5-5")
        self.effort = effort or os.environ.get("TF_EFFORT", "medium")
        self.max_tokens = max_tokens

    async def step(self, system, messages, tools, agent=""):
        import anthropic

        kwargs: dict[str, Any] = dict(
            model=self.model, max_tokens=self.max_tokens, system=system, messages=messages, tools=tools,
            thinking={"type": "adaptive"}, output_config={"effort": self.effort},
        )
        if self.model in ("claude-opus-5-5", "claude-fable-5-2", "claude-sonnet-5-5"):
            kwargs |= {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        try:
            resp = await self.client.beta.messages.create(**kwargs)
        except anthropic.RateLimitError:
            raise
        except anthropic.APIStatusError as exc:
            raise RuntimeError(f"API Anthropic : {exc.status_code} {exc.message}") from exc
        if resp.stop_reason == "refusal":
            cat = getattr(resp.stop_details, "category", None) if resp.stop_details else None
            text = f"[refus du modèle, catégorie {cat}]"
            return LLMResponse(text, [], "refusal", {"role": "assistant", "content": resp.content},
                               resp.usage.input_tokens, resp.usage.output_tokens, resp)
        text = "".join(b.text for b in resp.content if b.type == "text")
        calls = [ToolCall(b.id, b.name, dict(b.input)) for b in resp.content if b.type == "tool_use"]
        # Le contenu complet (blocs thinking compris) est réinjecté tel quel dans l'historique.
        return LLMResponse(text, calls, resp.stop_reason or "end_turn",
                           {"role": "assistant", "content": resp.content},
                           resp.usage.input_tokens, resp.usage.output_tokens, resp)

    def cost_usd(self, usage):
        pin, pout = PRICES.get(self.model, (4.0, 20.0))
        return round((usage.input_tokens * pin + usage.output_tokens * pout) / 1e6, 4)


# -------------------------------------------------------------------- Ollama


class OllamaLLM(LLMClient):
    """Modèle local via l'API native d'Ollama (/api/chat avec outils)."""

    name = "ollama"

    def __init__(self, model: str | None = None, host: str | None = None) -> None:
        self.model = model or os.environ.get("OLLAMA_MODEL", "llama3.2")
        self.host = host or os.environ.get("OLLAMA_HOST", "http://localhost:11434")
        self._n = 0
        self.seed = int(os.environ.get("TF_SEED", "0"))
        self.temperature = float(os.environ.get("TF_TEMPERATURE", "0.2"))

    @staticmethod
    def available(host: str | None = None) -> bool:
        import httpx

        try:
            return httpx.get((host or os.environ.get("OLLAMA_HOST", "http://localhost:11434")) + "/api/tags",
                             timeout=2).status_code == 200
        except httpx.HTTPError:
            return False

    async def step(self, system, messages, tools, agent=""):
        import httpx

        msgs = [{"role": "system", "content": system}] + messages
        otools = [{"type": "function", "function": {"name": t["name"], "description": t["description"][:900],
                                                    "parameters": t["input_schema"]}} for t in tools]
        async with httpx.AsyncClient(timeout=600) as c:
            r = await c.post(f"{self.host}/api/chat", json={"model": self.model, "messages": msgs, "tools": otools,
                                                            "stream": False, "options": {"temperature": self.temperature, "seed": self.seed,
                                                                        "num_ctx": 16384}})
            r.raise_for_status()
            data = r.json()
        msg = data.get("message", {})
        calls = []
        for tc in msg.get("tool_calls") or []:
            self._n += 1
            fn = tc.get("function", {})
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            calls.append(ToolCall(f"call_{self._n}", fn.get("name", ""), args))
        assistant = {"role": "assistant", "content": msg.get("content", ""), "tool_calls": msg.get("tool_calls") or []}
        return LLMResponse(msg.get("content", ""), calls, "tool_use" if calls else "end_turn", assistant,
                           data.get("prompt_eval_count", 0), data.get("eval_count", 0), data)

    @staticmethod
    def tool_results_message(results):
        return [{"role": "tool", "content": out, "tool_name": c.name} for c, out, _ in results]


# ------------------------------------------------------------------ Scripted


@dataclass
class ScriptedLLM(LLMClient):
    """Politique déterministe (rejouable, sans réseau) : un « testeur expert » codé en dur par agent.

    Ce n'est PAS un LLM : sert à la démo hors-ligne, aux tests d'intégration et de référence haute dans
    l'évaluation. La politique de chaque agent est dans ``client/scripted.py``.
    """

    name: str = "scripted"
    model: str = "scripted-playbook"
    _counter: int = field(default=0)

    async def step(self, system, messages, tools, agent=""):
        from client.scripted import next_action

        allowed = {t["name"] for t in tools}
        text, calls = next_action(agent, messages, allowed)
        out = []
        for name, args in calls:
            self._counter += 1
            out.append(ToolCall(f"s{self._counter}", name, args))
        content: list[dict[str, Any]] = ([{"type": "text", "text": text}] if text else []) + [
            {"type": "tool_use", "id": c.id, "name": c.name, "input": c.input} for c in out]
        return LLMResponse(text, out, "tool_use" if out else "end_turn", {"role": "assistant", "content": content})


def make_llm(kind: str | None = None) -> LLMClient:
    kind = (kind or os.environ.get("TF_LLM", "auto")).lower()
    if kind == "auto":
        if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
            kind = "anthropic"
        else:
            kind = "scripted"
    if kind == "anthropic":
        return AnthropicLLM()
    if kind == "ollama":
        return OllamaLLM()
    if kind == "scripted":
        return ScriptedLLM()
    raise ValueError(f"backend LLM inconnu : {kind}")
