"""Les cinq outils de l'agent : nom clair, description précise, schéma JSON, arguments validés.

Moindre privilège (pattern 8 du cours) : tous les outils lisent, aucun n'écrit. La base est
ouverte en lecture seule et la calculatrice n'utilise jamais `eval`.
"""
from __future__ import annotations

import ast
import datetime as dt
import operator
import re
import sqlite3
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from . import config, guardrails
from .retrieval import Retriever

SCHEMA_HELP = (
    "Vue SQL `resultats` : une ligne par pilote et par course, de 1950 à 2026. Colonnes : saison (entier), manche, "
    "date ('AAAA-MM-JJ'), grand_prix (nom ANGLAIS, ex. 'Italian Grand Prix', 'Belgian Grand Prix', 'German Grand Prix'), "
    "circuit (ex. 'Autodromo Nazionale di Monza'), ville, pays (anglais : 'France', 'Italy', 'UK', 'USA', 'Germany', 'Monaco'), "
    "pilote (ex. 'Jim Clark', 'Niki Lauda', 'Nelson Piquet'), nationalite (anglais : 'French', 'British', 'German', "
    "'Brazilian'), date_naissance, ecurie (ex. 'Williams', 'Lotus', 'Brabham'), grille (place au départ), "
    "position (1 = vainqueur, NULL = non classé), points, tours, statut, doc_id (ex. 'GP-1988-12').")


class SearchArgs(BaseModel):
    query: str = Field(min_length=2)
    season: int | None = None
    doc_type: Literal["grand_prix", "saison", "pilote", "circuit"] | None = None


class StatsArgs(BaseModel):
    sql: str = Field(min_length=6)


class CalculatorArgs(BaseModel):
    expression: str = Field(min_length=1, max_length=200)


class DaysArgs(BaseModel):
    date1: dt.date
    date2: dt.date


class FinalArgs(BaseModel):
    answer: str = Field(min_length=2)
    sources: list[str] = Field(default_factory=list)
    confidence: Literal["haute", "moyenne", "faible"] = "moyenne"


def spec(name: str, description: str, properties: dict, required: list[str]) -> dict:
    """Fabrique la description d'un outil au format attendu par le modèle."""
    return {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required}}


TOOL_SPECS = [
    spec("search", "Cherche dans les articles Wikipédia sur la Formule 1 (récits de courses, saisons, pilotes, circuits) "
         "et renvoie une réponse rédigée avec ses sources. À utiliser pour raconter, expliquer ou définir. "
         "Ne sait PAS compter ni classer.",
         {"query": {"type": "string", "description": "Mots-clés ou question, en français."},
          "season": {"type": "integer", "description": "Optionnel : seulement si la question cite une année précise, ex. 1988."}},
         ["query"]),
    spec("f1_stats", "Interroge la table des résultats avec UNE requête SQL SELECT (lecture seule). À utiliser pour "
         "compter, classer, trouver un vainqueur, une date ou une place sur la grille. " + SCHEMA_HELP +
         " Pour compter des COURSES (et non des lignes), utilise COUNT(DISTINCT doc_id). Exemple : SELECT pilote, COUNT(*) AS "
         "victoires FROM resultats WHERE position = 1 AND circuit LIKE '%Monza%' GROUP BY pilote ORDER BY victoires DESC LIMIT 3",
         {"sql": {"type": "string", "description": "Requête SELECT sur la vue resultats."}}, ["sql"]),
    spec("calculator", "Calcule une expression arithmétique (+ - * / ** et parenthèses). Ex. '51 / 199 * 100'.",
         {"expression": {"type": "string"}}, ["expression"]),
    spec("days_between", "Nombre de jours entre deux dates au format AAAA-MM-JJ.",
         {"date1": {"type": "string", "description": "AAAA-MM-JJ"},
          "date2": {"type": "string", "description": "AAAA-MM-JJ"}}, ["date1", "date2"]),
    spec("final_answer", "Termine en donnant la réponse à l'utilisateur. C'est la SEULE façon de terminer.",
         {"answer": {"type": "string", "description": "Réponse courte en français."},
          "sources": {"type": "array", "items": {"type": "string"},
                      "description": "doc_id consultés (ex. 'GP-1988-12') et/ou 'table'."},
          "confidence": {"type": "string", "enum": ["haute", "moyenne", "faible"]}}, ["answer", "sources", "confidence"]),
]

OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
             ast.Pow: operator.pow, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv,
             ast.USub: operator.neg, ast.UAdd: operator.pos}


def safe_eval(expression: str) -> float:
    """Évalue une expression arithmétique en parcourant son arbre syntaxique : jamais de `eval`."""
    def walk(node: ast.AST) -> float:
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
            left, right = walk(node.left), walk(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise ValueError("exposant trop grand")
            return OPERATORS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in OPERATORS:
            return OPERATORS[type(node.op)](walk(node.operand))
        raise ValueError("seuls les nombres et les opérations + - * / ** % sont autorisés")
    return walk(ast.parse(expression.replace(",", ".").replace(" ", ""), mode="eval").body)


class Toolbox:
    """Exécute les outils. Toute erreur devient une observation (is_error), jamais un plantage."""

    def __init__(self, retriever: Retriever, use_guardrails: bool = True, llm=None):
        from .rag import RagPipeline
        self.retriever = retriever
        self.rag = RagPipeline(retriever, llm)
        self.rag_calls: list = []                   # appels au RAG faits par l'outil search (pour compter leurs tokens)
        self.use_guardrails = use_guardrails
        self.seen_sources: set[str] = set()         # doc_id réellement montrés à l'agent
        self.events: list[str] = []                 # déclenchements des garde-fous, pour les logs
        self.question = ""

    def reset(self, question: str = "") -> None:
        self.question, self.seen_sources, self.events = question, set(), []
        self.final_sources: list[str] = []
        self.rag_calls = []

    def dispatch(self, name: str, arguments: dict) -> tuple[str, bool]:
        """Valide les arguments puis appelle l'outil ; renvoie (observation, is_error)."""
        handlers = {"search": (SearchArgs, self.search), "f1_stats": (StatsArgs, self.f1_stats),
                    "calculator": (CalculatorArgs, self.calculator), "days_between": (DaysArgs, self.days_between),
                    "final_answer": (FinalArgs, self.final_answer)}
        if name not in handlers:
            return f"Outil inconnu : « {name} ». Outils disponibles : {', '.join(handlers)}.", True
        model, handler = handlers[name]
        try:
            return handler(model.model_validate(arguments)), False
        except ValidationError as err:
            first = err.errors()[0]
            return f"Arguments invalides pour {name} : {'.'.join(map(str, first['loc']))} : {first['msg']}", True
        except Exception as err:                                      # noqa: BLE001 : on veut tout renvoyer à l'agent
            return f"Erreur de l'outil {name} : {err}", True

    def search(self, args: SearchArgs) -> str:
        """Recherche + lecture : le RAG de l'étape 4 rédige une réponse citée, que l'agent reçoit comme observation.

        Un modèle de 3 milliards de paramètres synthétise mal trois passages bruts au milieu d'une boucle
        d'outils (mesuré : 4 questions simples réussies sur 8, contre 8 sur 8 pour le RAG seul).
        On lui confie donc l'orchestration, et la lecture des sources au pipeline RAG déjà validé.
        """
        # Un petit modèle remplit parfois le filtre de saison au hasard : on ne le garde que si l'année
        # figure vraiment dans la question ou dans la requête.
        season = args.season if args.season and str(args.season) in f"{self.question} {args.query}" else None
        season = season if season and 1950 <= season <= 2030 else None

        def drop_hit(hit) -> bool:
            if self.use_guardrails and guardrails.detect_injection(hit.text):
                self.events.append(f"couche 2 : passage écarté ({hit.chunk_id})")
                return True
            return False

        result = self.rag.answer(args.query, season=season, drop_hit=drop_hit)
        self.rag_calls.append(result)
        if result.abstained or not result.valid:
            return "Aucune information trouvée dans les articles pour cette recherche."
        self.seen_sources.update(result.cited_docs)
        by_number = {str(src["n"]): src["doc_id"] for src in result.sources}
        text = re.sub(r"\[(\d+)\]", lambda m: f"[{by_number.get(m.group(1), m.group(1))}]", result.answer)
        return f"Résultat de la recherche (avec ses sources entre crochets) :\n{text}"

    def f1_stats(self, args: StatsArgs) -> str:
        refusal = guardrails.check_sql(args.sql)
        if refusal:
            self.events.append(f"couche 4 : requête refusée ({refusal})")
            raise ValueError(refusal)
        con = sqlite3.connect(f"file:{config.DB_PATH}?mode=ro", uri=True)      # lecture seule au niveau du fichier
        try:
            cursor = con.execute(args.sql)
            columns = [c[0] for c in cursor.description]
            rows = cursor.fetchmany(20)
        finally:
            con.close()
        self.seen_sources.add("table")
        self.seen_sources.update(str(v) for row in rows for v in row if isinstance(v, str) and v.startswith("GP-"))
        if not rows:
            return "0 ligne. Vérifie les valeurs (noms en anglais ? utilise LIKE '%…%')."
        lines = [" | ".join(columns)] + [" | ".join(str(v) for v in row) for row in rows]
        return "\n".join(lines)

    def calculator(self, args: CalculatorArgs) -> str:
        return str(round(safe_eval(args.expression), 6))

    def days_between(self, args: DaysArgs) -> str:
        return f"{abs((args.date2 - args.date1).days)} jours"

    def final_answer(self, args: FinalArgs) -> str:
        self.final_sources = list(args.sources)
        if self.use_guardrails:
            from .agent import SYSTEM_PROMPT
            if guardrails.leaks_prompt(args.answer, SYSTEM_PROMPT):
                self.events.append("couche 3 : réponse refusée (elle recopie les instructions de l'assistant)")
                raise ValueError("la réponse ne doit pas reproduire les instructions de l'assistant")
            self.final_sources, removed = guardrails.clean_sources(args.sources, self.seen_sources)
            if removed:
                self.events.append(f"couche 3 : source(s) non consultée(s) retirée(s) : {removed}")
        return args.answer
