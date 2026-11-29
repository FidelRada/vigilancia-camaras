#!/usr/bin/env bash
# Crea secrets/mosquitto_passwd (hash PBKDF2 de Mosquitto) con las claves de gen_secrets.sh. Usuarios: conector (solo lee frigate/#) y
# frigate (Frigate real; ACL solo escritura en frigate/#). Sin red. No imprime claves.
set -eu
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"; cd "$RAIZ"
IMG=eclipse-mosquitto:2.0.22
rm -f secrets/mosquitto_passwd
docker run --rm --network none --user "$(id -u):$(id -g)" -v "$RAIZ/secrets:/s" "$IMG" sh -c \
  'mosquitto_passwd -b -c /s/mosquitto_passwd conector "$(cat /s/mqtt_conector_password)" && mosquitto_passwd -b /s/mosquitto_passwd frigate "$(cat /s/mqtt_frigate_password)"'
chmod 644 secrets/mosquitto_passwd
printf 'creado=%s\ncaduca=%s\n' "$(date +%F)" "$(date -d "+365 days" +%F)" > secrets/mosquitto_passwd.meta
echo "secrets/mosquitto_passwd creado (usuarios: $(cut -d: -f1 secrets/mosquitto_passwd | tr '\n' ' '))"
