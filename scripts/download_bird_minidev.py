"""Télécharge et décompresse BIRD mini-dev dans data/raw/bird/.

Usage :
    uv run python scripts/download_bird_minidev.py          # refuse si > 500 Mo
    uv run python scripts/download_bird_minidev.py --yes    # après accord
"""

from __future__ import annotations

import argparse

from _common import RAW, check_size_or_exit, download, safe_extract

URL = "https://bird-bench.oss-cn-beijing.aliyuncs.com/minidev.zip"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yes", action="store_true", help="confirme un téléchargement > 500 Mo")
    args = parser.parse_args()

    bird_dir = RAW / "bird"
    archive = bird_dir / "minidev.zip"
    extract_dir = bird_dir / "minidev"

    if extract_dir.exists() and any(extract_dir.iterdir()):
        print(f"[ok] BIRD mini-dev déjà décompressé : {extract_dir}")
        return

    if not archive.exists():
        check_size_or_exit(URL, args.yes)
        download(URL, archive)
    safe_extract(archive, extract_dir)

    # Petit résumé de ce qui a été extrait
    files = [p for p in extract_dir.rglob("*") if p.is_file()]
    size = sum(p.stat().st_size for p in files) / 1e6
    print(f"[ok] {len(files)} fichiers, {size:.1f} Mo au total")
    for p in sorted(files)[:15]:
        print("   ", p.relative_to(bird_dir))


if __name__ == "__main__":
    main()
