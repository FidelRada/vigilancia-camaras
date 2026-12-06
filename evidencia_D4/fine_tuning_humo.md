# Prueba de humo de fine-tuning de YOLOv9-s (2026-12-06)

**Qué demuestra:** que la cadena completa funciona de punta a punta (datos propios → entrenamiento 1 época en CPU → reparametrización → ONNX 320 → verificación de forma e inferencia). **Qué NO demuestra:** ninguna mejora del modelo. Las métricas de abajo no significan nada (ver «Límites»).

Crudo saneado: `evidencia_D4/fine_tuning_humo_salida.txt`. Script: `pruebas/evaluacion/ft_humo.sh`; imagen y utilidades: `scripts/ft_yolo/`. Autorización del autor para la descarga de `yolov9-s.pt` y de las dependencias pip: 2026-12-06.

## Cadena

```mermaid
flowchart LR
  C[Clip público<br/>clip_peatonal_h264.mp4] --> F[25 fotogramas<br/>cv2, 20 train / 5 val]
  F --> P[Pseudo-etiquetas<br/>ONNX yolov9-t-320, umbral 0,5]
  P --> T[train_dual.py<br/>yolov9-s.pt, 1 época, CPU, lote 2]
  T --> R[reparametriza.py<br/>yolov9-s.yaml a gelan-s.yaml]
  R --> O[export.py --include onnx --simplify<br/>imgsz 320]
  O --> V[verifica.py + inferencia_val.py<br/>1x3x320x320 a 1x84x2100]
```

## Resultado por eslabón

| Eslabón | Resultado | Detalle |
|---|---|---|
| Descarga de pesos sin convertir | OK | `yolov9-s.pt`, release v0.1, 20 423 912 B |
| Imagen de entrenamiento | OK | `camaras-ft-yolo:1`, base `python:3.11-slim` por digest, commit YOLOv9 fijado `5b1ea9a8…` con tarball verificado, torch 2.8.0+cpu |
| Fotogramas + pseudo-etiquetas | OK | 25 fotogramas (20 train, 5 val): train 43 person + 56 car; val 10 person + 16 car; 0 cat, 0 dog |
| Entrenamiento (`train_dual.py`) | OK | 1 época, CPU, lote 2, `--workers 0`, `--img 320`, `hyp.scratch-high.yaml`, semilla 0 |
| Reparametrización | OK | 1339 tensores copiados, sin claves huérfanas (`gelan-s`, 7,1 M parámetros) |
| Exportación ONNX 320 | OK | `export.py --include onnx --simplify`, opset 12, 27,3 MB |
| Verificación de forma | OK | entrada `images [1,3,320,320] float32`; salida `output0 [1,84,2100] float32`; `onnx.checker` sin errores |
| Inferencia | OK | ver abajo |

## Pasos y versiones

1. `ft_humo.sh` comprueba RAM disponible ≥ 5 GiB, descarga `yolov9-s.pt` (TOFU, se imprime el hash) y construye la imagen (red solo en la construcción).
2. `prepara_datos.py` (contenedor `--network none`): 25 fotogramas equiespaciados del clip (640x480, 11,5 s, dominio público, ver `servicios/frigate/datos/LEEME.md`), pseudo-etiquetado con `cache/modelos/yolov9-t-320.onnx` (umbral 0,5, NMS 0,5, solo índices COCO 0 person, 2 car, 15 cat, 16 dog), validación = cada 5.º fotograma, YAML con los 80 nombres COCO (`nc=80`).
3. Entrenamiento: `nice -n 19 timeout 90m docker run --network none --memory 6g --cpus 6 … train_dual.py --device cpu --batch 2 --workers 0 --img 320 --epochs 1 --cfg models/detect/yolov9-s.yaml --weights yolov9-s.pt --hyp hyp.scratch-high.yaml --close-mosaic 0 --noplots --seed 0`.
4. `entrena_interno.sh`: `reparametriza.py` (equivalente en script de `tools/reparameterization.ipynb` para `s`), `export.py` y `verifica.py` (el mismo de `scripts/exporta_yolo/`), más `inferencia_val.py`.

Versiones: Python 3.11.18, torch 2.8.0+cpu, torchvision 0.23.0+cpu, numpy 2.4.6, onnx 1.18.0, onnxsim 0.4.36, onnxruntime 1.22.0, opencv-python-headless 5.1.0.95 (resto fijado en `scripts/ft_yolo/Dockerfile`). Commit YOLOv9 `5b1ea9a8b3f0ffe4fe0e203ec6232d788bb3fcff`.

## Hashes (SHA-256)

| Archivo | SHA-256 |
|---|---|
| `yolov9-s.pt` descargado (sin convertir) | `e232b9c0423ff04608d973e684f8ee808f933e6b7fc052787efb30e43b8acac5` |
| `cache/modelos/yolov9-s-ft-humo-320.onnx` (ajustado) | `a70d97be2c8fd0210a394c87f3b6680af6eb22dd5cdf0047297167c931af9524` |
| `yolov9-s-320.onnx` (base, para contraste) | `3fa3c072afc1225b91208c03de0eadbcf2e09c5c0fca82a57840cd164658cb4b` |

El hash del `.pt` está en `devsecops/entorno/modelos.lock` como `yolov9-s-entrenable` (el formato admitió la línea: `check_policy.py` da 0 incumplimientos y `caso_politica.sh` 117 casos, 0 incorrectos). El ONNX ajustado **no** está en el lock ni en el selector `MODELO_YOLO`, ni en ninguna configuración de Frigate; vive en `cache/` (fuera de git). El ONNX salió idéntico (mismo hash) en dos ejecuciones con la misma semilla.

## Tiempos y memoria

- Entrenamiento (1 época + validación): **19 s** (primera ejecución: 17 s). La estimación de «horas a días» de la guía aplica a un ajuste real, no a esto.
- Prueba completa con construcción de la imagen: **188 s** (3 min 8 s); sin construcción, unos 45 s.
- RAM pico del contenedor de entrenamiento: **≈ 1,0 GiB** (`docker stats` cada 5 s, así que con una corrida de 19 s son pocas muestras; orden de magnitud, no máximo exacto). Disponible en el anfitrión antes de empezar: ≈ 11 GiB.

## Métricas de la época (`runs/ft_humo/results.csv`) y qué significan

Precisión 0,692; exhaustividad 1,0; **mAP@0,5 = 0,881**; mAP@0,5:0,95 = 0,663 (5 imágenes de validación, 26 cajas: 10 person, 16 car).

**No significan nada.** Los pesos de partida ya detectan person y car en COCO; las «verdades» son las pseudo-etiquetas de un modelo de la misma familia; la validación son fotogramas vecinos de los de entrenamiento (un solo clip) y son solo 5. El valor alto refleja concordancia con las pseudo-etiquetas, no calidad. No se compara con el modelo base y no debe citarse como resultado de calidad.

## Inferencia del ONNX ajustado

`verifica.py` sobre 5 fotogramas del clip: confianza máxima de person 0,788 / 0,763 / 0,751 / 0,687 / 0,677 (13, 15, 16, 6 y 9 candidatos > 0,5), «HUMO OK». `inferencia_val.py` sobre 3 fotogramas de validación (confianza máxima por clase, candidatos > 0,5 sin NMS):

| Fotograma | person | car | cat | dog |
|---|---|---|---|---|
| clip_f00062 | 0,670 (13) | 0,769 (20) | 0,000 | 0,000 |
| clip_f00131 | 0,779 (13) | 0,809 (29) | 0,000 | 0,000 |
| clip_f00200 | 0,772 (9) | 0,890 (38) | 0,000 | 0,000 |

## Problemas encontrados (resueltos en la imagen, ver Dockerfile)

1. torch ≥ 2.6: `torch.load` con `weights_only=True` rechaza los checkpoints de YOLOv9; parche `weights_only=False` en `train_dual.py`, `utils/general.py` y `models/experimental.py`.
2. numpy 2.x: `np.trapz` ya no existe y rompía la validación al final de la época; parche a `np.trapezoid` en `utils/metrics.py`.
3. Sin red, `train_dual.py` intenta bajar `Arial.ttf`; se da una fuente local (DejaVu de matplotlib) con `YOLOV5_CONFIG_DIR`. Aparece un aviso de `export.py` («AutoUpdate» de `onnx-simplifier` fallando sin red): no es fatal, `onnxsim` ya está instalado.
4. `python -I` ignora `PYTHONPATH`; `reparametriza.py` se ejecuta sin `-I` (es código propio y versionado).
5. `check_policy.py` exige digest en los `FROM`: la imagen de entrenamiento parte de la misma base por digest en vez de la imagen local de exportación.

## Límites

- **1 época, CPU, ~25 imágenes** de un solo clip de 11,5 s; fotogramas vecinos en train y val (fuga de información). Es una prueba de humo, no un ajuste.
- **Pseudo-etiquetas, no etiquetado humano:** generadas con el ONNX base `yolov9-t-320` (umbral 0,5); solo repiten lo que el modelo ya ve y sus errores. Label Studio local queda documentado (`docs/FINE_TUNING_YOLO.md`, sección 4) para el caso real.
- No hay cat ni dog en el clip; esas clases no recibieron ejemplos.
- **No mejora el modelo** ni se midió contra el base; las métricas no son evidencia de calidad.
- Se partió de `yolov9-s.pt` (no hay `yolov9-t.pt` sin convertir probado); el tamaño `t` queda sin verificar.
- **GPL-3.0:** YOLOv9 es GPL-3.0 y alcanza a los pesos ajustados y al ONNX; entregarlos a terceros obliga a ofrecer la fuente. Uso interno/académico aquí.
- Datos: solo el clip público de Wikimedia Commons; ninguna imagen de residentes, ningún servicio externo (sin Colab/Kaggle); entrenamiento con `--network none`.
- No se levantó Frigate ni se tocó `condo_mvp_*`, `odoo19*`, mvp2 ni `oficina/`.
