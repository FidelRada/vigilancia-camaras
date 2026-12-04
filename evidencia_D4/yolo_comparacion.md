# Comparación de detectores en Frigate (YOLOv9-t, YOLOv9-s, SSDLite)

> Datos sintéticos, un clip de prueba, una laptop, no extrapolables; no es medida de precisión.

Fecha: 2026-12-04 · repo `camaras` commit `822cf39` · script `pruebas/evaluacion/compara_modelos.sh 120` · salida cruda: `yolo_comparacion.txt`.
Condiciones: Frigate 0.18.2, detector OpenVINO en la iGPU, `cam1` con `clip_peatonal_h264.mp4` en bucle a 5 fps (detect 640x480), oficina arriba (misma laptop, `ENLACE=simulado`), suspensión bloqueada. Una pila a la vez, en serie, mismo orden: t -> s -> SSDLite -> t. Por modelo: 25 s de calentamiento y 120 s de medición con 12 muestras de `/api/stats` (cada 10 s); eventos con `start_time` posterior al inicio de la medición. `docker stats --no-stream` al final de cada ventana. Config de SSDLite = copia de `config.yml` en `cache/` (no versionada) que difiere **solo** en el bloque `model:` (`diff` en el crudo), montada con un override temporal.

| Modelo | inference_speed (ms) media [min-max] | detection_fps media | camera_fps | CPU contenedor | RAM contenedor | Eventos (`car` / `person`) | top_score máx / mediana car | top_score máx / mediana person |
|---|---|---|---|---|---|---|---|---|
| yolov9-t-320 (1.ª) | 9,37 [8,26-10,46] | 17,03 | 5,02 | 19,2 % | 1,333 GiB | 62 (41 / 21) | 0,93 / 0,87 | 0,84 / 0,82 |
| yolov9-s-320 | 12,47 [11,95-13,45] | 17,58 | 5,01 | 22,5 % | 1,391 GiB | 98 (52 / 46) | 0,94 / 0,91 | 0,86 / 0,84 |
| SSDLite (imagen, 300 nhwc bgr) | 7,10 [5,92-8,26] | 16,69 | 5,03 | 16,2 % | 1,301 GiB | 96 (69 / 27) | 0,95 / 0,90 | 0,95 / 0,90 |
| yolov9-t-320 (2.ª) | 9,43 [8,82-10,12] | 16,82 | 5,04 | 19,0 % | 1,346 GiB | 75 (52 / 23) | 0,93 / 0,87 | 0,85 / 0,82 |

Lecturas (con cautela):
- Latencia en iGPU: SSDLite < YOLOv9-t < YOLOv9-s. t repite (9,37 y 9,43 ms), así que la medida de tiempo es estable. Los tres sostienen 5 fps de entrada sin saltar cuadros; sobra margen con una cámara.
- CPU y RAM del contenedor casi iguales entre modelos (no se midió por proceso, así que no se atribuye a ffmpeg ni a otro componente). CPU de un instante, no promedio.
- Eventos: **no son comparables como precisión**. t en la 1.ª y 2.ª ventana dio 62 y 75 con el mismo modelo y clip: la variación entre ventanas del mismo modelo (fase del bucle del clip, objetos que siguen vivos al cierre) es del orden de la diferencia entre modelos. Los `top_score` son confianzas del modelo, no aciertos; no hay verdad de terreno en esta medición. Sin sesgo de modelo aparente más allá de que SSDLite da confianzas altas también en `person`.
- Cada arranque comprobó el modelo cargado (`model_type`, `path`, `width`) y el log `Loading OpenVINO model ... on device GPU`; yolov9-s con su hash de `modelos.lock`.

Estado final: pila de cámaras de nuevo en yolov9-t-320 (hasta apagarla con `perfil.sh pipeline`).
