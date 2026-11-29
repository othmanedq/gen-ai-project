"""Chemins, noms de modèles et paramètres. Tout ce qui varie entre deux expériences est ici."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# --- Données ---------------------------------------------------------------
DOCS_PATH = ROOT / "data" / "parquet" / "documents.parquet"
DB_PATH = ROOT / "data" / "f1.sqlite"
PROCESSED_DIR = ROOT / "data" / "processed"       # chunks_<variante>.parquet
INDEX_DIR = ROOT / "data" / "index"               # base vectorielle Qdrant (mode local)

# --- Découpage (session 5 du cours : 300-800 tokens, 10-20 % de chevauchement) ---
# Le modèle d'embedding lit au maximum 512 tokens : on vise 320 tokens de texte pour garder
# de la place à la ligne de contexte et au préfixe « passage: ».
CHUNK_TOKENS = 320
CHUNK_OVERLAP_TOKENS = 48                         # 15 % de chevauchement
MIN_CHUNK_TOKENS = 20                             # en dessous, le morceau est trop pauvre pour être indexé
VARIANTS = ("simple", "contexte")                 # « contexte » = une ligne de contexte avant le texte

# --- Modèles (versions exactes reportées dans le README) ----------------------
EMBED_MODEL = "intfloat/multilingual-e5-small"                    # 384 dimensions, multilingue
RERANK_MODEL = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"       # cross-encoder multilingue
SEED = 0

# --- Recherche ---------------------------------------------------------------
BM25_TOP = 50
DENSE_TOP = 50
RRF_K = 60                                        # constante de la Reciprocal Rank Fusion
RERANK_CANDIDATES = 50                            # on rerank les 50 meilleurs…
FINAL_TOP_K = 5                                   # …et on garde les 5 meilleurs

# --- Modèle de langage (local, gratuit) -----------------------------------------
OLLAMA_HOST = "http://localhost:11434"
GENERATOR_MODEL = "qwen2.5:3b"                    # générateur et agent
SMALL_MODEL = "qwen2.5:1.5b"                      # comparaison « petit modèle »
JUDGE_MODEL = "llama3.2:3b"                       # juge, d'une autre famille que le générateur
# v2 : une seule taille de fenêtre pour tous les appels. Ollama recharge le modèle à chaque changement
# de taille ; en v1, l'alternance 4 096 (RAG, aiguilleur) / 8 192 (agent) le rechargeait sans cesse.
NUM_CTX = 8192                                    # fenêtre de contexte demandée à Ollama
MAX_OUTPUT_TOKENS = 500
ABSTENTION = "Non trouvé dans les archives F1."

# Coût : le coût réel est de 0 € (tout tourne en local). Pour respecter la doctrine du cours
# (« les tokens sont la monnaie »), on calcule aussi un coût THÉORIQUE avec un tarif de référence.
# ATTENTION : valeurs d'exemple en dollars par million de tokens, à remplacer par un tarif public
# vérifié et daté avant le rapport. Aucune API payante n'est jamais appelée.
REFERENCE_PRICE_PER_MTOK = {"input": 1.00, "output": 5.00}

# --- Agent (session 6 du cours) -----------------------------------------------------
AGENT_MAX_ITERATIONS = 8                          # arrêt : trop d'étapes
AGENT_TOKEN_BUDGET = 30_000                       # arrêt : budget de tokens dépassé (entrée + sortie cumulées)
AGENT_MAX_ERRORS_IN_A_ROW = 3                     # arrêt : escalade humaine après 3 erreurs d'outil de suite
AGENT_NUM_CTX = NUM_CTX                           # l'agent accumule les observations : même fenêtre que le reste (v2)
LOG_DIR = ROOT / "eval" / "logs"
