#!/usr/bin/env bash
# Instala la CA PUBLICA de la oficina (exportada con oficina/scripts/exporta_ca.sh) en cache/ca/oficina_root.crt, de donde el conector la
# monta de solo lectura como ODOO_CA. Valida que sea un certificado X.509 de CA y no contenga clave privada.
# Uso: importa_ca.sh ARCHIVO.crt
set -eu
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
SRC="${1:?uso: importa_ca.sh ARCHIVO.crt}"
[ -s "$SRC" ] || { echo "ERROR: no existe o esta vacio: $SRC" >&2; exit 2; }
grep -q "PRIVATE KEY" "$SRC" && { echo "ERROR: el archivo contiene una clave privada; solo se importa el certificado publico" >&2; exit 2; }
openssl x509 -in "$SRC" -noout >/dev/null 2>&1 || { echo "ERROR: no es un certificado X.509 valido" >&2; exit 2; }
openssl x509 -in "$SRC" -noout -text | grep -q "CA:TRUE" || { echo "ERROR: el certificado no es de una CA" >&2; exit 2; }
mkdir -p "$RAIZ/cache/ca"; chmod 755 "$RAIZ/cache/ca"
install -m 644 "$SRC" "$RAIZ/cache/ca/oficina_root.crt"
openssl x509 -in "$RAIZ/cache/ca/oficina_root.crt" -noout -subject -enddate
echo "CA de la oficina instalada en cache/ca/oficina_root.crt (el conector la lee al abrir cada conexion; no hace falta reiniciar)"
