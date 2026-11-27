"""Construit le corpus brut du projet F1 : résultats (Jolpica) + articles Wikipédia en français.

Usage :
    python scripts/build_corpus.py                 # tout, de 1950 à l'année en cours
    python scripts/build_corpus.py --from 1996 --to 1996   # une seule saison (test)

Le script n'utilise que la bibliothèque standard de Python. Il est poli (pause entre
les requêtes) et reprenable : chaque réponse est mise en cache sur le disque, donc le
relancer ne retélécharge que ce qui manque.

Sorties :
    data/raw/jolpica/<saison>/                réponses brutes de l'API de résultats
    data/raw/wikipedia_fr/saisons/<saison>/   l'article de la saison et un article par Grand Prix
    data/raw/wikipedia_fr/pilotes/            un article par pilote vainqueur
    data/raw/wikipedia_fr/circuits/           un article par circuit
    data/f1.sqlite                            tables races, results, drivers, constructors
    data/raw/corpus_report.json               chiffres de contrôle
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import sqlite3
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
JOLPICA_DIR = RAW / "jolpica"
WIKI_DIR = RAW / "wikipedia_fr"
DB_PATH = ROOT / "data" / "f1.sqlite"

JOLPICA = "https://api.jolpi.ca/ergast/f1"
WIKI_EN = "https://en.wikipedia.org/w/api.php"
WIKI_FR = "https://fr.wikipedia.org/w/api.php"
USER_AGENT = "f1-rag-student-project/0.1 (projet scolaire, RAG local, usage non commercial)"


def wiki_contact() -> str:
    """Lit le contact à indiquer à Wikipédia (variable WIKI_CONTACT ou fichier .env, jamais dans git).

    Wikipédia limite les clients anonymes à 10 requêtes par minute et autorise 200 requêtes par
    minute aux clients qui donnent un moyen de contact dans leur User-Agent.
    """
    if os.environ.get("WIKI_CONTACT"):
        return os.environ["WIKI_CONTACT"].strip()
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("WIKI_CONTACT="):
                return line.split("=", 1)[1].strip()
    return ""


WIKI_CONTACT = wiki_contact()
WIKI_USER_AGENT = f"f1-rag-student-project/0.1 ({WIKI_CONTACT}) python-urllib" if WIKI_CONTACT else USER_AGENT

JOLPICA_PAUSE_S = 0.8      # limite publique : 4 requêtes/s et 500 requêtes/heure
WIKI_PAUSE_S = 0.5 if WIKI_CONTACT else 6.5   # identifié : 200 requêtes/min ; anonyme : 10 requêtes/min
MIN_FREE_DISK_GB = 5.0     # garde-fou : on s'arrête si le disque est presque plein


def article_path(did: str) -> Path:
    """Chemin rangé d'un article : par saison pour les courses, par type pour le reste."""
    kind, _, rest = did.partition("-")
    if kind in ("GP", "SAISON"):
        return WIKI_DIR / "saisons" / rest[:4] / f"{did}.json"
    return WIKI_DIR / {"PILOTE": "pilotes", "CIRCUIT": "circuits"}[kind] / f"{did}.json"


def jolpica_path(season: int, offset: int) -> Path:
    """Chemin du cache d'une page de résultats : un dossier par saison."""
    return JOLPICA_DIR / str(season) / f"{season}_{offset}.json"


def tidy_layout() -> None:
    """Range dans les sous-dossiers les fichiers d'une ancienne exécution restés à plat."""
    for old in list(WIKI_DIR.glob("*.json")):
        new = article_path(old.stem)
        new.parent.mkdir(parents=True, exist_ok=True)
        old.replace(new)
    for old in list(JOLPICA_DIR.glob("*.json")):
        season, offset = old.stem.split("_")
        new = jolpica_path(int(season), int(offset))
        new.parent.mkdir(parents=True, exist_ok=True)
        old.replace(new)


# Corrections manuelles : cas où le lien entre l'article anglais et l'article français est
# absent ou pointe vers une page d'homonymie. Vérifiées à la main le 18 novembre 2026.
FR_TITLE_OVERRIDES = {
    "PILOTE-brooks": "Tony Brooks",                                    # le lien menait à « Tony Brooks (homonymie) »
    "CIRCUIT-zeltweg": "Circuit de Zeltweg",                           # pas de lien interlangue
    "GP-2026-07": "Grand Prix automobile de Barcelone-Catalogne 2026",  # adresse anglaise erronée dans Jolpica
}


def check_disk() -> None:
    """Arrête le script s'il reste moins de MIN_FREE_DISK_GB sur le disque."""
    free_gb = shutil.disk_usage(ROOT).free / 1e9
    if free_gb < MIN_FREE_DISK_GB:
        raise SystemExit(f"Arrêt : seulement {free_gb:.1f} Go libres sur le disque.")


def get_json(url: str, params: dict | None = None, pause: float = 0.3, retries: int = 5) -> dict:
    """Télécharge une URL JSON, avec pause et nouveaux essais en cas d'erreur réseau ou de 429."""
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    agent = WIKI_USER_AGENT if "wikipedia.org" in url else USER_AGENT   # le contact ne part que vers Wikipédia
    request = urllib.request.Request(url, headers={"User-Agent": agent})
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                data = json.loads(response.read().decode("utf-8"))
            time.sleep(pause)
            return data
        except urllib.error.HTTPError as err:
            wait = 60 if err.code == 429 else 5 * (attempt + 1)
            print(f"  HTTP {err.code} sur {url[:80]}… nouvelle tentative dans {wait}s")
            time.sleep(wait)
        except (urllib.error.URLError, TimeoutError) as err:
            print(f"  Erreur réseau ({err}) ; nouvelle tentative dans {5 * (attempt + 1)}s")
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"Échec après {retries} essais : {url}")


# --------------------------------------------------------------------------- Jolpica
def fetch_season(season: int, current_year: int) -> list[dict]:
    """Récupère toutes les courses d'une saison avec leurs résultats (pagination par 100)."""
    races: dict[int, dict] = {}
    offset, total = 0, None
    while total is None or offset < total:
        cache = jolpica_path(season, offset)
        if cache.exists():
            data = json.loads(cache.read_text(encoding="utf-8"))
        else:
            data = get_json(f"{JOLPICA}/{season}/results.json", {"limit": 100, "offset": offset},
                            pause=JOLPICA_PAUSE_S)
            if season < current_year:          # la saison en cours peut encore changer
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(json.dumps(data), encoding="utf-8")
        total = int(data["MRData"]["total"])
        for race in data["MRData"]["RaceTable"]["Races"]:
            known = races.setdefault(int(race["round"]), {**race, "Results": []})
            known["Results"].extend(race["Results"])
        offset += 100
    return [races[r] for r in sorted(races)]


def doc_id(season: int | str, rnd: int | str) -> str:
    """Identifiant stable d'un Grand Prix, utilisé partout (corpus, table, golden set)."""
    return f"GP-{int(season)}-{int(rnd):02d}"


def build_database(all_races: list[dict]) -> None:
    """Écrit les tables SQLite races, results, drivers, constructors (lecture seule ensuite)."""
    DB_PATH.unlink(missing_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.executescript("""
        CREATE TABLE races (doc_id TEXT PRIMARY KEY, season INT, round INT, race_name TEXT, date TEXT,
            circuit_id TEXT, circuit_name TEXT, locality TEXT, country TEXT, wiki_en_url TEXT,
            wiki_fr_title TEXT, wiki_fr_url TEXT);
        CREATE TABLE drivers (driver_id TEXT PRIMARY KEY, given_name TEXT, family_name TEXT,
            date_of_birth TEXT, nationality TEXT);
        CREATE TABLE constructors (constructor_id TEXT PRIMARY KEY, name TEXT, nationality TEXT);
        CREATE TABLE results (doc_id TEXT, season INT, round INT, driver_id TEXT, constructor_id TEXT,
            car_number TEXT, grid INT, position INT, position_text TEXT, points REAL, laps INT,
            status TEXT, race_time TEXT, fastest_lap_rank INT);
        CREATE INDEX idx_results_doc ON results(doc_id);
        CREATE INDEX idx_results_driver ON results(driver_id);
    """)
    for race in all_races:
        did = doc_id(race["season"], race["round"])
        circuit, loc = race["Circuit"], race["Circuit"]["Location"]
        con.execute("INSERT INTO races VALUES (?,?,?,?,?,?,?,?,?,?,NULL,NULL)",
                    (did, int(race["season"]), int(race["round"]), race["raceName"], race["date"],
                     circuit["circuitId"], circuit["circuitName"], loc["locality"], loc["country"], race["url"]))
        for res in race["Results"]:
            drv, con_ = res["Driver"], res["Constructor"]
            con.execute("INSERT OR IGNORE INTO drivers VALUES (?,?,?,?,?)",
                        (drv["driverId"], drv["givenName"], drv["familyName"],
                         drv.get("dateOfBirth"), drv.get("nationality")))
            con.execute("INSERT OR IGNORE INTO constructors VALUES (?,?,?)",
                        (con_["constructorId"], con_["name"], con_.get("nationality")))
            position = int(res["position"]) if res["positionText"].isdigit() else None
            con.execute("INSERT INTO results VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (did, int(race["season"]), int(race["round"]), drv["driverId"], con_["constructorId"],
                         res.get("number"), int(res.get("grid") or 0), position, res["positionText"],
                         float(res["points"]), int(res.get("laps") or 0), res.get("status"),
                         (res.get("Time") or {}).get("time"),
                         int((res.get("FastestLap") or {}).get("rank") or 0) or None))
    con.commit()
    con.close()


# --------------------------------------------------------------------------- Wikipédia
def english_title(url: str) -> str:
    """Extrait le titre d'article depuis une URL Wikipédia anglaise."""
    return urllib.parse.unquote(url.rsplit("/wiki/", 1)[-1]).replace("_", " ")


def french_titles(en_titles: list[str]) -> dict[str, str]:
    """Associe chaque titre anglais à son titre français via les liens interlangues (lots de 50)."""
    mapping: dict[str, str] = {}
    for start in range(0, len(en_titles), 50):
        batch = en_titles[start:start + 50]
        data = get_json(WIKI_EN, {"action": "query", "format": "json", "prop": "langlinks", "lllang": "fr",
                                  "lllimit": "max", "redirects": 1, "titles": "|".join(batch)}, pause=WIKI_PAUSE_S)
        query = data.get("query", {})
        alias = {b: b for b in batch}                      # titre demandé -> titre final après redirections
        for step in query.get("normalized", []) + query.get("redirects", []):
            for asked, final in alias.items():
                if final == step["from"]:
                    alias[asked] = step["to"]
        by_final = {p["title"]: p["langlinks"][0]["*"] for p in query.get("pages", {}).values() if p.get("langlinks")}
        mapping.update({asked: by_final[final] for asked, final in alias.items() if final in by_final})
    return mapping


def fetch_article(fr_title: str) -> dict | None:
    """Télécharge le texte brut d'un article français, avec l'identifiant de révision (pour citer)."""
    data = get_json(WIKI_FR, {"action": "query", "format": "json", "prop": "extracts|revisions",
                              "rvprop": "ids|timestamp", "explaintext": 1, "exsectionformat": "wiki",
                              "redirects": 1, "titles": fr_title}, pause=WIKI_PAUSE_S)
    page = next(iter(data["query"]["pages"].values()))
    if "missing" in page or not page.get("extract"):
        return None
    rev = page["revisions"][0]
    return {"title": page["title"], "pageid": page["pageid"], "revid": rev["revid"],
            "rev_timestamp": rev["timestamp"], "text": page["extract"]}


def build_targets(all_races: list[dict]) -> dict[str, dict]:
    """Liste les articles à récupérer : Grands Prix, saisons, pilotes vainqueurs et circuits.

    Renvoie {doc_id: {"en_title": ..., "doc_type": ..., métadonnées}}.
    """
    targets: dict[str, dict] = {}
    for race in all_races:
        season, circuit = int(race["season"]), race["Circuit"]
        targets[doc_id(season, race["round"])] = {
            "en_title": english_title(race["url"]), "doc_type": "grand_prix", "season": season,
            "round": int(race["round"]), "race_name": race["raceName"], "date": race["date"],
            "circuit": circuit["circuitName"], "country": circuit["Location"]["country"]}
        targets[f"CIRCUIT-{circuit['circuitId']}"] = {
            "en_title": english_title(circuit["url"]), "doc_type": "circuit",
            "circuit": circuit["circuitName"], "country": circuit["Location"]["country"]}
        for res in race["Results"]:
            if res["positionText"] == "1":
                drv = res["Driver"]
                targets[f"PILOTE-{drv['driverId']}"] = {
                    "en_title": english_title(drv["url"]), "doc_type": "pilote",
                    "driver": f"{drv['givenName']} {drv['familyName']}", "nationality": drv.get("nationality")}
    seasons = get_json(f"{JOLPICA}/seasons.json", {"limit": 100}, pause=JOLPICA_PAUSE_S)
    wanted = {int(r["season"]) for r in all_races}
    for item in seasons["MRData"]["SeasonTable"]["Seasons"]:
        if int(item["season"]) in wanted:
            targets[f"SAISON-{item['season']}"] = {
                "en_title": english_title(item["url"]), "doc_type": "saison", "season": int(item["season"])}
    return targets


def fetch_wikipedia(targets: dict[str, dict]) -> None:
    """Télécharge l'article français de chaque cible qui n'est pas déjà sur le disque."""
    todo = {d: t for d, t in targets.items() if not article_path(d).exists()}
    fr = french_titles(sorted({t["en_title"] for t in todo.values()})) if todo else {}
    for i, (did, target) in enumerate(sorted(todo.items()), 1):
        check_disk()
        fr_title = FR_TITLE_OVERRIDES.get(did) or fr.get(target["en_title"])
        article = fetch_article(fr_title) if fr_title else None
        if i % 100 == 0:
            print(f"  articles : {i}/{len(todo)}", flush=True)
        if article is None:
            continue
        article.update({k: v for k, v in target.items() if k != "en_title"})
        article.update({
            "doc_id": did, "lang": "fr",
            "url": "https://fr.wikipedia.org/wiki/" + urllib.parse.quote(article["title"].replace(" ", "_")),
            "permalink": f"https://fr.wikipedia.org/w/index.php?oldid={article['revid']}",
            "license": "CC BY-SA 4.0", "source": "Wikipédia en français",
            "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        })
        article_path(did).parent.mkdir(parents=True, exist_ok=True)
        article_path(did).write_text(json.dumps(article, ensure_ascii=False, indent=1), encoding="utf-8")


def link_articles_in_db() -> None:
    """Reporte le titre et l'URL de l'article français dans la table races."""
    con = sqlite3.connect(DB_PATH)
    for path in WIKI_DIR.rglob("GP-*.json"):
        art = json.loads(path.read_text(encoding="utf-8"))
        con.execute("UPDATE races SET wiki_fr_title=?, wiki_fr_url=? WHERE doc_id=?",
                    (art["title"], art["url"], art["doc_id"]))
    con.commit()
    con.close()


def report(targets: dict[str, dict]) -> dict:
    """Calcule les chiffres de contrôle du corpus (rien n'est inventé : tout vient des fichiers)."""
    words: dict[str, dict[str, int]] = {}
    for did, target in targets.items():
        path = article_path(did)
        if path.exists():
            text = json.loads(path.read_text(encoding="utf-8"))["text"]
            words.setdefault(target["doc_type"], {})[did] = len(text.split())
    con = sqlite3.connect(DB_PATH)
    out: dict = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                 for t in ("races", "results", "drivers", "constructors")}
    con.close()
    out["documents_total"] = sum(len(w) for w in words.values())
    out["mots_total"] = sum(sum(w.values()) for w in words.values())
    out["articles_manquants"] = sorted(set(targets) - {d for w in words.values() for d in w})
    for doc_type, w in sorted(words.items()):
        counts = sorted(w.values())
        out[doc_type] = {
            "documents": len(counts), "mots_total": sum(counts), "mots_mediane": int(statistics.median(counts)),
            "mots_min": counts[0], "mots_max": counts[-1],
            "moins_de_150_mots": sum(c < 150 for c in counts), "plus_de_1000_mots": sum(c > 1000 for c in counts)}
    out["taille_texte_Mo"] = round(sum(p.stat().st_size for p in WIKI_DIR.rglob("*.json")) / 1e6, 1)
    (RAW / "corpus_report.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def main() -> None:
    year = dt.date.today().year
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--from", dest="first", type=int, default=1950)
    parser.add_argument("--to", dest="last", type=int, default=year)
    args = parser.parse_args()
    for folder in (JOLPICA_DIR, WIKI_DIR):
        folder.mkdir(parents=True, exist_ok=True)
    check_disk()
    tidy_layout()

    all_races: list[dict] = []
    for season in range(args.first, args.last + 1):
        races = fetch_season(season, year)
        all_races.extend(races)
        print(f"saison {season} : {len(races)} courses, {sum(len(r['Results']) for r in races)} résultats", flush=True)
    build_database(all_races)
    print("Table SQLite écrite. Téléchargement des articles Wikipédia…", flush=True)
    targets = build_targets(all_races)
    fetch_wikipedia(targets)
    link_articles_in_db()
    print(json.dumps(report(targets), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
