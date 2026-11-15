#!/bin/bash
# Exécuté UNE seule fois par l'image postgres, au premier démarrage (volume vide).
# Crée les deux rôles du projet et la base « adventureworks » vide.
# Les mots de passe viennent des variables d'environnement (fichier .env), jamais du code.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v admin_user="$ASKDATA_ADMIN_USER" -v admin_pwd="$ASKDATA_ADMIN_PASSWORD" \
  -v reader_user="$ASKDATA_READER_USER" -v reader_pwd="$ASKDATA_READER_PASSWORD" \
  -v app_db="$ASKDATA_DB" <<'EOSQL'
-- Rôle administrateur : possède les bases, charge les données
CREATE ROLE :"admin_user" LOGIN PASSWORD :'admin_pwd' CREATEDB;

-- Rôle lecteur : utilisé par l'agent, SELECT uniquement
CREATE ROLE :"reader_user" LOGIN PASSWORD :'reader_pwd'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;

-- Base métier, propriété de l'admin
CREATE DATABASE :"app_db" OWNER :"admin_user";
EOSQL

# Droits à l'intérieur de la base métier
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$ASKDATA_DB" \
  -v admin_user="$ASKDATA_ADMIN_USER" -v reader_user="$ASKDATA_READER_USER" \
  -v app_db="$ASKDATA_DB" <<'EOSQL'
-- Extension pgvector (embeddings du schéma pour le RAG)
CREATE EXTENSION IF NOT EXISTS vector;

-- Personne d'autre que l'admin ne peut créer d'objets dans public
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON DATABASE :"app_db" FROM PUBLIC;
GRANT CONNECT, TEMPORARY ON DATABASE :"app_db" TO :"admin_user";
GRANT CONNECT ON DATABASE :"app_db" TO :"reader_user";

-- Le lecteur ne peut jamais écrire, même par défaut
ALTER ROLE :"reader_user" SET default_transaction_read_only = on;
ALTER ROLE :"reader_user" SET statement_timeout = '30s';
EOSQL

echo "AskData : rôles $ASKDATA_ADMIN_USER / $ASKDATA_READER_USER et base $ASKDATA_DB créés."
