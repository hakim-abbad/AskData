"""Connexion PostgreSQL de l'agent : TOUJOURS avec askdata_reader, TOUJOURS en lecture seule."""

from __future__ import annotations

import psycopg

from askdata.config import Settings, get_settings


def connect(
    dbname: str | None = None,
    search_path: str | None = None,
    settings: Settings | None = None,
) -> psycopg.Connection:
    """Ouvre une connexion lecture seule avec le rôle lecteur.

    Trois protections se cumulent :
      - le rôle askdata_reader n'a que le droit SELECT (côté serveur) ;
      - la session est en `default_transaction_read_only = on` (refuse toute écriture) ;
      - `statement_timeout` coupe toute requête qui dépasse la limite (30 s par défaut).

    Args:
        dbname: base à interroger (défaut : ASKDATA_DB, soit adventureworks).
        search_path: schéma(s) où chercher les tables non qualifiées (ex. "financial").
    """
    s = settings or get_settings()
    options = (f"-c statement_timeout={s.statement_timeout_s * 1000} "
               "-c default_transaction_read_only=on")
    if search_path:
        options += f" -c search_path={search_path}"
    # Le port Docker n'est publié qu'en IPv4 (127.0.0.1) : « localhost » serait d'abord
    # tenté en IPv6 (::1) et coûterait tout le connect_timeout (10 s) à chaque connexion.
    host = "127.0.0.1" if s.pg_host == "localhost" else s.pg_host
    conn = psycopg.connect(
        host=host,
        port=s.pg_port,
        user=s.pg_reader_user,
        password=s.pg_reader_password,
        dbname=dbname or s.pg_db,
        options=options,
        connect_timeout=10,
        autocommit=True,  # chaque requête est sa propre transaction (lecture seule)
    )
    return conn
