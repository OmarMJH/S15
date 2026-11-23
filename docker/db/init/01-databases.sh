#!/bin/sh
# Crea las bases de desarrollo y pruebas junto a la de uso diario (PLAN.md 6.1).
# Solo corre la primera vez, cuando el volumen de datos está vacío.
set -eu
for db in "${POSTGRES_DB}_dev" "${POSTGRES_DB}_test"; do
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    -c "CREATE DATABASE \"$db\" OWNER \"$POSTGRES_USER\""
done
