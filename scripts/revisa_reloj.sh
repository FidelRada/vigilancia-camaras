#!/usr/bin/env bash
# Compara la hora de esta computadora con la cabecera Date de la oficina (HTTPS) y AVISA si la diferencia supera 2 s. Nunca bloquea (sale 0).
# El reloj importa por la clave de idempotencia (t_d) y por los plazos. Ambas computadoras deben tener NTP.
# Uso: revisa_reloj.sh [URL]   (por defecto $URL_OFICINA o la que calcula scripts/enlace.sh)
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
URL="${1:-${URL_OFICINA:-}}"
if [ -z "$URL" ]; then . "$RAIZ/scripts/enlace.sh" >/dev/null 2>&1 || true; URL="${URL_OFICINA:-}"; fi
[ -n "$URL" ] || { echo "reloj: sin URL de la oficina; no se compara" >&2; exit 0; }
# En modo simulado ofi.condo.local solo existe dentro de la red de enlace: se consulta desde el publicado en 127.0.0.1 si no resuelve.
CA="$RAIZ/cache/ca/oficina_root.crt"
if [ "${ENLACE:-simulado}" = simulado ]; then DESTINO="https://127.0.0.1:${PUERTO_OFICINA:-38443}"; else DESTINO="$URL"; fi
# Solo se lee la cabecera Date (dato publico): sin CA se acepta el certificado solo para esta lectura (curl -k), con CA se verifica.
if [ -s "$CA" ] && [ "${ENLACE:-simulado}" != simulado ]; then OPC=(--cacert "$CA"); else OPC=(-k); fi
CAB="$(curl -sI --max-time 5 "${OPC[@]}" "$DESTINO/web/health" 2>/dev/null | tr -d '\r' | grep -i '^date:' | head -1 | cut -d' ' -f2-)"
[ -n "$CAB" ] || { echo "reloj: la oficina no responde en $DESTINO; no se compara (la cola retendra los eventos)" >&2; exit 0; }
LOCAL=$(date -u +%s); REMOTO=$(date -u -d "$CAB" +%s 2>/dev/null) || { echo "reloj: Date ilegible ($CAB)" >&2; exit 0; }
DIF=$(( LOCAL - REMOTO )); ABS=${DIF#-}
if [ "$ABS" -gt 2 ]; then
  echo "AVISO RELOJ: esta computadora difiere ${DIF} s de la oficina (limite 2 s). Activa NTP en ambas (timedatectl set-ntp true): afecta la clave de idempotencia y los plazos." >&2
else
  echo "reloj: diferencia con la oficina ${DIF} s (<= 2 s)"
fi
exit 0
