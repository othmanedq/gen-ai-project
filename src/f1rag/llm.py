"""Client du modèle de langage local (Ollama), avec mesure systématique des tokens et de la latence.

Repris du projet châteaux, sans le client d'API payante : ici tout est local et gratuit.
Format des messages : {"role": "system" | "user" | "assistant" | "tool", "content": str}
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import requests

from . import config


@dataclass
class LLMResponse:
    """Une réponse du modèle et tout ce qu'on mesure dessus."""
    content: str
    tool_calls: list[dict] = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    latency_s: float = 0.0
    stop_reason: str = ""
    model: str = ""

    @property
    def theoretical_cost_usd(self) -> float:
        """Coût qu'aurait cet appel au tarif de référence (le coût réel est nul)."""
        price = config.REFERENCE_PRICE_PER_MTOK
        return (self.tokens_in * price["input"] + self.tokens_out * price["output"]) / 1e6


class OllamaClient:
    """Appelle un modèle servi par Ollama sur la machine."""

    def __init__(self, model: str = config.GENERATOR_MODEL, host: str = config.OLLAMA_HOST):
        self.model, self.host = model, host

    def chat(self, messages: list[dict], tools: list[dict] | None = None, json_schema: dict | None = None,
             temperature: float = 0.0, max_tokens: int = config.MAX_OUTPUT_TOKENS,
             num_ctx: int = config.NUM_CTX) -> LLMResponse:
        """Envoie une conversation ; `json_schema` force une sortie structurée, `tools` propose des outils."""
        body = {"model": self.model, "messages": messages, "stream": False,
                "options": {"temperature": temperature, "num_ctx": num_ctx,
                            "num_predict": max_tokens, "seed": config.SEED}}
        if tools:
            body["tools"] = [{"type": "function", "function": tool} for tool in tools]
        if json_schema:
            body["format"] = json_schema
        start = time.perf_counter()
        for attempt in range(2):                      # v2 : un seul nouvel essai si le serveur Ollama échoue
            try:
                response = requests.post(f"{self.host}/api/chat", json=body, timeout=600)
                response.raise_for_status()
                break
            except (requests.ConnectionError, requests.HTTPError) as err:
                status = getattr(err.response, "status_code", None)
                if attempt == 1 or (status is not None and status < 500):
                    raise                             # erreur du client (4xx) ou deuxième échec : on abandonne
                time.sleep(2)                         # erreur 5xx ou connexion coupée (q22 du run final v1)
        data = response.json()
        message = data.get("message", {})
        calls = [{"name": call["function"]["name"], "arguments": call["function"].get("arguments") or {}}
                 for call in message.get("tool_calls") or []]
        return LLMResponse(
            content=message.get("content", ""), tool_calls=calls,
            tokens_in=data.get("prompt_eval_count", 0), tokens_out=data.get("eval_count", 0),
            latency_s=time.perf_counter() - start,
            stop_reason="tool_use" if calls else data.get("done_reason", "stop"), model=self.model)
