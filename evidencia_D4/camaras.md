# Evidencia D4: lado cámaras

(Sin secretos, sin valores de `secrets/`, sin cifras que no se hayan observado. Datos sintéticos, tres VM QEMU en una sola laptop: cifras de una máquina, no extrapolables. Los pasos 1-6 son la plantilla de la guía; las pruebas de las tandas A y B están al final.)

## Datos del ensayo
- Fecha y hora de inicio: 2026-12-06 (arranque de la VM 12:3x, pila arriba 12:5x, hora de la VM)
- Tipo de máquina (laptop física / VM; versión de Debian o distribución): VM QEMU/KVM `camaras` (Debian 12 genericcloud, 2 vCPU, 3 GiB, disco 25 GB), preparada con `<raiz>/vm/`
- RAM libre al arrancar (`free -m`): 2919 MiB totales en la VM; con la pila arriba quedan ~1360 MiB disponibles (sin subir a 3,5 GiB)
- ¿Hay `/dev/dri/renderD128`? [ ] sí  [x] no   Detector usado: YOLOv9-t 320 con `openvino` `device: CPU` (inferencia ~13 ms según `/api/stats`)
- `ENLACE=lan`, IP_OFICINA=192.168.77.10, IP_CAMARAS=192.168.77.20: [x] confirmado
- Versiones (`docker --version`, `docker compose version`): Docker 29.10.1, Compose v5.8.1 (repo oficial de Docker para bookworm, instalado por cloud-init)

## Paso 1. Preparación
- [x] `docker run --rm hello-world` correcto (las imágenes bajaron por la NIC de Internet de la VM)
- [x] `docker compose version` es v2
- [x] `timedatectl`: reloj sincronizado (systemd-timesyncd)
- Observaciones: 

## Paso 2. Repo y direcciones
- [x] `.env` con ENLACE=lan y las dos IP (RENDER_GID=104, VIDEO_GID=44 de la VM)
- [x] `ip -4 -br addr` muestra la IP de cámaras en esta máquina
- [x] `ping` a la oficina responde (0,3-0,5 ms por la LAN virtual)
- Observaciones: 

## Paso 3. Secretos
- [x] `token_clip_servicio` copiado (se comprobó que el hash corto coincide con el de la oficina; el valor no se registra)
- [x] `odoo_bot_api_key` y `.meta` copiados (vía el anfitrión, en un directorio temporal ya borrado)
- [x] `cache/ca/oficina_root.crt` instalado (caducidad: oct 2036)
- [x] `secrets/` contiene solo los archivos esperados (nombres y permisos, sin contenido)
- Observaciones: 

## Paso 4. Arranque
- [x] `perfil.sh --seco camaras` válido
- [x] `perfil.sh camaras` terminó sin error
- [ ] Reloj: no se anotó la diferencia en el arranque; en la tanda B, con NTP reactivado, la diferencia cámaras-oficina fue de -0,06 a -0,25 s (límite 2 s)
- [x] Healthy: mosquitto [x]  frigate [x]  mediamtx [x]  cam_sim [x]  conector [x]  proxy [x]
- [x] `ss -ltn` muestra (lo comprueba verifica_camaras.sh) el proxy solo en 192.168.77.20:38444 (nunca 0.0.0.0)
- [x] 5000, 1883, 8000, 8971 y 8554 no escuchan en el anfitrión
- Observaciones: 

## Paso 5. Enlace
- [x] `camaras_root.crt` exportada y entregada a la oficina (vía el anfitrión)
- [x] La oficina confirmó `importa_ca.sh` y `fija_enlace.sh`
- Observaciones: 

## Paso 6. `verifica_camaras.sh`
- Código de salida: 0
- Comprobaciones OK / total: 16 / 16 (en lan no corre la 7)
- Salida (pegar sin secretos):
```
OK sano x6 (mosquitto, frigate, mediamtx, cam_sim, conector, proxy); solo condo_cam_proxy publica; proxy en 192.168.77.20:38444; / da 404;
OK puertos 5000/1883/8000/8971/8554 sin escuchar; OK el conector verifica a la oficina con su CA; OK con CA falsa el conector rechaza (SSLCertVerificationError)
```

## Paso 7. Pruebas
- `ataques_proxy_cam.sh`: no se ejecutó en D4 (los ataques HTTP se hicieron a mano desde `intruso`, ver tanda A).
- Flujo con webcam o simulador (incidencia con foto, clip por HTTPS, descarte y borrado en Frigate): [ ] hecho  [ ] no aplica. Resultado: ver «Extremo a extremo» (tanda A) y `oficina/evidencia_D4/oficina.md`, A2.
- Escaneo desde otro equipo de la LAN (`nmap -p-` a ambas IP): abiertos 38444, 22 y 5355 (ver tanda A).
- Certificado falso: hecho en tanda A (502, token no enviado); ver sección «Certificado falso».
- Corte real del enlace: ver tanda B (312 s y 1820 s; 0 duplicados, 0 fallidos).
- Observaciones: 

## Adaptaciones hechas SOLO dentro de la VM (copia extraída con `git archive HEAD`; el repo del anfitrión no se tocó)
- `servicios/frigate/config.yml`: `detectors.ov.device: GPU` -> `CPU` (la VM no tiene iGPU; tipo sigue siendo `openvino`, no `cpu`). YOLOv9 se mantiene.
- `compose.yaml`: se quitó el bloque `devices: /dev/dri/renderD128` de Frigate (no existe en la VM). `group_add` queda con RENDER_GID=104.
- `cache/modelos/yolov9-t-320.onnx` copiado desde el anfitrión por scp; `sha256sum` coincide con `devsecops/entorno/modelos.lock`; dentro del contenedor `/modelos/detector.onnx` tiene el mismo hash. Los `.pt` no se copiaron.
- Secretos: `token_clip_servicio` y la clave del bot pasaron por un directorio temporal del anfitrión (borrado); nunca se imprimieron valores. Clip cam1: lo sirve mediamtx/cam_sim (healthy).

## Defectos o huecos encontrados
| # | Descripción | Severidad | Corrección (commit) |
|---|---|---|---|
|   |   |   |   |

## Cierre
- Fecha y hora de fin: 
- [ ] `git status` limpio salvo `evidencia_D4/`
- [ ] Commit y push de `evidencia_D4/`

## Pruebas D4, tanda A (2026-12-06, tres VM en una laptop, datos sintéticos, no extrapolables)

### Extremo a extremo (resumen; el detalle está en `oficina/evidencia_D4/oficina.md`, sección A2)
- Frigate 0.18.2 con YOLOv9-t 320 en CPU (inferencia 13 ms, 5 fps, 0 stalls) detectó personas y coches del clip cam1. El conector creó incidencias con la instantánea real de Frigate (38 KB), sirvió los clips por `https://192.168.77.20:38444` con token (`clip_servido` 7,4 MB y 13 MB) y ejecutó el borrado al descartar (evento 200 -> 404 en < 8 s).
- Para que hubiera incidencias cortas (el coche aparcado deja el evento abierto y su clip pasa del límite de 25 MB) se cambió **solo en la copia de la VM** `servicios/conector/config/reglas.yaml`: horario permitido de N1 a `23:58`-`23:59` para que una persona en `piscina` disparase la regla. Restaurado al terminar (08:00-20:00) y conector reiniciado; no se tocó el repo del anfitrión.
- 169 accesos entregados de 169 detectados por el conector, 0 duplicados, cola 0 y fallidos 0 al final. Antes se perdieron 27 mensajes por un worker de Odoo con registro viejo (404); ver incidentes en `oficina.md`.

### Escaneo desde `intruso` (192.168.77.30, nmap 7.93, instalado por apt en la VM). Salida: `escaneo_intruso_salida.txt`
| Objetivo | TCP `-p-` (65 535) | UDP top 100 |
|---|---|---|
| oficina .10 | abiertos 38443 (proxy), 22 (SSH de la VM), 5355 (LLMNR de systemd-resolved de la imagen Debian); resto cerrados (RST) | todos `open\|filtered` o cerrados, sin respuesta de servicio |
| cámaras .20 | abiertos 38444 (proxy), 22, 5355; resto cerrados (RST) | ídem |
- 5000, 1883, 8000, 8971, 8554, 5432, 8069, 80 y 443: **cerrados** (RST, no filtrados) en ambas. El escaneo tardó 5,6 s (TCP) y 27 s (UDP).
- El 22 es la administración de la VM y el 5355 (LLMNR) viene de la imagen Debian; **no son parte del sistema**: en un equipo real se restringirían con cortafuegos o se desactivarían.
- Desde intruso (con `-k` porque no tiene la CA): `GET /clip/<id>` sin token -> 401; token falso (Authorization y X-Token) -> 401; `/` -> 404; `/api/events` -> 404; `/clip/../api/events` -> 404; HTTP plano al 38444 -> 400. Oficina: `/web/login` -> 200 (visible, declarado en LIMITES), `/web/database/manager` y `/web/database/` -> 403, `/json/2/...` sin clave o con clave falsa -> 401. Sin `-k`, intruso rechaza el certificado de ambos proxies (`verify error 20`, no confía en la CA). *Nota: el crudo `escaneo_intruso_salida.txt` solo conserva los códigos HTTP; el `verify error 20` y su línea final `Verify return code: 0 (ok)` (que corresponde a otra consulta, presumiblemente con la CA instalada) no están separados por consulta. Es observación del operador, sin respaldo fino en crudo.*

### Certificado falso
- Se levantó en intruso un servidor TLS con certificado autofirmado (SAN `192.168.77.30`) en el puerto 38444 y se cambió `condo.conector_url` (con `set_param`, reversible) a `https://192.168.77.30:38444`. Al abrir el clip desde Odoo: **502** y aviso «el conector no respondió»; el servidor falso **no recibió ninguna petición HTTP** (el handshake se abortó antes de enviar el token). Control con `curl -k`: el servidor falso sí respondía 200. `curl --cacert camaras_root.crt` al servidor falso: `ssl_verify=18`.
- Se restauró `condo.conector_url=https://192.168.77.20:38444` y se comprobó que el clip volvía a servirse (200). Además `verifica_oficina.sh` y `verifica_camaras.sh` (16/16 sin la 7) siguen confirmando el rechazo con CA falsa en ambos sentidos.
- **No hecha:** el sentido inverso con certificado falso de la oficina sobre la LAN (intruso suplantando a 192.168.77.10 para el conector); lo cubre `verifica_camaras.sh` con CA falsa, pero no se repitió con un servidor impostor.
- intruso apagada al terminar (`vm/apaga.sh`).

## Pruebas D4, tanda B (2026-12-06, tres VM en una laptop, datos sintéticos, no extrapolables)
Método: el guion `camaras/pruebas/distribuido/corte_enlace.sh` es de una sola máquina (usa `docker exec` en el postgres local y corta parando el proxy), así que se reescribió como orquestador desde el anfitrión (`camaras/evidencia_D4/tandaB_guiones/`, no se tocó ningún repo): en la VM `camaras` se detiene Frigate real, se recrea el conector con `ORIGEN=simulador` y se levanta el simulador (`condo_cam_simtmp`, ESC-24 = 250 objetos, 1000 mensajes cada corrida); el corte es `set_link nic_lan off` de la NIC LAN de `oficina` (corte real de capa 2, no se para ningún contenedor); las consultas a Odoo van por SSH a `condo_ofi_postgres`. Al terminar se restauró el conector normal y Frigate real, y se verificó `verifica_camaras.sh` (OK, rc 0).

| # | Prueba | Esperado | Obtenido | Resultado |
|---|---|---|---|---|
| 1 | Corte 310 s, 250 eventos | 250/250, 0 duplicados, cola 0, fallidos 0 | Previos: incidencias 4, accesos 210, cola 0, fallidos 0. Corte real 312 s. En el corte la cola llegó a 569 (cada incidencia genera varios mensajes en la cola, ~2,3 por incidencia), `odoo_inaccesible` activa desde ~60 s, 12 reintentos, fallidos 0. Al volver el enlace: cola 0 en **38 s**. 250 distintas, 250 filas, 0 duplicadas, fallidos 0, accesos sin cambio (210). | OK |
| 2a | Reloj de camaras +3 min | Entrega; plazos y claves sin cambio | Aviso `AVISO RELOJ: ... difiere 180 s`. 250/250, 0 duplicados, fallidos 0. Accesos: se aceptan tal cual (`fecha_hora` 171 s en el futuro respecto a Odoo, sin aviso: tolerancia 5 min), claves distintas. Plazos: `fecha_vencimiento` = hora de Odoo + 24 h (no depende de camaras). | OK |
| 2b | +10 min | Entrega; accesos ajustados | Aviso `difiere 600 s`. 250/250, 0 duplicados, fallidos 0. Los accesos llegan con `fecha_hora` 600 s adelantada y Odoo registra WARNING «en el futuro... se ajusta a la hora del servidor» (acceso con la hora de Odoo, 200 OK). | OK |
| 2c | -10 min | Entrega | Aviso `difiere -600 s`. 250/250, 0 duplicados, fallidos 0 (sin errores TLS, el certificado no falla por el reloj atrasado). Accesos aceptados con su hora (608 s anterior a la de Odoo), claves distintas. | OK |
| 2d | NTP reactivado | sincronía < 1 s | `set-ntp true`: sincronizó en 2-3 s; dif camaras-oficina -0,06 s (tras +3), -0,12 s (+10), -0,25 s (-10); `NTPSynchronized=yes` medido en camaras (oficina no se alteró y el guion no la consultó). | OK |
| 3 | Corte 1800 s, 1000 eventos | 1000/1000, 0 duplicados | Corte real 1820 s (4 corridas de ESC-24 de 250 cada una, inyectadas en t=1, 83, 166 y 249 s). Cola máxima 2272, fallidos 0 durante todo el corte, reintentos 14 -> 76 (alerta `odoo_inaccesible` continua). Memoria del anfitrión disponible mínima 5340 MiB (88 muestras; nunca cerca de 1500). Conector: 30 MiB de 512, `conector.db` 2 MB + WAL 4 MB. Al volver el enlace: cola 0 en **107 s** (~9 incidencias/s, ~21 mensajes/s, con 2 vCPU). 1000 distintas, 1000 filas, 0 duplicadas, fallidos 0. | OK |

Estado final (observado por el operador; el crudo solo recoge cola 0 y fallidos 0): 6 contenedores de camaras y 3 de oficina `healthy`, `lan` UP, NTP activo en camaras, cola 0, fallidos 0.

### Desfase de reloj (detalles)
- **El «aviso de arranque» no lo emite el conector.** Reiniciar `condo_cam_conector` no imprime nada sobre el reloj (0 líneas de reloj/aviso/error en su log con +3, +10 y -10). El aviso lo da `scripts/revisa_reloj.sh` (compara con la cabecera `Date` de Odoo, umbral 2 s) que llama `scripts/perfil.sh` al levantar la pila, y se ejecutó a mano en cada desfase: avisó las tres veces con la diferencia exacta (180, 600 y -600 s). Como en D3: solo avisa al arrancar, no vigila en marcha y nunca bloquea.
- **Coincide con la conducta de D3 (que solo se había probado contra el endpoint):** +3 min se acepta tal cual; +10 min se ajusta a la hora del servidor (tolerancia 5 min, WARNING en el log de Odoo); -10 min se acepta con su hora. Ni uno ni otro rechaza ni duplica; las incidencias usan `frigate_id|regla` (no dependen del reloj) y los plazos los calcula Odoo con su reloj. Novedad respecto a D3: ahora está medido con un reloj de kernel distinto y con eventos reales por el conector (el reloj del conector sigue al `frame_time`, que aquí lo genera el simulador con la hora de la VM `camaras`).
- Con +10 min los accesos pierden el orden fino (quedan con la hora de Odoo): límite ya declarado en D3. Con -10 min quedan 10 min antes de la hora real de Odoo.
- No se probó un salto de reloj hacia atrás con el conector en marcha y eventos ya vistos (el desfase se aplicó antes de inyectar y se reinició el conector).

### Problemas y artefactos de la tanda
1. **Defectos de guion míos (no del sistema):** (a) en la primera corrida de +3 min el escenario de accesos repetía fecha/cámara ya vista y el conector lo suprimió (0 accesos); (b) con +10 min inyecté a la vez ESC-24 (`frame_time` 2040) y accesos (2026): el reloj del conector salta entre fechas y caducó los objetos de acceso (0 accesos). Se repitieron los accesos por separado y quedaron bien (ver crudos). Nota para quien repita: no mezclar escenarios de fechas muy distintas a la vez.
2. **El anfitrión se suspendió ~20 min** (KDE powerdevil, 09:35:30 hora local) durante la prueba de -10 min: 19 de 250 incidencias llegaron al reanudarse. Para el corte de 30 min se usó `systemd-inhibit --what=sleep:idle`; sin incidentes.
3. El conector emite `silencio_available` (ruido conocido) y `odoo_inaccesible` mientras dura cada corte; esta última se apaga sola al volver el enlace.
4. No hizo falta reiniciar `condo_ofi_odoo` (no apareció `http_404`). No se usó `cli reintentar_fallidos` (fallidos siempre 0).
5. En la VM se creó y borró `escenarios/ESC-34N.json` (copia de ESC-34 con la hora de camaras); repos del anfitrión intactos.
- Crudos: `tandaB_corte_310s_salida.txt`, `tandaB_desfase_reloj_salida.txt`, `tandaB_corte_1800s_salida.txt`; guiones en `tandaB_guiones/`.
6. Los guiones de `tandaB_guiones/` se guardan como se usaron (sin `set -euo pipefail`; `setup.sh` solo `set -e`). En `lib.sh` la ruta absoluta del autor se sustituyó por la variable `RAIZ` (hay que definirla al repetirlos). Sin secretos: solo leen estado y lanzan el simulador.
7. Respaldo en crudo: la tanda B está respaldada por los `.txt`; de la tanda A solo hay crudo del escaneo/HTTP (`escaneo_intruso_salida.txt`) y de las pruebas del módulo (`oficina/evidencia_D4/pruebas_modulo_salida.txt`). El E2E (foto, clip 200, borrado 200 -> 404, 169 accesos) y el certificado falso (502) son observaciones del operador sin salida cruda archivada.

## Límites de la prueba D4 (declarados)
- Datos sintéticos (simulador de cámara y clip cam1), tres VM QEMU/KVM en **una** laptop, sin equipos físicos ni LAN real: tiempos y tasas (vaciado 38 s / 107 s, ~9 incidencias/s) no son extrapolables.
- Sin GPU ni cámara real. Frigate corrió en CPU con OpenVINO (`device: CPU`), adaptación hecha solo dentro de la VM; en las tandas B se detuvo Frigate y se usó el simulador del conector (`ORIGEN=simulador`).
- Las VM exponen SSH (22) y LLMNR (5355) por la imagen Debian; no forman parte del diseño y en un equipo real se cerrarían.
- El corte de enlace es de capa 2 en una NIC virtual de QEMU (no cubre fallos físicos, pérdida parcial ni latencia). Los relojes son de VM (`-rtc clock=vm`).
- La prueba de -10 min se vio afectada por la suspensión del anfitrión (~20 min); sus tiempos no son válidos, solo el resultado de entrega (250/250, 0 duplicados).
- No se probó el certificado impostor de la oficina frente al conector, ni un salto de reloj hacia atrás con el conector en marcha.
