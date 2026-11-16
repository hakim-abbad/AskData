"""Télécharge BIRD mini-dev dans data/raw/bird/minidev/ et ne garde que l'utile.

Ce que le projet garde de mini-dev : les 500 questions et leur SQL de référence dans les
3 dialectes (SQLite, MySQL, PostgreSQL) et les dumps MySQL / PostgreSQL des 11 bases.

Ménage automatique après extraction :
  - le dossier en double minidev/minidev/ est remis à plat ;
  - MINIDEV/dev_databases/ (11 bases SQLite) est supprimé SI chaque base est identique,
    octet par octet, à celle de BIRD dev (data/raw/bird/dev/dev_databases/) ;
  - minidev.zip (801 Mo) est supprimé une fois l'extraction réussie.

Usage :
    uv run python scripts/download_bird_minidev.py          # refuse si > 500 Mo
    uv run python scripts/download_bird_minidev.py --yes    # après accord
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
from pathlib import Path

from _common import RAW, check_size_or_exit, download, safe_extract

URL = "https://bird-bench.oss-cn-beijing.aliyuncs.com/minidev.zip"
BIRD_DIR = RAW / "bird"
MINIDEV = BIRD_DIR / "minidev"
BIRD_DEV_DBS = BIRD_DIR / "dev" / "dev_databases"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def flatten() -> None:
    """minidev/minidev/X -> minidev/X (l'archive contient un niveau de dossier en trop)."""
    inner = MINIDEV / "minidev"
    if inner.is_dir():
        # Windows ignore la casse : minidev/MINIDEV et minidev/minidev sont le MÊME chemin.
        # On renomme donc d'abord le dossier intermédiaire pour libérer le nom.
        tmp = MINIDEV / "_a_aplatir"
        inner.rename(tmp)
        for item in tmp.iterdir():
            shutil.move(str(item), str(MINIDEV / item.name))
        tmp.rmdir()
    for junk in ("__MACOSX",):
        shutil.rmtree(MINIDEV / junk, ignore_errors=True)
    for ds in MINIDEV.rglob(".DS_Store"):
        ds.unlink()


def drop_duplicate_sqlite() -> None:
    """Supprime MINIDEV/dev_databases si toutes ses bases sont identiques à celles de BIRD dev."""
    mini_dbs = MINIDEV / "MINIDEV" / "dev_databases"
    if not mini_dbs.is_dir():
        return
    if not BIRD_DEV_DBS.is_dir():
        print("[info] BIRD dev absent : les bases SQLite de mini-dev sont conservées.")
        return
    files = [p for p in mini_dbs.rglob("*") if p.is_file()]
    different = []
    for p in files:
        twin = BIRD_DEV_DBS / p.relative_to(mini_dbs)
        same = twin.is_file() and twin.stat().st_size == p.stat().st_size
        if same and p.suffix == ".sqlite":  # contenu comparé pour les bases elles-mêmes
            same = sha256(p) == sha256(twin)
        if not same:
            different.append(p.relative_to(mini_dbs))
    if different:
        print(f"[info] {len(different)} fichier(s) diffèrent de BIRD dev : bases conservées.")
        for d in different[:10]:
            print("    ", d)
        return
    size = sum(p.stat().st_size for p in files) / 1e6
    shutil.rmtree(mini_dbs)
    print(f"[ok] {len(files)} fichiers identiques à BIRD dev supprimés ({size:.0f} Mo libérés)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yes", action="store_true", help="confirme un téléchargement > 500 Mo")
    args = parser.parse_args()

    archive = BIRD_DIR / "minidev.zip"
    questions = MINIDEV / "MINIDEV" / "mini_dev_postgresql.json"

    if not questions.exists():
        if not archive.exists():
            check_size_or_exit(URL, args.yes)
            download(URL, archive)
        safe_extract(archive, MINIDEV)
    else:
        print(f"[ok] BIRD mini-dev déjà présent : {MINIDEV}")

    flatten()
    drop_duplicate_sqlite()
    if archive.exists() and questions.exists():
        archive.unlink()
        print("[ok] minidev.zip supprimé (extraction réussie)")

    files = sorted(p for p in MINIDEV.rglob("*") if p.is_file())
    size = sum(p.stat().st_size for p in files) / 1e6
    print(f"[ok] mini-dev conservé : {len(files)} fichiers, {size:.1f} Mo")
    for p in files[:20]:
        print("    ", p.relative_to(BIRD_DIR), f"({p.stat().st_size / 1e6:.1f} Mo)")


if __name__ == "__main__":
    main()
