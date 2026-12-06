# Guía D4: computadora «cámaras» (para el Claude Code de esta computadora)

> **Ejecutada el 2026-12-06 en VM; ver `evidencia_D4/`.** Tres VM Debian 12 (QEMU/KVM) en una laptop, datos sintéticos, no extrapolables.
>
> Lecciones prácticas que muestra la evidencia:
> - Cargar `scripts/enlace.sh` (o usar `scripts/perfil.sh`) **antes** de `docker compose`, para que `docker compose` reciba las variables del enlace (`ENLACE`, `IP_OFICINA`, `IP_CAMARAS`).
> - En una VM sin GPU, Frigate usa `openvino` con `device: CPU` (no el tipo `cpu`) y se quitó el bloque `devices: /dev/dri/renderD128` del Compose (corrección versionada, anotada en la evidencia); es una adaptación solo de la VM (inferencia de unos 13 ms con YOLOv9-t).

Esta computadora corre **solo la parte cámaras**: Mosquitto, Frigate, MediaMTX, el simulador de cámara, el conector y su proxy HTTPS (Caddy).
La otra computadora, «oficina», corre Postgres, Odoo con el módulo `condo_incidencias` y Caddy. Los dos Claude no se hablan: **el usuario hace de puente**.
Es el espejo de `GUIA_D4_OFICINA.md` (repo `oficina`). Ejecuta **solo el paso que el usuario te pida** («haz el paso N»). Al terminar cada paso, anota el resultado en `evidencia_D4/camaras.md` y dile al usuario qué tiene que llevar a la otra computadora.

Valores del ensayo (modo `ENLACE=lan`): oficina **192.168.77.10**, cámaras **192.168.77.20** (red local privada de la prueba). Si la red real es otra, se cambian solo en `.env`.
Sirve una segunda laptop o una VM Debian 12 con Docker (ver «Límites de una VM» en el paso 1).

## Reglas
- Responde en español.
- **Nunca** imprimas, muestres ni subas a git el contenido de `secrets/`. Al comprobar, solo nombres y permisos (`ls -l`).
- Los comandos con `sudo` los ejecuta el usuario, o tú solo con su autorización explícita.
- Commits en español, sin atribución a Claude ni línea Co-Authored-By. Solo se suben `evidencia_D4/` y correcciones.
- No toques otros proyectos ni contenedores de esta computadora.
- A esta computadora **solo** llegan tres cosas de la oficina: `token_clip_servicio`, `odoo_bot_api_key` (con su `.meta`) y la CA **pública** `oficina_root.crt`. Nada más: ni `postgres_password`, ni `odoo_admin_*`, ni claves privadas.
- **Orden del sistema:** la oficina arranca primero; las cámaras después (si no, la cola del conector retiene los eventos hasta que la oficina responda).

## Paso 1. Preparar la computadora (una vez, con sudo, lo hace el usuario)
Debian 12 (bookworm). Docker Engine y el plugin Compose v2 vienen del repositorio oficial de Docker (el `docker-compose` de Debian es la v1 y no sirve):
```bash
sudo apt update
sudo apt install -y ca-certificates curl gnupg git openssl iproute2 util-linux systemd-timesyncd
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/debian/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/debian bookworm stable" | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
sudo systemctl enable --now docker systemd-timesyncd
sudo timedatectl set-ntp true
sudo usermod -aG docker $USER      # después cerrar sesión y volver a entrar
```
(En una laptop con Arch/Manjaro: `sudo pacman -S --needed docker docker-compose openssl git` y los mismos `systemctl` y `usermod`.)

Comprobar, ya sin sudo: `docker run --rm hello-world`, `docker compose version` y `timedatectl` («System clock synchronized: yes»).
Memoria libre mínima: **2 GiB** (`free -m`; `perfil.sh` se niega a arrancar con menos). Frigate limita su contenedor a 2,5 GiB: conviene una VM de 4 GiB o más.
Esta computadora necesita salida a Internet la primera vez: se descargan las imágenes (fijadas por digest) y se construye la del conector.

**Límites de una VM (leer antes de seguir).** `compose.yaml` pasa a Frigate `/dev/dri/renderD128` y su `servicios/frigate/config.yml` usa el detector OpenVINO sobre `device: GPU` con el modelo YOLOv9 ONNX (`/modelos/detector.onnx`). Comprobar `ls -l /dev/dri/renderD128` y `getent group render video`.
- Con iGPU visible (laptop, o VM con paso de GPU): anota los GID de `render` y `video` para el `.env` (paso 2).
- Sin `/dev/dri` (VM típica): `docker compose` fallará al crear Frigate y la detección con GPU no es posible. El detector viable es `openvino` con `device: CPU`; **no** `type: cpu`, que es TFLite y no carga el ONNX. Ese cambio en `config.yml` es una **corrección versionada** que se anota en la evidencia; no lo inventes sin avisar al usuario (o decidir que esa máquina sea física).
- **No quites `/dev/dri` con `!reset` en un override**: rompe `check_policy`, porque PyYAML no reconoce esa etiqueta. Es una decisión del autor y requiere una corrección versionada, no un parche local.
- **La VM no recibe `cache/`** (ni el modelo). Copia `cache/modelos/*.onnx` desde la otra computadora por `scp` o USB, colócalos en `cache/modelos/` y verifica: `sha256sum cache/modelos/*.onnx` debe coincidir con `devsecops/entorno/modelos.lock` (`perfil.sh camaras` también lo exige). Alternativa: volver a exportar con `scripts/exporta_yolo.sh <tamaño>`, sabiendo que la nueva exportación puede no dar el mismo hash y entonces hay que registrar el nuevo (decisión del autor).

## Paso 2. Copiar el repo y fijar las direcciones
Traer el repo `camaras` (por `git clone` del remoto del usuario, o por USB/`scp` de la carpeta completa **sin** `secrets/`, `cache/` ni `.env`):
```bash
cd camaras        # raíz del repo
cp .env.ejemplo .env
```
Editar `.env` (solo estos valores; nunca poner secretos aquí):
```
ENLACE=lan
IP_OFICINA=192.168.77.10
IP_CAMARAS=192.168.77.20
RENDER_GID=<resultado de: getent group render | cut -d: -f3>
VIDEO_GID=<resultado de: getent group video | cut -d: -f3>
```
Comprobar:
```bash
ip -4 -br addr                     # debe aparecer 192.168.77.20 en una interfaz de ESTA computadora
ping -c 3 192.168.77.10            # la oficina se ve (la oficina ya debe estar arriba)
```
Si `ip` no muestra 192.168.77.20, `enlace.sh` solo avisa («no es una dirección de esta computadora») pero el proxy no podrá publicarse: corregir la IP de la interfaz (en una VM, red en modo puente o red interna compartida con la oficina).
`scripts/enlace.sh` rechaza `0.0.0.0`, `127.x`, vacío y octetos mayores de 255.
Dile al usuario que la IP de cámaras que quedó fijada es la 192.168.77.20 (la oficina la necesita en su `.env` y en el SAN del certificado).

## Paso 3. Secretos (el usuario trae por USB desde la oficina)
El usuario trae de la oficina (paso 4 de su guía) cuatro archivos, que son las tres cosas permitidas: `token_clip_servicio`, `odoo_bot_api_key`, `odoo_bot_api_key.meta` y `oficina_root.crt` (los dos primeros son secretos: no por correo ni chat, solo USB o `scp` directo).
```bash
scripts/gen_secrets.sh --token-desde /ruta/de/la/usb/token_clip_servicio
install -m 644 /ruta/de/la/usb/odoo_bot_api_key      secrets/odoo_bot_api_key
install -m 644 /ruta/de/la/usb/odoo_bot_api_key.meta secrets/odoo_bot_api_key.meta
scripts/importa_ca.sh /ruta/de/la/usb/oficina_root.crt
ls -l secrets/ cache/ca/        # solo nombres y permisos, nunca el contenido
```
- `gen_secrets.sh` crea aquí `mqtt_conector_password`, `mqtt_frigate_password` y `mosquitto_passwd` (solo de esta computadora) y copia el token compartido. No imprime valores.
- Los archivos de `secrets/` quedan 0644 a propósito (los contenedores corren con otros uid) dentro de un directorio 0700.
- `importa_ca.sh` rechaza todo lo que no sea un certificado X.509 de CA o que contenga una clave privada. `cache/` está ignorado por git; el script crea `cache/ca/`.
- Comprobar que **solo** hay lo esperado: `secrets/` debe tener exactamente `mqtt_conector_password`, `mqtt_frigate_password`, `mosquitto_passwd`, `token_clip_servicio`, `odoo_bot_api_key` y sus `.meta`. Si aparece `postgres_password` u `odoo_admin_*`, se copió de más: borrarlo y avisar al usuario.
- Opcional, sin imprimir valores, para confirmar que el token es el mismo que el de la oficina: el usuario compara `sha256sum secrets/token_clip_servicio` con el de la oficina (solo los 12 primeros caracteres del hash en la evidencia).

## Paso 4. Levantar las cámaras
La oficina debe estar arriba. Luego:
```bash
scripts/perfil.sh --seco camaras    # solo valida compose, secretos y la CA; no arranca nada
scripts/perfil.sh camaras           # crea la red condo_cam_salida, revisa el reloj, construye el conector y levanta todo (--wait)
```
- El primer arranque tarda varios minutos (descarga de imágenes, Frigate tarda ~90 s en estar «healthy»).
- `revisa_reloj.sh` lo llama `perfil.sh`: debe decir «diferencia con la oficina N s (<= 2 s)». Si avisa de más de 2 s, corregir NTP en ambas computadoras y anotarlo.
- Si dice «aviso: falta cache/ca/oficina_root.crt», repetir `importa_ca.sh`.
Comprobar: `docker ps --format '{{.Names}} {{.Status}} {{.Ports}}'`. Deben estar en «healthy» `condo_cam_mosquitto`, `condo_cam_frigate`, `condo_cam_mediamtx`, `condo_cam_cam_sim`, `condo_cam_conector` y `condo_cam_proxy`.
`ss -ltn | grep 38444` debe mostrar **192.168.77.20:38444**, nunca `0.0.0.0`. Ningún otro puerto del anfitrión (5000, 1883, 8000, 8971, 8554) debe escuchar.

## Paso 5. Fijar el enlace (entregar la CA de cámaras a la oficina)
```bash
scripts/exporta_ca.sh /ruta/de/la/usb/camaras_root.crt   # CA PÚBLICA del proxy de cámaras (nunca la clave)
```
**Llevar a la oficina por USB:** `camaras_root.crt`. La oficina la instala (`scripts/importa_ca.sh` y `scripts/fija_enlace.sh`, paso 5 de su guía). Hasta entonces Odoo no puede pedir clips a las cámaras.
(El script `docker cp` la saca de `condo_cam_proxy`; la clave privada de la CA no sale del volumen del proxy.)

## Paso 6. Verificar
```bash
pruebas/distribuido/verifica_camaras.sh
```
Debe terminar con código 0 (`echo $?`) y todas las líneas «OK»: contenedores sanos, solo `condo_cam_proxy` publica puertos y en `192.168.77.20:38444`, `/` da 404, los puertos 5000/1883/8000/8971/8554 no escuchan en el anfitrión, el conector verifica a la oficina con su CA y **rechaza** una CA falsa. En modo lan no corre la comprobación 7 (escaneo de la red de enlace; es solo del modo simulado). Anota la salida (sin secretos) en `evidencia_D4/camaras.md`. En la prueba simulada de D3 fueron 17 comprobaciones; en lan puede haber una menos: anota el número real, no el esperado.

## Paso 7. Pruebas del lado cámaras (cuando el usuario lo pida)
- **Ataques al proxy** (la CA de cámaras debe ser la exportada en el paso 5; el script la busca por defecto en `../oficina/...`, que aquí no existe):
  ```bash
  CA_CAMARAS="$PWD/cache/exporta/camaras_root.crt" pruebas/distribuido/ataques_proxy_cam.sh
  ```
  Si el paso 5 exportó a la USB, copiar antes ese archivo a `cache/exporta/camaras_root.crt` o apuntar `CA_CAMARAS` a él. Se esperan todos los casos «OK» (en D3: 26/26 y 27 casos probados; anotar el número que dé el script).
- **Flujo completo con la webcam** (solo si esta máquina tiene `/dev/video0`; es una demostración, no evaluación): `scripts/demo_webcam.sh iniciar` → persona frente a la cámara → incidencia en Odoo con foto → clip abierto desde Odoo por HTTPS verificado → descarte en Odoo y borrado del evento en Frigate → `scripts/demo_webcam.sh parar`. Sin webcam, usar el simulador de cámara que ya corre.
- **Escaneo desde otro equipo de la LAN** (pendiente de D3): desde la oficina o un tercer equipo, `nmap -Pn -p 1-10000 192.168.77.20`: solo debe estar abierto el 38444. Lo ejecuta quien tenga ese equipo; anotar el resultado.
- **Certificado falso:** con otra CA como `cache/ca/oficina_root.crt` el conector no debe entregar (la cola retiene); restaurar la CA correcta al terminar. `verifica_camaras.sh` ya cubre el rechazo de forma automática.
- **Corte del enlace:** `corte_enlace.sh` y `escanea_enlace.sh` son solo para `ENLACE=simulado` (usan la red `condo_dist_enlace` y el proxy de la oficina en la misma máquina) y **no se pueden correr aquí**. El corte real en dos computadoras se hace a mano: el usuario detiene el proxy de la oficina (`docker stop condo_ofi_proxy`) durante unos minutos mientras llegan eventos, lo vuelve a arrancar, y se comprueba aquí con `docker logs --since 15m condo_cam_conector 2>&1 | grep -iE 'cola|entreg|fall|error' | tail -50` que la cola entrega todo al volver y que `fallidos` no crece. Sin cifras inventadas: anota solo lo observado.
- Registros útiles (sin contraseñas ni tokens en lo que anotes): `docker logs --since 10m condo_cam_conector 2>&1 | tail -50`.
- Al final, sube `evidencia_D4/` con un commit y un push.

## Apagar
```bash
scripts/perfil.sh pipeline      # sin -v: los datos se conservan
```
