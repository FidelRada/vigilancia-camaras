# Frigate con YOLOv9 (ONNX 320): verificación y punta a punta

> Datos sintéticos, un clip de prueba, una laptop, no extrapolables; no es medida de precisión.

Fecha: 2026-12-04 · repo `camaras` commit `822cf39` (rama `feature/yolov9`) · oficina en `staging`, misma laptop, `ENLACE=simulado` · `MODELO_YOLO=yolov9-t-320` (defecto). Clip `cam1`: `clip_peatonal_h264.mp4` (peatones en un cruce), 640x480 a 5 fps.
Orden: oficina (`scripts/perfil.sh oficina`) y después cámaras (`scripts/perfil.sh camaras`). Salida cruda: `yolo_frigate.txt`.

## 1. Verificación de que corre YOLO de verdad
| Comprobación | Resultado | OK |
|---|---|---|
| `/api/config` `model.model_type` | `yolo-generic` | sí |
| `model.path` / `width` / `labelmap_path` | `/modelos/detector.onnx` / 320 / `/labelmap/coco-80.txt` | sí |
| Detector | `type: openvino`, `device: GPU` | sí |
| Log | `Loading OpenVINO model /modelos/detector.onnx on device GPU`; 0 tracebacks | sí |
| `sha256sum /modelos/detector.onnx` en el contenedor | `ef9bf742…23af374`, idéntico a `modelos.lock` (yolov9-t-320) | sí |
| `/api/stats` `inference_speed` | 10,07 ms (inicio) y 9,81 ms (~4 min) | sí |
| fps de cam1 | camera 5,0 · proceso 5,1 · detección 17,2 (cuadros enviados al detector; incluye varias regiones por cuadro) · 0 skipped, 0 stalls | sí |

Observación: el log trae `ERROR: Config file is read-only, unable to migrate config file`; es inocuo (el `config.yml` se monta `:ro` a propósito). Al arrancar también aparecen 502 del auth interno de Frigate frente a DELETE de eventos antiguos pendientes del conector (ruido de arranque, ver D3).

## 2. Punta a punta con el clip (~4 min)
- **Frigate:** a los ~4 min había eventos `person` (38) y `car` (62) en `/api/events` (límite 100; incluyen la corrida), con `top_score` 0,70 a 0,92. Entran en zonas: `acceso_exterior`, `acceso_interior`, `no_estacionar` y `piscina` (en una misma pasada un objeto toca varias zonas porque son provisionales y se solapan).
- **MQTT -> conector:** llegan. El conector registra `acceso` (entrada), `acceso_cancelado` (`regreso_mismo_objeto` / `regreso_otro_id`) y `suprimido_antirrebote` de `N3_ESTACIONAMIENTO`; cola 0, fallidos 0, sin rechazados.
- **Odoo:** desde el arranque se creó **1 incidencia** (nº 588: cam1, `car`, zona `no_estacionar`, regla 3 = estacionamiento, estado `nueva`, puntaje 0,88) y **+30 registros de acceso** (27 entrada, 3 salida) en la ventana de ~4 min; al terminar toda la prueba (~16 min) iban +5 incidencias y +145 accesos.
  - Esperado: N1 (piscina fuera de horario 08:00 a 20:00) **no** debía disparar: eran las 14:4x hora local, dentro del horario, aunque `person` entra en `piscina`. Los accesos exterior↔interior sí debían registrarse (se registraron). N3 (vehículo estacionado en `no_estacionar` tras el tiempo mínimo) disparó con `car`; el antirrebote suprime los repetidos (de ahí solo 1 incidencia).
- `pruebas/distribuido/verifica_camaras.sh`: **17/17 OK**.

## 3. Incidente operativo y límite
Un primer intento (13:59) cargó YOLOv9 bien en la iGPU, pero a las 14:01 la laptop **se suspendió** y al reanudar (14:37) se **congeló** (cuelgue del driver i915 con la iGPU en cómputo OpenVINO; según el registro del sistema del arranque anterior: suspensión 14:01, reanudación 14:37 y congelamiento, sin eventos de falta de memoria). Mitigación: `systemd-inhibit` bloqueando la suspensión (`sleep:idle:handle-lid-switch`) durante las pruebas.
**Límite operativo: con el detector en la iGPU, el equipo de cámaras no debe suspenderse** (desactivar suspensión y acción de tapa en el equipo real).
