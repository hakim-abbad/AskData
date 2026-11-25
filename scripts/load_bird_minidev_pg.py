"""Charge le dump PostgreSQL de BIRD mini-dev dans une base séparée « bird_minidev ».

Le dump officiel (MINIDEV_postgresql/BIRD_dev.sql, ~1 Go) met les 75 tables des 11 bases
BIRD dans le seul schéma « public ». Ce script :
  1. crée la base bird_minidev (propriétaire askdata_admin) si elle n'existe pas ;
  2. envoie le dump à psql (en tant qu'askdata_admin), en retirant à la volée les lignes
     « ALTER ... OWNER TO xiaolongli » (rôle de l'auteur du dump, inexistant ici) ;
  3. déplace chaque table dans un schéma portant le nom de sa base BIRD (financial,
     formula_1, ...), d'après MINIDEV/dev_tables.json : une question ne voit ainsi que
     les tables de sa base (search_path = db_id) ;
  4. donne à askdata_reader CONNECT + USAGE + SELECT, et rien d'autre ;
  5. lance ANALYZE et affiche le nombre de tables / lignes par schéma.

Prérequis : `docker compose up -d` (conteneur askdata-postgres en bonne santé).
Usage : uv run python scripts/load_bird_minidev_pg.py [--force]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time

from _common import RAW, ROOT, load_env

CONTAINER = "askdata-postgres"
DB = "bird_minidev"
MINIDEV = RAW / "bird" / "minidev"
DUMP = MINIDEV / "MINIDEV_postgresql" / "BIRD_dev.sql"
TABLES_JSON = MINIDEV / "MINIDEV" / "dev_tables.json"
OWNER_LINE = re.compile(rb"^ALTER (TABLE|SEQUENCE) .* OWNER TO xiaolongli;\s*$")


def psql_cmd(env: dict, db: str, user_key: str = "ASKDATA_ADMIN", extra: list[str] = ()) -> list:
    """Commande psql dans le conteneur, en TCP avec mot de passe (jamais affiché)."""
    return ["docker", "exec", "-i", "-e", f"PGPASSWORD={env[f'{user_key}_PASSWORD']}",
            CONTAINER, "psql", "-h", "127.0.0.1", "-U", env[f"{user_key}_USER"], "-d", db,
            "-v", "ON_ERROR_STOP=1", *extra]


def psql(env: dict, db: str, sql: str, user_key: str = "ASKDATA_ADMIN") -> str:
    res = subprocess.run(psql_cmd(env, db, user_key, ["-tA"]), input=sql, text=True,
                         capture_output=True)
    if res.returncode != 0:
        sys.exit(f"[erreur psql] {res.stderr.strip()}")
    return res.stdout.strip()


def table_owners() -> dict[str, str]:
    """{nom de table en minuscules: db_id} d'après dev_tables.json (aucune collision)."""
    owners: dict[str, str] = {}
    for db in json.loads(TABLES_JSON.read_text(encoding="utf-8")):
        for t in db["table_names_original"]:
            if t.lower() in owners:
                sys.exit(f"Collision de nom de table : {t}")
            owners[t.lower()] = db["db_id"]
    return owners


def load_dump(env: dict) -> None:
    size = DUMP.stat().st_size
    print(f"[..] Chargement de {DUMP.name} ({size / 1e6:.0f} Mo) dans {DB}")
    t0 = time.time()
    proc = subprocess.Popen(psql_cmd(env, DB, extra=["-q", "--single-transaction",
                                                     "-o", "/dev/null"]),
                            stdin=subprocess.PIPE)
    sent = skipped = 0
    next_report = 0
    with open(DUMP, "rb") as f:
        for line in f:
            sent += len(line)
            if OWNER_LINE.match(line):
                skipped += 1
                continue
            proc.stdin.write(line)
            if sent >= next_report:
                print(f"\r  {sent / 1e6:7.0f} / {size / 1e6:.0f} Mo", end="", flush=True)
                next_report += 50_000_000
    proc.stdin.close()
    if proc.wait() != 0:
        sys.exit("\n[erreur] psql a échoué : la transaction est annulée, base laissée vide.")
    print(f"\n[ok] dump chargé en {time.time() - t0:.0f} s ({skipped} lignes OWNER ignorées)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--force", action="store_true",
                        help="supprime puis recrée bird_minidev si elle existe déjà")
    args = parser.parse_args()
    env = load_env(ROOT / ".env")
    if not DUMP.exists():
        sys.exit(f"{DUMP} introuvable (voir scripts/download_bird_minidev.py).")
    owners = table_owners()
    admin, reader = env["ASKDATA_ADMIN_USER"], env["ASKDATA_READER_USER"]
    app_db = env["ASKDATA_DB"]  # base existante, sert de point d'entrée pour CREATE DATABASE

    exists = psql(env, app_db, f"SELECT 1 FROM pg_database WHERE datname = '{DB}';") == "1"
    if exists and args.force:
        print(f"[..] --force : suppression de {DB}")
        psql(env, app_db, f'DROP DATABASE "{DB}";')
        exists = False
    if exists:
        n = psql(env, DB, "SELECT count(*) FROM information_schema.tables "
                          "WHERE table_schema NOT IN ('pg_catalog','information_schema');")
        print(f"[ok] {DB} existe déjà ({n} tables) : chargement ignoré (--force pour recharger).")
    else:
        psql(env, app_db, f'CREATE DATABASE "{DB}" OWNER "{admin}";')
        print(f"[ok] base {DB} créée")
        load_dump(env)

        print("[..] Rangement des tables : un schéma par base BIRD")
        stmts = [f'CREATE SCHEMA IF NOT EXISTS "{s}" AUTHORIZATION "{admin}";'
                 for s in sorted(set(owners.values()))]
        stmts += [f'ALTER TABLE public."{t}" SET SCHEMA "{s}";' for t, s in owners.items()]
        psql(env, DB, "BEGIN;\n" + "\n".join(stmts) + "\nCOMMIT;")
        left = psql(env, DB, "SELECT count(*) FROM pg_tables WHERE schemaname = 'public';")
        print(f"[ok] {len(owners)} tables déplacées, {left} restante(s) dans public")

    print("[..] Droits : askdata_reader en SELECT uniquement")
    schemas = sorted(set(owners.values()))
    grants = [f'REVOKE ALL ON DATABASE "{DB}" FROM PUBLIC;',
              'REVOKE CREATE ON SCHEMA public FROM PUBLIC;',
              f'GRANT CONNECT ON DATABASE "{DB}" TO "{reader}";']
    for s in schemas:
        grants += [f'GRANT USAGE ON SCHEMA "{s}" TO "{reader}";',
                   f'GRANT SELECT ON ALL TABLES IN SCHEMA "{s}" TO "{reader}";']
    psql(env, DB, "\n".join(grants))

    print("[..] ANALYZE (statistiques pour le planificateur)")
    psql(env, DB, "ANALYZE;")

    print("\nRésumé (lu avec askdata_reader ; lignes estimées par ANALYZE) :")
    rows = psql(env, DB, "SELECT schemaname, count(*), sum(n_live_tup)::bigint "
                         "FROM pg_stat_user_tables GROUP BY 1 ORDER BY 1;", "ASKDATA_READER")
    total_t = total_r = 0
    for line in rows.splitlines():
        s, nt, nr = line.split("|")
        total_t, total_r = total_t + int(nt), total_r + int(nr)
        print(f"  {s:<26} {nt:>3} tables  {int(nr):>12,} lignes")
    print(f"  {'TOTAL':<26} {total_t:>3} tables  {total_r:>12,} lignes")

    # Double barrière : le lecteur ne peut pas écrire
    res = subprocess.run(psql_cmd(env, DB, "ASKDATA_READER", ["-tA"]),
                         input="DELETE FROM financial.account;", text=True, capture_output=True)
    ok = res.returncode != 0
    print(f"\n[{'ok' if ok else 'ÉCHEC'}] DELETE refusé pour {reader} : "
          f"{res.stderr.strip().splitlines()[0] if ok else 'NON !'}")


if __name__ == "__main__":
    main()
