# Ajuste fino (fine-tuning) de YOLOv9-t para las cámaras del condominio

Estado: **guía de diseño + prueba de humo ejecutada el 2026-12-06** (ver `evidencia_D4/fine_tuning_humo.md`; script `pruebas/evaluacion/ft_humo.sh`, imagen `scripts/ft_yolo/`). La prueba demuestra que la cadena técnica funciona (datos → entrenamiento 1 época en CPU → reparametrización → ONNX 320), **no** que el modelo mejore. Lo demás (ajuste real, medición con video propio) sigue sin ejecutarse: los comandos de las secciones 5 y 6 son *ilustrativos*, salvo lo confirmado por la prueba (marcas «verificado en la prueba de humo» abajo). Las cifras de datos son órdenes de magnitud con cautela, no resultados.

Contexto: el MVP pasa de SSDLite a **YOLOv9-t 320 exportado a ONNX**, servido por Frigate 0.18.2 con OpenVINO en una iGPU Intel (sin CUDA). `scripts/exporta_yolo.sh <tamaño>` (existe en la rama; su exportación ya se ejecutó, el fine-tuning no) hace la exportación en una imagen Docker con el repo `WongKinYiu/yolov9` en un commit fijo. `MODELO_YOLO=yolov9-<t|s|m|c|e>-320` elige el modelo y su hash va en `devsecops/entorno/modelos.lock`. Las normas del conector (`servicios/conector/config/reglas.yaml`) usan solo `person`, `car`, `dog` y `cat` (`etiquetas_validas`), con el labelmap COCO-80 de Frigate (`/labelmap/coco-80.txt`, que además mapea `bus` y `truck` a `car`).

## 1. Por qué ajustar

Un modelo preentrenado en COCO no vio tu condominio. Casos donde se espera peor desempeño (hipótesis, **por verificar con medición**):

- Cámaras de noche, con infrarrojo o poca luz.
- Lluvia, reflejos y gotas sobre el lente.
- Ángulos altos y picados, donde personas y autos se ven de arriba y escorzados.
- Perros y gatos pequeños, que a 320 px ocupan pocos píxeles.
- Vehículos detenidos mucho tiempo (norma N3), parcialmente tapados o en sombra.

La meta **no** es «un modelo mejor» a priori, sino **medir antes y después con video propio**: precisión (de lo que detecta, cuánto es real) y exhaustividad (de lo real, cuánto detecta). Si el modelo base ya cumple en tus cámaras, no se ajusta.

## 2. Datos

### Formato YOLO

```
datasets/condominio/
  images/{train,val,test}/*.jpg
  labels/{train,val,test}/*.txt     # mismo nombre base que la imagen
  condominio.yaml
```

Cada `.txt` tiene una línea por objeto: `clase cx cy w h`, con centro y tamaño **normalizados** a [0, 1] respecto al ancho y alto de la imagen. Una imagen sin objetos lleva `.txt` vacío (útil como negativo: farolas, sombras, árboles).

### Opción A (recomendada): mantener `nc=80` con índices COCO

Se conserva la cabeza de 80 clases y se etiqueta solo con los índices COCO 0 `person`, 2 `car`, 15 `cat`, 16 `dog`. Ventaja: el ONNX resultante sigue siendo compatible con `coco-80.txt` y con el mapeo de `bus`/`truck` a `car`, sin tocar Frigate ni la política. Riesgo (por verificar): al no ver ejemplos de las otras 76 clases, el ajuste podría degradarlas; no importa para las normas, pero conviene medir falsos positivos.

### Opción B: `nc=4` con labelmap propio

Clases `0 person, 1 car, 2 dog, 3 cat` (u otro orden). Obliga a: un labelmap propio **versionado en el repo**, `labelmap_path` distinto en `servicios/frigate/config.yml`, y que `devsecops/politica/check_policy.py` lo controle (que el labelmap coincida con `etiquetas_validas` y con `objects.track`). Sin ese control, un desfase de índices produce avisos con la etiqueta equivocada sin que nada falle. Se pierde el mapeo `bus`/`truck` a `car` salvo que se etiquete así.

### División train/val/test

- Dividir **por secuencia o por día/cámara, no por fotograma**: fotogramas vecinos del mismo clip son casi idénticos y filtrarían información de train a val/test (la métrica saldría inflada).
- Una proporción de partida habitual es 70/15/15; ajustarla si hay pocas secuencias.
- `test` se toca **una sola vez**, al final, y es el mismo conjunto que se usa para comparar el modelo base y el ajustado.
- Incluir noche, lluvia y cada cámara en las tres particiones.

### Cuántas imágenes (orden de magnitud, con cautela)

No hay un número mágico. Como referencia general de la práctica (no medida aquí): cientos de imágenes por clase de interés ya permiten ver una diferencia en un dominio estrecho; miles dan resultados más estables; con pocas decenas el riesgo de sobreajuste domina. Las clases raras (gatos, perros pequeños) serán el cuello de botella. Lo honesto es empezar con un lote pequeño, medir y decidir si vale la pena etiquetar más.

## 3. Privacidad y licencias

**Privacidad** (el dataset contiene personas, matrículas y espacios privados):

- **Consentimiento**: la administración del condominio debe autorizar por escrito el uso de las grabaciones para entrenar; informar a residentes. Sin eso, solo video propio del autor o de dominio público.
- **Minimización**: extraer solo los fotogramas necesarios; recortar o difuminar zonas ajenas (ventanas, vía pública) cuando no aporten; no conservar audio ni metadatos innecesarios.
- **Retención definida**: fijar y documentar un plazo (a decidir por el autor/administración) y borrar el dataset y los fotogramas intermedios al vencer. Los pesos pueden memorizar parcialmente datos de entrenamiento: tratar el `.pt` ajustado como derivado de datos personales.
- **`datasets/` fuera de git.** Hoy `.gitignore` no lo incluye: **hay que agregar `datasets/`** (y conviene `runs/`, `*.pt`) — lo hace el coordinador, no este documento.
- **Nada de imágenes de residentes en Colab, Kaggle ni servicios externos** sin autorización explícita y por escrito. Etiquetado y entrenamiento son locales por defecto.

**Licencias**:

- **YOLOv9 (WongKinYiu/yolov9) es GPL-3.0.** El ONNX exportado y los pesos ajustados son obras derivadas. El uso académico e interno está bien; **entregarlos a terceros obliga a ofrecer la fuente** correspondiente (código, configuración y scripts de entrenamiento) bajo GPL-3.0. Consultar al tutor antes de redistribuir. (Esto es una lectura práctica, no asesoría legal.)
- **Anotaciones de COCO**: CC BY 4.0 (requiere atribución). Las imágenes de COCO tienen licencias Flickr variadas; este plan no las redistribuye.
- **Frigate**: MIT.
- El clip de prueba `servicios/frigate/datos/clip_peatonal_h264.mp4` es de dominio público (ver `servicios/frigate/datos/LEEME.md`).

## 4. Etiquetado

**Label Studio en local** (por ejemplo, en un contenedor sin red hacia fuera y con volumen en `datasets/`). No CVAT: es pesado para una laptop. Plantilla de detección con cajas (`RectangleLabels`) y las 4 clases. Exportar en formato **YOLO** (genera `images/`, `labels/` y `classes.txt`). Si se usa la opción A, remapear el orden de `classes.txt` a los índices COCO (0, 2, 15, 16) en la exportación o con un paso posterior; verificar con un script que ningún `.txt` tenga índices fuera de lo esperado.

Una idea para ahorrar horas: **preetiquetar con el modelo base** y corregir a mano (las pseudo-etiquetas sin corregir solo reproducen los errores del modelo; ver sección 7). Revisar una muestra por un segundo anotador si es posible.

## 5. Entrenamiento

Todo **por verificar** con la prueba de humo (sección 7).

- YOLOv9 se entrena con `train_dual.py` desde pesos **no convertidos** (`yolov9-t.pt`), que conservan la rama auxiliar. Después hay que **reparametrizar** (quitar la rama auxiliar y fusionar) antes de exportar. Los `*-converted.pt` son **solo de inferencia**: no sirven para continuar el entrenamiento.
- **Verificado en la prueba de humo (2026-12-06):** la release v0.1 trae `yolov9-s.pt` sin convertir (sí entrena con `train_dual.py`); no se comprobó `yolov9-t.pt` sin convertir (la prueba usó `s`). Con torch 2.8 y numpy 2 hubo que parchear el repo en la imagen (`weights_only=False`, `np.trapz` → `np.trapezoid`) y dar una fuente local (Arial.ttf) para entrenar sin red; todo está en `scripts/ft_yolo/Dockerfile`. La reparametrización se hizo con el equivalente en script de `tools/reparameterization.ipynb` (`scripts/ft_yolo/reparametriza.py`, `yolov9-s.yaml` → `gelan-s.yaml`).
- **POR VERIFICAR:** si la release oficial no trae pesos sin convertir para el tamaño `t`, la vía alternativa es `train.py` con `models/detect/gelan-t.yaml` (arquitectura GELAN, sin rama auxiliar), partiendo de otros pesos o desde cero. No se afirma que esto funcione ni qué pesos existen hasta que la prueba de humo lo compruebe.

Comandos de ejemplo (**ilustrativos, por verificar**; se ejecutan dentro de la imagen de exportación, no en el anfitrión):

```bash
# Con pesos sin convertir (si existen para t)
python train_dual.py --workers 2 --device cpu --batch 8 --data /datos/condominio.yaml \
  --img 320 --cfg models/detect/yolov9-t.yaml --weights yolov9-t.pt \
  --name ft1 --hyp data/hyps/hyp.scratch-low.yaml --epochs 50 --close-mosaic 10

# Alternativa si no hay pesos sin convertir (por verificar)
python train.py --workers 2 --device cpu --batch 8 --data /datos/condominio.yaml \
  --img 320 --cfg models/detect/gelan-t.yaml --weights '' \
  --name ft1_gelan --hyp data/hyps/hyp.scratch-low.yaml --epochs 100
```

Hiperparámetros iniciales prudentes (a ajustar con la curva de validación; no son valores probados aquí):

- `--img 320`, el mismo tamaño que se exporta y que usa Frigate.
- Tasa de aprendizaje baja para ajuste fino (la `hyp.scratch-low` ya es conservadora; por verificar si conviene reducirla más al partir de pesos preentrenados).
- 30–50 épocas con parada temprana por mAP de validación; `--close-mosaic` en las últimas épocas.
- Aumentos moderados; **sin** volteos que rompan el sentido de las zonas de acceso solo si el sentido importa a la imagen (por verificar). Añadir aumentos de brillo/ruido para noche y lluvia.
- Lote pequeño (CPU, RAM limitada) y `--workers` bajos.

Recursos: en la laptop (solo CPU) el entrenamiento tarda **de horas a días** según imágenes y épocas (no medido). Una GPU externa solo se usa con **datos no sensibles** (p. ej. el clip público o datasets abiertos) y con el **OK explícito del autor**.

## 6. De pesos ajustados a Frigate

1. **Reparametrizar** el `best.pt` de `train_dual.py` (script `reparameterization.py` del repo YOLOv9; por verificar su uso exacto para `t`) para obtener un modelo de inferencia.
2. **Exportar con la misma cadena**: `scripts/exporta_yolo.sh` a ONNX 320 (`export.py --include onnx --simplify --imgsz 320`), para no introducir diferencias entre base y ajustado. Habrá que decidir cómo pasar pesos propios al script (por verificar: hoy toma un tamaño).
3. **Nombre nuevo**, por ejemplo `yolov9-t-320-ft1`. Ojo: el selector actual solo admite `yolov9-[tsmce]-320`; habría que **ampliar el patrón** (p. ej. un sufijo `-ft<N>`) **y la política** (`check_policy.py`) para aceptarlo.
4. **Registrar el hash** (SHA-256) del ONNX en `devsecops/entorno/modelos.lock`. (Ese archivo y el script no existen aún en esta rama al escribir este documento; por verificar.)
5. **Comparar** con `pruebas/evaluacion/compara_modelos.sh`. **Por verificar:** ese script no está en `pruebas/evaluacion/` hoy (solo `reglas_accesos.py`, `repro_b190.py`, `verdad_terreno.json`); si no llega, la comparación se hace como en la sección 8.
6. Si se usa la opción B (`nc=4`), cambiar también `labelmap_path` en `servicios/frigate/config.yml`.

## 7. Prueba de humo `ft_humo.sh` (diseño original; ejecutada el 2026-12-06 con variantes, ver `evidencia_D4/fine_tuning_humo.md`)

Variantes respecto al diseño de abajo: se usó `yolov9-s` (no hay `yolov9-t.pt` sin convertir probado), 25 fotogramas (20 train / 5 val, val = cada 5.º fotograma), lote 2, `--workers 0`, 6 GB y 6 CPU.

Objetivo: comprobar que **la cadena técnica funciona de punta a punta** (datos → entrenamiento → reparametrización → ONNX). **No demuestra ninguna mejora**: con 1 época, unas 20 imágenes y pseudo-etiquetas del propio modelo base, no hay nada que mejorar; cualquier cambio en la métrica es ruido. No debe citarse como resultado de calidad.

Diseño:

1. Extraer ~20 fotogramas de `servicios/frigate/datos/clip_peatonal_h264.mp4` (dominio público, 640x480) con ffmpeg, espaciados en el tiempo.
2. Pseudo-etiquetar con el modelo base ya exportado (inferencia ONNX) y escribir los `.txt` YOLO solo para `person`, `car`, `dog`, `cat` (índices COCO 0, 2, 16, 15).
3. Armar un `condominio.yaml` mínimo (train y val sobre el mismo puñado; es una prueba de humo, no de generalización).
4. Entrenar **1 época en CPU** dentro de la imagen de exportación, aislado:

```bash
# Ilustrativo, por verificar
docker run --rm --network none --memory 4g --cpus 6 \
  -v "$PWD/datasets/humo:/datos" -v "$PWD/runs:/runs" <imagen_exporta_yolo> \
  timeout 60m python train_dual.py --device cpu --batch 4 --workers 1 \
    --img 320 --epochs 1 --data /datos/humo.yaml --weights yolov9-t.pt ...
```

5. Reparametrizar y exportar a ONNX 320 con la misma cadena; verificar que el ONNX carga y que sus salidas tienen la forma esperada.

`--network none` implica que los pesos base y el commit del repo ya deben estar dentro de la imagen o montados (sin descargas dentro del contenedor). Se ejecuta **solo con el OK del autor**. Los resultados (incluido si existen pesos sin convertir para `t`) se registran como evidencia y recién entonces se actualizan las marcas «por verificar» de la sección 5.

## 8. Medición

Flujo, en línea con la Tabla de evaluación de la monografía (por verificar la numeración exacta de la tabla en el texto):

1. Anotar a mano un conjunto **de prueba propio** con video real de las cámaras (no usado en entrenamiento) y fijar la verdad de terreno por hecho (regla, cámara, instante) y por fotograma (cajas).
2. Medir **a nivel de detección**: precisión y exhaustividad por clase con IoU fijo (p. ej. 0,5; a decidir), para el modelo base y el ajustado sobre el **mismo** `test`.
3. Medir **a nivel de norma**: pasar el mismo video por Frigate + conector con cada modelo y comparar incidencias contra la verdad de terreno. Lo que hay hoy en `pruebas/evaluacion/` es `reglas_accesos.py` (línea base **sintética**, sobre el simulador, tolerancia ±5 s; definiciones de VP/FP/FN, precisión y exhaustividad) y `verdad_terreno.json` (escrita a mano, sin anotación humana ni video real). Sirve de plantilla para el formato, pero **hay que escribir una verdad de terreno de video real**; no se puede reutilizar la sintética para concluir sobre el ajuste.
4. Reportar también falsos positivos por hora y por cámara (afectan a los avisos al vigilante), por separado de día y noche.
5. Conservar `modelos.lock`, commit de YOLOv9, hiperparámetros y semilla junto a cada cifra, y rotular: «video de N cámaras, laptop, no extrapolable».

## 9. Límites

- Solo se ejecutó la prueba de humo (sección 7); no hay ajuste real ni medición con video propio, y no hay cifras de mejora.
- El ajuste puede **empeorar** otros casos (olvido, sobreajuste a pocas cámaras); por eso se mide en `test` separado por secuencia.
- Las pseudo-etiquetas no aportan información nueva.
- A 320 px los objetos pequeños (gatos, perros lejanos) pueden seguir perdiéndose independientemente del ajuste; subir la resolución afecta la carga de la iGPU (no medido).
- Dependencia de pesos y de la release de YOLOv9 por verificar; GPL-3.0 limita la redistribución.
- Sin GPU local, el entrenamiento serio es lento; la GPU externa exige datos no sensibles y autorización.
- Los scripts `exporta_yolo.sh`, `ft_humo.sh`, `compara_modelos.sh` y el archivo `modelos.lock` pueden no existir todavía; este documento es un diseño.

## Flujo

```mermaid
flowchart LR
  D[Datos propios<br/>datasets/ fuera de git] --> E[Etiquetado<br/>Label Studio local]
  E --> T[Entrenamiento<br/>train_dual.py, CPU]
  T --> R[Reparametrización]
  R --> O[ONNX 320<br/>exporta_yolo.sh]
  O --> L[modelos.lock<br/>hash + política]
  L --> F[Frigate 0.18.2<br/>OpenVINO iGPU]
  F --> M[Medición<br/>precisión y exhaustividad]
  M -. decide si se reajusta .-> D
```
