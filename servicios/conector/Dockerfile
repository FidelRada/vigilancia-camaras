# Conector (T1.6): usuario no root, sistema de archivos de solo lectura salvo /data (lo fija compose.yaml). Contexto: raiz del repo camaras.
# Solo biblioteca estandar de Python 3.12: no hay dependencias de terceros, luego no hay requirements con hashes que fijar.
FROM python:3.12-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app && mkdir -p /data && chown app /data
COPY comun/ /app/comun/
COPY servicios/conector/conector_condo/ /app/conector_condo/
WORKDIR /app
USER app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TZ=America/La_Paz
CMD ["python", "-m", "conector_condo.app"]
