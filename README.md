# camaras (MVP distribuido: computadora de las cámaras)

Proyecto Compose `condo_cam`. Contenedores: `condo_cam_mediamtx`, `condo_cam_cam_sim` (cámara simulada con un clip), `condo_cam_frigate`, `condo_cam_mosquitto`,
`condo_cam_conector` y `condo_cam_proxy` (Caddy con TLS interno delante del conector). Con `scripts/demo_webcam.sh` se agrega `condo_cam_cam_web` (la webcam).
Origen: copia sin historial de `Final/mvp2` (commit `c0b117f`). La otra mitad del sistema es el repo hermano `oficina`; el mapa y el orden de arranque están en `../README.md`.
Cualquier cifra es «de una laptop; no extrapolable al servidor del condominio».


## Estado (2026-12-06)
Fases D0 a D5 hechas: separación, enlace HTTPS, pruebas D2 y D3 en una laptop, prueba D4 en tres VM (sin equipos físicos, sin GPU, sin cámara real; datos sintéticos, no extrapolables), pipeline DevSecOps y CI en GitHub Actions. Producción es `main`: exige PR y la aprobación humana en el entorno «produccion» (usada por primera vez en el PR n.º 2). El CD es manual con `devsecops/despliega.sh` y `rollback.sh`. Ver `LIMITES.md`, `RAMAS.md` y `evidencia_D4/`.

```
Webcam/clip -> Frigate -> MQTT -> Conector (cola) ==(1) HTTPS + clave API del bot==> proxy de la oficina -> Odoo
Odoo (pide el video) ==(2) HTTPS + token del clip==> condo_cam_proxy (solo GET /clip/<id>) -> conector:8000
```

## Qué se publica
**Un solo puerto:** `condo_cam_proxy` (8443 interno). Frigate 5000, MQTT 1883 y el conector 8000 **nunca** se publican (`check_policy.py` lo exige).
Además solo `GET /clip/<frigate_id>` pasa por el proxy; `/`, `/estado` y cualquier otra ruta del conector responden 404.

| ENLACE | Publicación del proxy | URL con la que el conector llama a la oficina |
|---|---|---|
| `simulado` | `127.0.0.1:${PUERTO_CAMARAS}` (38444) | `https://ofi.condo.local` (alias en la red `condo_dist_enlace`) |
| `lan` | `${IP_CAMARAS}:${PUERTO_CAMARAS}` | `https://${IP_OFICINA}:${PUERTO_OFICINA}` |

Redes: `condo_cam_core` (10.78.2.0/24, interna) y `condo_cam_cam` (10.78.3.0/24, interna) para Frigate, MQTT, mediamtx y el conector; `enlace` (externa, no interna) solo para
`conector` (sale hacia la oficina) y `proxy_cam`. En modo simulado es `condo_dist_enlace` (10.80.0.0/24, compartida con la oficina); en `lan`, `condo_cam_salida` (10.78.9.0/24).

## Puesta en marcha (oficina primero; ver `../README.md` para el procedimiento completo)
```bash
cp .env.ejemplo .env                      # revisar ENLACE, IP_* y puertos (opcional: perfil.sh lo crea si falta)
scripts/gen_secrets.sh                    # genera los secretos de ESTE lado; token_clip_servicio debe ser IGUAL al de la oficina:
#   scripts/gen_secrets.sh --token-desde RUTA/token_clip_servicio     (si la oficina ya lo generó)
# copiar de la oficina: secrets/odoo_bot_api_key  (lo genera oficina/scripts/gen_bot_key.sh) y su CA publica:
scripts/importa_ca.sh RUTA/oficina_root.crt          # deja cache/ca/oficina_root.crt (ODOO_CA del conector)
scripts/perfil.sh camaras                 # valida, crea la red de enlace, revisa el reloj y levanta
scripts/exporta_ca.sh                     # CA publica de camaras -> cache/exporta/camaras_root.crt (copiar a la oficina)
scripts/demo_webcam.sh iniciar|parar|estado   # opcional: la webcam como cam2
```
`scripts/perfil.sh --seco camaras` solo valida la configuración. `scripts/perfil.sh pipeline` apaga la pila (sin `-v`). Exige >= 2 GiB libres y toma el cerrojo `.pila.lock` (flock).

## Detector (YOLOv9)
Esta rama usa YOLOv9 en ONNX 320x320 (Frigate `yolo-generic`, OpenVINO en la iGPU). `mvp2` conserva SSDLite (congelado). Los modelos quedan en `cache/modelos/` (fuera de git).
```bash
scripts/exporta_yolo.sh t                 # exporta yolov9-t-320 a cache/modelos/ (tamaños: t, s, m, c, e)
# en .env: MODELO_YOLO=yolov9-t-320       # por defecto; el formato es yolov9-<t|s|m|c|e>-320
# registrar el sha256 del .onnx en devsecops/entorno/modelos.lock (confianza en el primer uso)
scripts/perfil.sh camaras                 # verifica el hash contra modelos.lock y arranca
```
Para cambiar de tamaño: exportar el nuevo (`scripts/exporta_yolo.sh s`), cambiar `MODELO_YOLO`, registrar su hash y volver a ejecutar `perfil.sh camaras`. Límites y licencia (GPL-3.0): `LIMITES.md`.

```mermaid
flowchart LR
  A[exporta_yolo.sh] --> B[cache/modelos/*.onnx]
  B --> C[modelos.lock]
  C --> D[perfil.sh verifica sha256]
  D --> E[Frigate /modelos/detector.onnx]
  E --> F[eventos MQTT]
  F --> G[conector]
```

## Secretos (en `secrets/`, ignorado por git; nada de esto va a git ni a informes)
| Archivo | Origen |
|---|---|
| `mqtt_conector_password`, `mqtt_frigate_password`, `mosquitto_passwd` | `scripts/gen_secrets.sh` (solo de esta computadora) |
| `token_clip_servicio` | compartido con la oficina: **igual en ambas** |
| `odoo_bot_api_key` | la crea Odoo en la oficina (`oficina/scripts/gen_bot_key.sh [--copia-a ../camaras/secrets]`) y se copia aquí |

## Reloj
`scripts/revisa_reloj.sh` (lo llama `perfil.sh`) compara la hora local con la cabecera `Date` de la oficina y **avisa** (no bloquea) si la diferencia supera 2 s. Activar NTP en ambas.

## Pruebas y políticas
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s pruebas/unitarias     # 174 pruebas del conector (sin Docker)
python3 devsecops/politica/check_policy.py                                       # 0 incumplimientos
bash pruebas/pipeline/caso_politica.sh                                           # casos negativos sobre copias descartables
devsecops/pipeline.sh paso1                                                      # gitleaks, semgrep, trivy (efimeros, sin red) y politica
```
`pruebas/distribuido/` guarda el guion de D2 (no se ejecuta en D0/D1). Límites: `LIMITES.md`. Estructura: `servicios/` (conector, frigate, mediamtx datos, mosquitto, proxy_cam, simulador),
`comun/`, `scripts/`, `pruebas/`, `devsecops/`.
