"""Fonctions partagées par les scripts de données (bibliothèque standard uniquement)."""

from __future__ import annotations

import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
SIZE_LIMIT_MB = 500  # au-delà, le script exige --yes (règle du projet)
USER_AGENT = "askdata-setup/0.1"


def load_env(path: Path) -> dict[str, str]:
    """Lit un fichier .env simple (CLE=valeur) sans dépendance externe."""
    if not path.exists():
        sys.exit(f"{path} introuvable : copier .env.example en .env d'abord.")
    env: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip().strip('"').strip("'")
    return env


def remote_size_mb(url: str) -> float | None:
    """Taille annoncée par le serveur (requête HEAD), en Mo, ou None si inconnue."""
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            length = resp.headers.get("Content-Length")
            return int(length) / 1_000_000 if length else None
    except Exception:
        return None


def check_size_or_exit(url: str, assume_yes: bool) -> None:
    """Arrête le script si le fichier dépasse SIZE_LIMIT_MB sans --yes."""
    size = remote_size_mb(url)
    if size is None:
        print(f"[info] taille inconnue pour {url}")
        if not assume_yes:
            sys.exit("Taille inconnue : relancer avec --yes pour confirmer le téléchargement.")
        return
    print(f"[info] taille annoncée : {size:.1f} Mo")
    if size > SIZE_LIMIT_MB and not assume_yes:
        sys.exit(f"Fichier > {SIZE_LIMIT_MB} Mo : relancer avec --yes après accord.")


def download(url: str, dest: Path) -> Path:
    """Télécharge url vers dest (avec barre de progression simple). Ne retélécharge pas."""
    if dest.exists() and dest.stat().st_size > 0:
        print(f"[ok] déjà présent : {dest}")
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    # Reprise : si un .part existe (téléchargement interrompu), on demande la suite (Range)
    start = tmp.stat().st_size if tmp.exists() else 0
    headers = {"User-Agent": USER_AGENT}
    if start:
        headers["Range"] = f"bytes={start}-"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as resp:
        resumed = start > 0 and resp.status == 206  # 206 = le serveur envoie bien la suite
        if start and not resumed:
            print("[info] reprise refusée par le serveur : téléchargement depuis le début")
        done = start if resumed else 0
        total = int(resp.headers.get("Content-Length") or 0) + done
        if resumed:
            print(f"[info] reprise à {start / 1e6:.1f} Mo")
        with open(tmp, "ab" if resumed else "wb") as out:
            while chunk := resp.read(1 << 20):
                out.write(chunk)
                done += len(chunk)
                if total:
                    print(f"\r  {done / 1e6:7.1f} / {total / 1e6:.1f} Mo", end="", flush=True)
    print()
    if total and tmp.stat().st_size != total:
        raise RuntimeError(f"Téléchargement incomplet : {tmp.stat().st_size} / {total} octets "
                           "(relancer le script pour reprendre)")
    tmp.replace(dest)
    print(f"[ok] téléchargé : {dest}")
    return dest


def safe_extract(archive: Path, target: Path) -> None:
    """Décompresse un zip en refusant les chemins qui sortiraient de target (zip-slip)."""
    target = target.resolve()
    with zipfile.ZipFile(archive) as zf:
        for member in zf.infolist():
            out = (target / member.filename).resolve()
            if not out.is_relative_to(target):
                raise RuntimeError(f"Chemin suspect dans l'archive : {member.filename}")
        zf.extractall(target)
    print(f"[ok] décompressé dans : {target}")
