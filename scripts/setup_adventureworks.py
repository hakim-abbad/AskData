"""Télécharge AdventureWorks (CSV Microsoft + scripts lorint) et le charge dans PostgreSQL.

Étapes :
  1. Télécharge le zip OLTP Microsoft (~17 Mo) et le dépôt lorint/AdventureWorks-for-Postgres.
  2. Rassemble CSV + install.sql + update_csvs.rb dans data/raw/adventureworks/build/.
  3. Exécute update_csvs.rb dans un conteneur Ruby éphémère (Ruby non installé sur la machine).
  4. Copie le dossier dans le conteneur PostgreSQL et exécute install.sql en tant qu'askdata_admin.
  5. Donne à askdata_reader le droit SELECT (et rien d'autre) sur tous les schémas métier.

Prérequis : `docker compose up -d` et conteneur « askdata-postgres » en bonne santé.
Usage : uv run python scripts/setup_adventureworks.py
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import zipfile
from pathlib import Path

from _common import RAW, ROOT, download, load_env, safe_extract

MS_URL = (
    "https://github.com/Microsoft/sql-server-samples/releases/download/"
    "adventureworks/AdventureWorks-oltp-install-script.zip"
)
LORINT_URL = "https://github.com/lorint/AdventureWorks-for-Postgres/archive/refs/heads/master.zip"
CONTAINER = "askdata-postgres"
RUBY_IMAGE = "ruby:3.3-slim"

# Schémas créés par install.sql : 5 schémas de tables + 5 schémas de vues raccourcies
SCHEMAS = ["humanresources", "person", "production", "purchasing", "sales",
           "hr", "pe", "pr", "pu", "sa", "public"]


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    # On n'affiche jamais un mot de passe dans la console
    shown = ["PGPASSWORD=***" if c.startswith("PGPASSWORD=") else c for c in cmd]
    print("  $", " ".join(shown))
    return subprocess.run(cmd, check=True, text=True, **kw)


def psql(env: dict, sql: str, user_key: str = "ASKDATA_ADMIN") -> str:
    """Exécute du SQL dans le conteneur, en TCP avec mot de passe (pas de passe-droit socket)."""
    user = env[f"{user_key}_USER"]
    cmd = ["docker", "exec", "-i", "-e", f"PGPASSWORD={env[f'{user_key}_PASSWORD']}", CONTAINER,
           "psql", "-h", "127.0.0.1", "-U", user, "-d", env["ASKDATA_DB"],
           "-v", "ON_ERROR_STOP=1", "-tA"]
    res = subprocess.run(cmd, input=sql, check=True, text=True, capture_output=True)
    return res.stdout.strip()


def prepare_build_dir() -> Path:
    aw = RAW / "adventureworks"
    build = aw / "build"
    ms_zip = download(MS_URL, aw / "AdventureWorks-oltp-install-script.zip")
    lorint_zip = download(LORINT_URL, aw / "AdventureWorks-for-Postgres-master.zip")

    if build.exists():
        shutil.rmtree(build)  # dossier généré par ce script uniquement
    build.mkdir(parents=True)

    # Scripts lorint (install.sql, update_csvs.rb) à plat dans build/
    tmp = aw / "_lorint"
    if tmp.exists():
        shutil.rmtree(tmp)
    safe_extract(lorint_zip, tmp)
    src = next(tmp.iterdir())
    for name in ("install.sql", "update_csvs.rb", "LICENSE"):
        shutil.copy2(src / name, build / name)
    shutil.rmtree(tmp)

    # CSV Microsoft à plat dans build/
    with zipfile.ZipFile(ms_zip) as zf:
        csvs = [m for m in zf.infolist() if m.filename.lower().endswith(".csv")]
        for m in csvs:
            name = m.filename.rsplit("/", 1)[-1]
            with zf.open(m) as fin, open(build / name, "wb") as fout:
                shutil.copyfileobj(fin, fout)
    print(f"[ok] {len(csvs)} fichiers CSV extraits dans {build}")
    return build


def main() -> None:
    argparse.ArgumentParser(description=__doc__).parse_args()  # fournit --help
    env = load_env(ROOT / ".env")

    # Idempotent : pour recharger, repartir d'un volume vide (docker compose down -v)
    already = psql(env, "SELECT count(*) FROM information_schema.schemata "
                        "WHERE schema_name = 'sales';")
    if already == "1":
        print("[ok] AdventureWorks déjà chargé (schéma sales présent) : chargement ignoré.")
    else:
        build = prepare_build_dir()

        print("[..] Conversion des CSV pour PostgreSQL (conteneur Ruby éphémère)")
        run(["docker", "run", "--rm", "-v", f"{build.resolve()}:/data", "-w", "/data",
             RUBY_IMAGE, "ruby", "update_csvs.rb"])

        print("[..] Copie dans le conteneur et exécution de install.sql")
        run(["docker", "exec", CONTAINER, "rm", "-rf", "/tmp/aw"])
        run(["docker", "cp", str(build.resolve()), f"{CONTAINER}:/tmp/aw"])
        run(["docker", "exec", "-w", "/tmp/aw",
             "-e", f"PGPASSWORD={env['ASKDATA_ADMIN_PASSWORD']}", CONTAINER,
             "psql", "-h", "127.0.0.1", "-U", env["ASKDATA_ADMIN_USER"], "-d", env["ASKDATA_DB"],
             "-v", "ON_ERROR_STOP=1", "-q", "-o", "/dev/null", "-f", "install.sql"])
        run(["docker", "exec", CONTAINER, "rm", "-rf", "/tmp/aw"])

    print("[..] Droits SELECT pour le rôle lecteur")
    reader, admin = env["ASKDATA_READER_USER"], env["ASKDATA_ADMIN_USER"]
    grants = []
    for s in SCHEMAS:
        grants += [
            f'GRANT USAGE ON SCHEMA {s} TO "{reader}";',
            f'GRANT SELECT ON ALL TABLES IN SCHEMA {s} TO "{reader}";',
            f'ALTER DEFAULT PRIVILEGES FOR ROLE "{admin}" IN SCHEMA {s} '
            f'GRANT SELECT ON TABLES TO "{reader}";',
        ]
    psql(env, "\n".join(grants))

    counts = psql(env, """
        SELECT count(*) FILTER (WHERE table_type = 'BASE TABLE'),
               count(*) FILTER (WHERE table_type = 'VIEW')
        FROM information_schema.tables
        WHERE table_schema IN ('humanresources','person','production','purchasing','sales');
    """)
    tables, views = counts.split("|")
    orders = psql(env, "SELECT count(*) FROM sales.salesorderheader;", "ASKDATA_READER")
    print(f"[ok] AdventureWorks chargé : {tables} tables, {views} vues (schémas métier).")
    print(f"[ok] Test en askdata_reader : sales.salesorderheader = {orders} lignes")


if __name__ == "__main__":
    main()
