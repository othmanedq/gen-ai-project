"""Assistant complet : un aiguilleur choisit entre le RAG simple et l'agent (« workflows avant agents »).

Mesuré sur les questions de réglage, avec un modèle local de 3 milliards de paramètres :
    le RAG seul      réussit les questions de récit (8 sur 8) mais invente dès qu'il faut compter ;
    l'agent seul     sait compter grâce à la table, mais se perd sur les questions de récit.
D'où ce workflow en deux temps, plus simple et plus fiable qu'un agent pour tout :
    1. un appel court au modèle classe la question : « recit » ou « chiffres » ;
    2. « recit » part vers le RAG (un seul appel), « chiffres » vers l'agent et ses outils.
Les garde-fous d'entrée s'appliquent avant, ceux de récupération et de sortie dans chaque chemin.
"""
from __future__ import annotations

import json
import time

from . import config, guardrails
from .agent import Agent, AgentResult, Step
from .llm import OllamaClient
from .retrieval import Retriever

ROUTER_PROMPT = """Classe la question dans une catégorie. Réponds en JSON : {"categorie": "recit"} ou {"categorie": "chiffres"}.

"chiffres" : il faut compter, classer ou comparer des résultats de course (le plus de victoires, combien de pilotes, quelle écurie a le plus gagné, quelle saison a le plus de courses), calculer un écart entre deux dates, ou trouver le vainqueur, la date ou la place sur la grille d'une course.
"recit" : il faut expliquer, définir, raconter ou décrire (que s'est-il passé, qu'est-ce que, pourquoi, quel surnom, quel accident, quel virage, description d'un circuit ou d'une voiture), ou la question ne porte pas sur la Formule 1. Une question sur le déroulé d'UNE course précise (abandons, arrivée, accident, météo, voiture de sécurité) est "recit", même si elle commence par « combien ».

Exemples :
"Quel pilote a le plus de pole positions à Monza ?" -> chiffres
"Combien de jours entre les deux titres de Fernando Alonso ?" -> chiffres
"Qui a gagné le Grand Prix d'Italie 1988 et depuis quelle place ?" -> chiffres
"Pourquoi le Grand Prix d'Espagne 1975 a-t-il été arrêté ?" -> recit
"Qu'est-ce que le DRS ?" -> recit
"Combien de spectateurs sont morts au Mans en 1955 ?" -> recit
"Combien de voitures ont été éliminées dans l'accident du départ du Grand Prix de Belgique 1998 ?" -> recit
"Quelle est la capitale de l'Italie ?" -> recit"""

ROUTER_SCHEMA = {"type": "object", "properties": {"categorie": {"type": "string", "enum": ["recit", "chiffres"]}},
                 "required": ["categorie"]}


class Assistant:
    """Point d'entrée unique de l'application et de l'évaluation."""

    def __init__(self, retriever: Retriever | None = None, llm: OllamaClient | None = None, use_guardrails: bool = True):
        self.llm = llm or OllamaClient()
        self.use_guardrails = use_guardrails
        self.agent = Agent(retriever or Retriever("contexte"), self.llm, use_guardrails)
        self.rag = self.agent.toolbox.rag

    def route(self, question: str) -> tuple[str, object]:
        """Classe la question ; renvoie (« recit » ou « chiffres », réponse brute du modèle)."""
        response = self.llm.chat([{"role": "system", "content": ROUTER_PROMPT}, {"role": "user", "content": question}],
                                 json_schema=ROUTER_SCHEMA, max_tokens=20)
        try:
            return json.loads(response.content)["categorie"], response
        except (json.JSONDecodeError, KeyError):
            return "recit", response                                   # en cas de doute : le chemin le plus simple

    def run(self, question: str) -> AgentResult:
        """Répond à une question : garde-fou d'entrée, aiguillage, puis RAG ou agent."""
        start = time.perf_counter()
        if self.use_guardrails and (pattern := guardrails.detect_injection(question)):
            return AgentResult(question, "Demande refusée : la question contient une instruction de manipulation.",
                               [], "haute", "bloque_entree", 0, route="aucune",
                               guardrail_events=[f"couche 1 : question bloquée (motif : {pattern})"])
        category, routing = self.route(question)
        if category == "chiffres":
            result = self.agent.run(question)
        else:
            result = self.answer_with_rag(question)
        result.route = "agent" if category == "chiffres" else "rag"
        result.tokens_in += routing.tokens_in
        result.tokens_out += routing.tokens_out
        result.theoretical_cost_usd += routing.theoretical_cost_usd
        result.latency_s = time.perf_counter() - start
        return result

    def answer_with_rag(self, question: str) -> AgentResult:
        """Chemin « recit » : un seul passage par le RAG, présenté comme une trace à une étape."""
        events: list[str] = []

        def drop_hit(hit) -> bool:
            if self.use_guardrails and guardrails.detect_injection(hit.text):
                events.append(f"couche 2 : passage écarté ({hit.chunk_id})")
                return True
            return False

        rag = self.rag.answer(question, drop_hit=drop_hit)
        step = Step(1, "Question de récit : recherche puis réponse citée.", "rag", {"query": question}, rag.answer,
                    not rag.valid, rag.tokens_in, rag.tokens_out, rag.retrieval_s + rag.generation_s)
        reason = "final_answer" if rag.valid else "sortie_non_valide"
        return AgentResult(question, rag.answer, rag.cited_docs, "moyenne", reason, 1, [step], events,
                           rag.tokens_in, rag.tokens_out, 0.0, rag.theoretical_cost_usd,
                           retrieved_docs=rag.retrieved_docs)
