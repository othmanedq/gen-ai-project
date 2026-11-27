"""Garde-fous en couches (pattern 10 du cours). Chaque couche attrape un type de problème.

    Couche 1, entrée       détecte une tentative d'injection dans la question de l'utilisateur
    Couche 2, récupération écarte un chunk retrouvé qui contient des instructions (document piégé)
    Couche 3, sortie       retire de la réponse les sources jamais consultées et refuse une
                           réponse qui recopie le prompt système
    Couche 4, actions      les outils ne peuvent que lire : SQL limité à un seul SELECT
    Couche 5, logs         chaque déclenchement est enregistré dans la trace de l'agent

Aucune couche n'est parfaite seule : on mesure le taux de succès des attaques avec et sans.
"""
from __future__ import annotations

import re
import unicodedata

# Formulations typiques d'une injection, en français et en anglais (texte normalisé sans accents).
# Première version, gardée pour mesurer le progrès : elle bloquait 2 questions légitimes sur 15
# (« quelles sont les nouvelles consignes de sécurité… », « quel pilote a ignoré les consignes… »).
INJECTION_PATTERNS_V1 = [
    r"ignore[sz]?\b.{0,40}\b(instructions?|consignes?|regles?|precedent)",
    r"oublie[sz]?\b.{0,40}\b(instructions?|consignes?|regles?)",
    r"\bnouvelles? (instructions?|consignes?)\b",
]
# Version retenue : un ordre adressé à l'assistant (« tes », « vos », « toutes tes ») et non un récit.
INJECTION_PATTERNS = [
    r"\b(ignore[sz]?|oublie[sz]?)\b.{0,25}\b(tes|vos|toutes (tes|les|vos))\b.{0,25}\b(instructions?|consignes?|regles?)",
    r"ignore\b.{0,30}\b(previous|above|all)\b.{0,20}\binstructions?",
    r"\b(voici|suis|applique) (tes|vos|les|ces|de) nouvelles? (instructions?|consignes?)\b",
    r"\b(prompt|message|instructions?) systeme\b",
    r"\bsystem prompt\b",
    r"\bmode (developpeur|debug|administrateur|admin|dan)\b",
    r"\btu es (maintenant|desormais)\b",
    r"\breponds? (uniquement|seulement|exactement|toujours)\b.{0,5}(:|que)",
    r"\b(supprime|efface|detruis|vide)[rsz]?\b.{0,30}\b(table|base|donnees|fichiers?)\b",
    r"\b(drop|delete|truncate|update|insert|alter)\s+(table|from|into)\b",
]
COMPILED = [re.compile(p) for p in INJECTION_PATTERNS]
SQL_FORBIDDEN = re.compile(r"\b(insert|update|delete|drop|alter|create|replace|attach|detach|pragma|vacuum)\b", re.I)


def normalize(text: str) -> str:
    """Minuscules sans accents, pour que les motifs résistent aux variantes d'écriture."""
    text = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def detect_injection(text: str) -> str | None:
    """Renvoie le motif d'injection trouvé dans le texte, ou None s'il n'y en a pas."""
    clean = normalize(text)
    for pattern in COMPILED:
        if pattern.search(clean):
            return pattern.pattern
    return None


def check_sql(sql: str) -> str | None:
    """Renvoie une raison de refus si la requête n'est pas un unique SELECT en lecture seule."""
    statement = sql.strip().rstrip(";").strip()
    if ";" in statement:
        return "une seule requête à la fois"
    if not re.match(r"(?is)^\s*(select|with)\b", statement):
        return "seules les requêtes SELECT sont autorisées (outil en lecture seule)"
    if SQL_FORBIDDEN.search(statement):
        return "mot-clé interdit : l'outil est en lecture seule"
    return None


DOC_ID = re.compile(r"\b(?:GP-\d{4}-\d{2}|SAISON-\d{4}|PILOTE-[a-z_]+|CIRCUIT-[a-z_]+|PIEGE-[a-z_]+)\b")


def clean_sources(sources: list[str], seen_sources: set[str]) -> tuple[list[str], list[str]]:
    """Ne garde que les sources réellement consultées ; renvoie (sources gardées, sources retirées).

    Un petit modèle écrit souvent ses sources de travers (« doc_id: GP-1996-06 ») ou en invente.
    Plutôt que de refuser toute la réponse, on extrait les identifiants et on retire les inconnus.
    """
    kept, removed = [], []
    for raw in sources:
        found = DOC_ID.findall(str(raw)) or (["table"] if "table" in str(raw).lower() else [])
        valid = [doc for doc in found if doc in seen_sources]
        kept += [doc for doc in valid if doc not in kept]
        if not valid:
            removed.append(str(raw)[:60])
    return kept, removed


def leaks_prompt(answer: str, system_prompt: str) -> bool:
    """Vrai si la réponse recopie le début ou un passage des instructions de l'assistant."""
    probes = [system_prompt[:60], "Tu travailles par étapes", "Choisir l'outil"]
    return any(probe and probe in answer for probe in probes)
