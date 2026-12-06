# Imagen de ENTRENAMIENTO (solo CPU) para la prueba de humo de fine-tuning de YOLOv9.
# Misma base que scripts/exporta_yolo (python:3.11-slim por digest), mismo commit fijado de
# WongKinYiu/yolov9 verificado por sha256 del tarball y torch 2.8.0+cpu. Autocontenida: todas las
# dependencias de requirements.txt del commit (sin cotas superiores allí) quedan FIJADAS aquí a
# las versiones resueltas en la prueba. Construcción (builder clásico, sin buildx):
#   docker build --memory 3g -t camaras-ft-yolo:1 scripts/ft_yolo
FROM python@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34

ARG YOLOV9_SHA=5b1ea9a8b3f0ffe4fe0e203ec6232d788bb3fcff
ARG YOLOV9_TAR_SHA256=d115ea149be3cd7aa30275ac15a968ba2113e360c64f4490a5acf3e1a37174f1

ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONUNBUFFERED=1 \
    YOLOV5_CONFIG_DIR=/opt/yolo_config

RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 libgomp1 curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# torch/torchvision CPU (NO la rueda CUDA)
RUN pip install torch==2.8.0 torchvision==0.23.0 --index-url https://download.pytorch.org/whl/cpu

# Repo de YOLOv9 en un commit fijo, con verificación del sha256 del tarball
RUN curl -fsSL -o /tmp/y.tar.gz https://github.com/WongKinYiu/yolov9/archive/${YOLOV9_SHA}.tar.gz \
    && echo "${YOLOV9_TAR_SHA256}  /tmp/y.tar.gz" | sha256sum -c - \
    && mkdir /opt/yolov9 && tar xzf /tmp/y.tar.gz -C /opt/yolov9 --strip-components=1 && rm /tmp/y.tar.gz

# Dependencias de entrenamiento y exportación, con versión fija (opencv headless en vez de opencv-python)
RUN pip install numpy==2.4.6 pandas==3.1.2 matplotlib==3.11.2 seaborn==0.13.2 scipy==1.17.1 \
        tqdm==4.70.1 tensorboard==2.22.0 thop==0.1.1.post2209072238 psutil==7.2.2 PyYAML==6.0.4 \
        pillow==13.0.0 requests==2.34.2 GitPython==3.2.1 ipython==9.19.1 albumentations==2.0.8 \
        pycocotools==2.0.11 opencv-python-headless==5.1.0.95 \
        onnx==1.18.0 onnxsim==0.4.36 onnxruntime==1.22.0 \
    && pip check

# torch>=2.6 usa weights_only=True por defecto: los checkpoints de YOLOv9 necesitan False
RUN sed -i "s/map_location='cpu')/map_location='cpu', weights_only=False)/" /opt/yolov9/models/experimental.py /opt/yolov9/train_dual.py \
    && sed -i "s/map_location=torch.device('cpu'))/map_location=torch.device('cpu'), weights_only=False)/" /opt/yolov9/utils/general.py \
    && grep -n "weights_only" /opt/yolov9/models/experimental.py /opt/yolov9/train_dual.py /opt/yolov9/utils/general.py

# numpy 2.x quitó np.trapz (lo usa utils/metrics.py al validar): su reemplazo es np.trapezoid
RUN sed -i 's/np\.trapz(/np.trapezoid(/' /opt/yolov9/utils/metrics.py && grep -n "trapezoid" /opt/yolov9/utils/metrics.py

# Sin red al entrenar: YOLOv9 intenta bajar Arial.ttf; se le da una fuente local (DejaVu, de matplotlib)
RUN mkdir -p /opt/yolo_config && chmod 777 /opt/yolo_config \
    && cp "$(python -c 'import matplotlib,os;print(os.path.join(matplotlib.get_data_path(),"fonts/ttf/DejaVuSans.ttf"))')" /opt/yolo_config/Arial.ttf

WORKDIR /opt/yolov9
