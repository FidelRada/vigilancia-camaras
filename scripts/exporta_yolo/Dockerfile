# Imagen reproducible para exportar YOLOv9 a ONNX (solo CPU).
# Se construye con el builder clásico (sin buildx):
#   docker build --memory 3g -t camaras-exporta-yolo:1 scripts/exporta_yolo
FROM python@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34
# (python:3.11-slim fijada por digest)

ARG YOLOV9_SHA=5b1ea9a8b3f0ffe4fe0e203ec6232d788bb3fcff
ARG YOLOV9_TAR_SHA256=d115ea149be3cd7aa30275ac15a968ba2113e360c64f4490a5acf3e1a37174f1

ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONUNBUFFERED=1

# Bibliotecas de sistema mínimas (git/ffmpeg no hacen falta; cv2 headless usa libglib/libgomp)
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 libgomp1 curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# torch/torchvision CPU (NO la rueda CUDA)
RUN pip install torch==2.8.0 torchvision==0.23.0 --index-url https://download.pytorch.org/whl/cpu

# Repo de YOLOv9 en un commit fijo, con verificación del sha256 del tarball
RUN curl -fsSL -o /tmp/y.tar.gz https://github.com/WongKinYiu/yolov9/archive/${YOLOV9_SHA}.tar.gz \
    && echo "${YOLOV9_TAR_SHA256}  /tmp/y.tar.gz" | sha256sum -c - \
    && mkdir /opt/yolov9 && tar xzf /tmp/y.tar.gz -C /opt/yolov9 --strip-components=1 && rm /tmp/y.tar.gz

# Dependencias del repo SIN reinstalar torch/torchvision y con opencv headless
RUN grep -viE '^(torch|torchvision|opencv-python)([<>=~ ]|$)|^#|^$' /opt/yolov9/requirements.txt > /tmp/req.txt \
    && pip install -r /tmp/req.txt \
    && pip install onnx==1.18.0 onnxsim==0.4.36 onnxruntime==1.22.0 opencv-python-headless \
    && rm /tmp/req.txt

# torch>=2.6 usa weights_only=True por defecto; los .pt de YOLOv9 requieren False
RUN sed -i "s/map_location='cpu')/map_location='cpu', weights_only=False)/" /opt/yolov9/models/experimental.py \
    && grep -n "weights_only" /opt/yolov9/models/experimental.py

WORKDIR /opt/yolov9
