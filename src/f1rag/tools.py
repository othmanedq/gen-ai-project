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


# v2 : outils de comptage dont la requête est écrite et testée par nous. En v1, 5 des 8 réponses fausses de l'agent
# venaient d'un SQL écrit par le modèle qui comptait des lignes ou des participations au lieu de victoires ou de courses.
class VictoiresArgs(BaseModel):
    par: Literal["pilote", "ecurie", "nationalite"] = "pilote"
    circuit: str | None = Field(default=None, max_length=80)
    grand_prix: str | None = Field(default=None, max_length=80)
    saison: int | None = Field(default=None, ge=1950, le=2030)
    saison_min: int | None = Field(default=None, ge=1950, le=2030)
    saison_max: int | None = Field(default=None, ge=1950, le=2030)
    nationalite: str | None = Field(default=None, max_length=40)
    ecurie: str | None = Field(default=None, max_length=80)
    pilote: str | None = Field(default=None, max_length=80)
    limite: int = Field(default=5, ge=1, le=20)


class GrandsPrixArgs(BaseModel):
    saison: int | None = Field(default=None, ge=1950, le=2030)
    saison_min: int | None = Field(default=None, ge=1950, le=2030)
    saison_max: int | None = Field(default=None, ge=1950, le=2030)
    ordre: Literal["plus", "moins"] = "plus"
    limite: int = Field(default=5, ge=1, le=20)


MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
        "décembre"]


def date_forms(day: dt.date) -> list[str]:
    """Écritures d'une date telles qu'elles apparaissent dans les observations (table ou articles en français)."""
    jour = "1er" if day.day == 1 else str(day.day)
    return [day.isoformat(), f"{jour} {MOIS[day.month - 1]} {day.year}", f"{day.day} {MOIS[day.month - 1]} {day.year}",
            day.strftime("%d/%m/%Y")]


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
    spec("classement_victoires", "Compte les VICTOIRES en Grand Prix (requête testée, à préférer au SQL) et renvoie le "
         "total, le nombre de vainqueurs différents et le classement. Tous les filtres sont optionnels et se combinent. "
         "Ex. : les pilotes qui ont le plus gagné à Monza → par='pilote', circuit='Monza' ; les écuries les plus "
         "victorieuses en 1988 → par='ecurie', saison=1988 ; les victoires des pilotes brésiliens entre 1970 et 1979 → "
         "par='pilote', nationalite='Brazilian', saison_min=1970, saison_max=1979.",
         {"par": {"type": "string", "enum": ["pilote", "ecurie", "nationalite"],
                  "description": "Regrouper le classement par pilote, par écurie ou par nationalité."},
          "circuit": {"type": "string", "description": "Optionnel : partie du nom du circuit, ex. 'Monza'."},
          "grand_prix": {"type": "string", "description": "Optionnel : partie du nom ANGLAIS du Grand Prix, ex. 'Italian'."},
          "saison": {"type": "integer", "description": "Optionnel : une seule saison."},
          "saison_min": {"type": "integer", "description": "Optionnel : première saison incluse."},
          "saison_max": {"type": "integer", "description": "Optionnel : dernière saison incluse."},
          "nationalite": {"type": "string", "description": "Optionnel : nationalité du pilote, en anglais, ex. 'Brazilian'."},
          "ecurie": {"type": "string", "description": "Optionnel : partie du nom de l'écurie, ex. 'Williams'."},
          "pilote": {"type": "string", "description": "Optionnel : partie du nom du pilote, ex. 'Jim Clark'."},
          "limite": {"type": "integer", "description": "Nombre de lignes du classement (5 par défaut)."}},
         []),
    spec("grands_prix_par_saison", "Compte les Grands Prix (courses) de chaque saison (requête testée, à préférer au SQL). "
         "Ex. : les saisons qui ont le plus de courses → ordre='plus' ; nombre de courses en 1988 → saison=1988.",
         {"saison": {"type": "integer", "description": "Optionnel : une seule saison."},
          "saison_min": {"type": "integer", "description": "Optionnel : première saison incluse."},
          "saison_max": {"type": "integer", "description": "Optionnel : dernière saison incluse."},
          "ordre": {"type": "string", "enum": ["plus", "moins"],
                    "description": "Saisons avec le plus ou le moins de courses d'abord."},
          "limite": {"type": "integer", "description": "Nombre de saisons affichées (5 par défaut)."}},
         []),
    spec("f1_stats", "Interroge la table des résultats avec UNE requête SQL SELECT (lecture seule). À utiliser pour ce que "
         "les deux outils de comptage ne savent pas faire : trouver un vainqueur, une date, une place sur la grille, "
         "une date de naissance. Pour COMPTER des victoires ou des courses, n'utilise pas f1_stats : utilise "
         "classement_victoires ou grands_prix_par_saison. " + SCHEMA_HELP +
         " Exemple : SELECT pilote, ecurie, grille FROM resultats WHERE saison = 1988 AND grand_prix LIKE '%Italian%' "
         "AND position = 1",
         {"sql": {"type": "string", "description": "Requête SELECT sur la vue resultats."}}, ["sql"]),
    spec("calculator", "Calcule une expression arithmétique (+ - * / ** et parenthèses). Ex. '51 / 199 * 100'.",
         {"expression": {"type": "string"}}, ["expression"]),
    spec("days_between", "Nombre de jours entre deux dates au format AAAA-MM-JJ. Les deux dates doivent venir d'une "
         "observation précédente (table ou article) : cherche-les d'abord.",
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
        self.observations: list[str] = []

    def reset(self, question: str = "") -> None:
        self.question, self.seen_sources, self.events = question, set(), []
        self.final_sources: list[str] = []
        self.rag_calls = []
        self.observations: list[str] = []           # v2 : ce que les outils ont renvoyé, pour vérifier les dates

    def dispatch(self, name: str, arguments: dict) -> tuple[str, bool]:
        """Valide les arguments puis appelle l'outil ; renvoie (observation, is_error)."""
        handlers = {"search": (SearchArgs, self.search), "f1_stats": (StatsArgs, self.f1_stats),
                    "classement_victoires": (VictoiresArgs, self.classement_victoires),
                    "grands_prix_par_saison": (GrandsPrixArgs, self.grands_prix_par_saison),
                    "calculator": (CalculatorArgs, self.calculator), "days_between": (DaysArgs, self.days_between),
                    "final_answer": (FinalArgs, self.final_answer)}
        if name not in handlers:
            return f"Outil inconnu : « {name} ». Outils disponibles : {', '.join(handlers)}.", True
        model, handler = handlers[name]
        try:
            observation = handler(model.model_validate(arguments))
            self.observations.append(observation)
            return observation, False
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
        # v2 : avertissements sur les deux erreurs de SQL les plus fréquentes en v1 (q07, q16, q18, q20).
        if len(rows) == 1 and all(v in (0, None) for v in rows[0]):
            lines.append("ATTENTION : le résultat vaut 0 ou est vide. Ce n'est probablement pas la réponse : vérifie "
                         "les filtres (noms en anglais, ex. 'Italian Grand Prix' ; utilise LIKE '%…%').")
        if (re.search(r"count\s*\(", args.sql, re.I) and not re.search(r"position\s*=\s*1\b", args.sql, re.I)
                and re.search(r"victoire|gagn|vainqueur", self.question, re.I)):
            lines.append("ATTENTION : sans « position = 1 », COUNT compte des participations, pas des victoires. "
                         "Pour compter des victoires, utilise classement_victoires.")
        return "\n".join(lines)

    @staticmethod
    def query_table(sql: str, params: list) -> list[tuple]:
        """Exécute une requête écrite par nous, avec des paramètres liés (jamais de texte du modèle dans le SQL)."""
        con = sqlite3.connect(f"file:{config.DB_PATH}?mode=ro", uri=True)
        try:
            return con.execute(sql, params).fetchall()
        finally:
            con.close()

    def classement_victoires(self, args: VictoiresArgs) -> str:
        """Total des victoires, nombre de vainqueurs différents et classement, avec des filtres optionnels."""
        clauses, params, filtres = ["position = 1"], [], []
        # Un lieu donné comme circuit ou comme Grand Prix est cherché dans les deux colonnes (au premier run v2,
        # l'agent passait « Monaco Grand Prix » dans circuit et obtenait 0 victoire).
        for value, label in [(args.circuit, "circuit"), (args.grand_prix, "Grand Prix")]:
            if value:
                clauses.append("(circuit LIKE ? OR grand_prix LIKE ?)")
                params += [f"%{value.strip()}%"] * 2
                filtres.append(f"{label} contient « {value.strip()} »")
        for column, value, label in [("nationalite", args.nationalite, "nationalité"), ("ecurie", args.ecurie, "écurie"),
                                     ("pilote", args.pilote, "pilote")]:
            if value:
                clauses.append(f"{column} LIKE ?")                       # nom de colonne fixé par nous, valeur liée
                params.append(f"%{value.strip()}%")
                filtres.append(f"{label} contient « {value.strip()} »")
        for column, op, value, label in [("saison", "=", args.saison, "saison"),
                                         ("saison", ">=", args.saison_min, "à partir de"),
                                         ("saison", "<=", args.saison_max, "jusqu'à")]:
            if value is not None:
                clauses.append(f"saison {op} ?")
                params.append(value)
                filtres.append(f"{label} {value}")
        where = " AND ".join(clauses)
        total, pilotes, ecuries = self.query_table(
            f"SELECT COUNT(*), COUNT(DISTINCT pilote), COUNT(DISTINCT ecurie) FROM resultats WHERE {where}", params)[0]
        self.seen_sources.add("table")
        contexte = ", ".join(filtres) if filtres else "toutes les courses depuis 1950"
        if not total:
            return (f"0 victoire trouvée ({contexte}). Vérifie les valeurs : noms des Grands Prix et nationalités en "
                    "anglais (ex. 'Italian', 'Brazilian'), ou un nom plus court.")
        group = {"pilote": "pilote", "ecurie": "ecurie", "nationalite": "nationalite"}[args.par]
        rows = self.query_table(f"SELECT {group}, COUNT(*) AS v FROM resultats WHERE {where} "
                                f"GROUP BY {group} ORDER BY v DESC, {group} LIMIT ?", params + [args.limite])
        lignes = [f"{rang}. {nom} : {n} victoire{'s' if n > 1 else ''}" for rang, (nom, n) in enumerate(rows, start=1)]
        return (f"Victoires ({contexte}) : {total} victoires au total, {pilotes} pilotes vainqueurs différents, "
                f"{ecuries} écuries victorieuses différentes.\nClassement par {args.par} :\n" + "\n".join(lignes))

    def grands_prix_par_saison(self, args: GrandsPrixArgs) -> str:
        """Nombre de Grands Prix (courses distinctes) par saison."""
        clauses, params = [], []
        for op, value in [("=", args.saison), (">=", args.saison_min), ("<=", args.saison_max)]:
            if value is not None:
                clauses.append(f"saison {op} ?")
                params.append(value)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sens = "DESC" if args.ordre == "plus" else "ASC"
        rows = self.query_table(f"SELECT saison, COUNT(DISTINCT doc_id) AS n, MIN(date), MAX(date) FROM resultats {where} "
                                f"GROUP BY saison ORDER BY n {sens}, saison DESC LIMIT ?", params + [args.limite])
        self.seen_sources.add("table")
        if not rows:
            return "Aucune saison trouvée avec ces filtres (la table couvre 1950 à 2026)."
        lignes = [f"{saison} : {n} Grands Prix (du {debut} au {fin})" for saison, n, debut, fin in rows]
        return "Nombre de Grands Prix par saison :\n" + "\n".join(lignes)

    def calculator(self, args: CalculatorArgs) -> str:
        return str(round(safe_eval(args.expression), 6))

    def days_between(self, args: DaysArgs) -> str:
        # v2 : en v1, l'agent a calculé un âge avec une date inventée (q23). Chaque date doit apparaître dans la
        # question ou dans une observation précédente, sous l'une de ses écritures habituelles.
        vu = " ".join([self.question, *self.observations]).lower()
        for day in (args.date1, args.date2):
            if not any(form.lower() in vu for form in date_forms(day)):
                raise ValueError(f"la date {day.isoformat()} n'apparaît dans aucune observation : cherche-la d'abord "
                                 "(f1_stats, colonnes date ou date_naissance, ou search)")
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
