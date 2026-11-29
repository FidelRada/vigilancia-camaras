"""T3.3 (lado conector): `GET /clip/<frigate_id>`, el unico endpoint del conector con autenticacion.

Lo usa Odoo (no el navegador) para transmitir al revisor el clip de una incidencia aun no confirmada, sin guardarlo.
* Token de servicio de SOLO LECTURA Odoo -> conector (`/run/secrets/token_clip_servicio`), cabecera `Authorization: Bearer`.
  Se compara en tiempo constante (hash SHA-256 de ambos lados: tampoco filtra la longitud). Secreto vacio = todo 401 (falla cerrado).
  El token jamas va por query string, ni en el registro, ni en las respuestas.
* Solo `GET`. Con token valido, cualquier otro metodo da 405 y nunca llega al origen. El conector solo pide al origen
  `GET /api/events/<id>/clip.mp4`: no existe ruta que llame a `DELETE` ni a `/control/*` (R3 del plan: SSRF).
* `frigate_id` con lista blanca estricta (`fullmatch`; `$` aceptaria un salto de linea final), sin `..`, sin porcentajes, sin barras,
  sin query. Odoo lo toma del registro, no de la URL del usuario, pero el conector no se fia.
* Sin redirecciones: un origen que redirige no puede llevar la peticion a otra ruta.
* Tope de tamano (`clip_max_mb`, el mismo de la copia): 413 sin servir; no se lee mas de `max_bytes + 1`.
* Plazo TOTAL por transmision (no por operacion de socket) y a lo sumo `concurrentes` (2) transmisiones a la vez: la tercera da 503 (H1).
* `Content-Type: video/mp4` fijo (el del origen se ignora), `Cache-Control: no-store`, `nosniff`. No se atiende `Range`:
  se devuelve el clip completo acotado (limite declarado).
Limite: el clip del simulador no es un MP4 reproducible (bytes sinteticos); el criterio es bytes exactos, no reproduccion visual.
"""
import hashlib
import hmac
import http.client
import re
import socket
import threading
import time
import urllib.error
import urllib.request

from .ingesta import registra

ID_CLIP = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
RUTA_CLIP = re.compile(r"/clip/([^/]*)")
CABECERAS = {"Content-Type": "video/mp4", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


class _SinRedireccion(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class _Plazo:
    """Plazo TOTAL (reloj de pared) de una transmision. `timeout` de urllib vale por operacion de socket: un origen que gotea 1 byte
    cada pocos segundos lo burla para siempre (H1 del auditor adversarial). Un temporizador corta (shutdown) los sockets abiertos al vencer."""
    def __init__(self, total):
        self.total = float(total)
        self.fin = time.monotonic() + self.total
        self.vencido = False
        self._socks = []
        self._t = threading.Timer(self.total, self._corta)
        self._t.daemon = True
        self._t.start()

    def registra(self, s):
        self._socks.append(s)
        if self.vencido:
            self._corta()

    def _corta(self):
        self.vencido = True
        for s in self._socks:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def cancela(self):
        self._t.cancel()

    def expirado(self):
        return self.vencido or time.monotonic() >= self.fin


def _conexion(base, plazo):
    class C(base):
        def connect(self):
            super().connect()
            plazo.registra(self.sock)
    return C


def _manejadores(plazo):
    CH, CS = _conexion(http.client.HTTPConnection, plazo), _conexion(http.client.HTTPSConnection, plazo)

    class H(urllib.request.HTTPHandler):
        def http_open(self, req):
            return self.do_open(CH, req)

    class S(urllib.request.HTTPSHandler):
        def https_open(self, req):
            return self.do_open(CS, req, context=self._context)
    return H(), S()


def abre_con_plazo(url, total, max_bytes, cabeceras=None):
    """GET sin redirecciones con plazo TOTAL de `total` s (conexion, cabeceras y cuerpo). Devuelve (codigo, bytes) con a lo sumo
    `max_bytes + 1` bytes (el byte de mas indica que excede el limite). Al vencer el plazo lanza TimeoutError."""
    plazo = _Plazo(total)
    try:
        op = urllib.request.build_opener(_SinRedireccion, *_manejadores(plazo))
        try:
            with op.open(urllib.request.Request(url, method="GET", headers=cabeceras or {}), timeout=plazo.total) as x:
                trozos, n = [], 0
                while n <= max_bytes:
                    b = x.read1(min(65536, max_bytes + 1 - n))
                    if not b:
                        break
                    trozos.append(b)
                    n += len(b)
                datos = b"".join(trozos)
                largo = x.headers.get("Content-Length")
                completo = n > max_bytes or (largo is not None and largo.isdigit() and len(datos) == int(largo)) or \
                    (largo is None and not plazo.vencido)
                if plazo.vencido and not completo:
                    raise TimeoutError("plazo total agotado")
                if not completo and largo is not None and largo.isdigit() and len(datos) < int(largo):
                    raise OSError("respuesta incompleta del origen")
                return x.status, datos
        except urllib.error.HTTPError as e:
            return e.code, b""
        except http.client.HTTPException as e:
            raise OSError("respuesta HTTP invalida: %s" % type(e).__name__) from e
        except OSError:
            if plazo.vencido:
                raise TimeoutError("plazo total agotado") from None
            raise
    finally:
        plazo.cancela()


def _abre_origen(url, timeout, max_bytes):
    """GET acotado, con plazo total `timeout`. Devuelve (codigo, bytes). `codigo` 413 si excede el tope; 302/etc. se devuelven tal cual (no se siguen)."""
    codigo, datos = abre_con_plazo(url, timeout, max_bytes)
    return (413, b"") if len(datos) > max_bytes else (codigo, datos)


def es_clip(ruta):
    return ruta == "/clip" or ruta.startswith("/clip/") or ruta.startswith("/clip?")


class ClipApi:
    def __init__(self, token, frigate_url, max_bytes, timeout=10, abre=None, concurrentes=2):
        self._huella = hashlib.sha256((token or "").encode()).digest() if token else None
        self.frigate = frigate_url.rstrip("/")
        self.max_bytes, self.timeout = int(max_bytes), float(timeout)
        self._abre = abre or _abre_origen
        self._plazas = threading.BoundedSemaphore(max(1, int(concurrentes)))     # transmisiones simultaneas al origen (H1)

    # ---- auth ----
    def _autoriza(self, cabeceras):
        if self._huella is None:
            return False
        v = {k.lower(): x for k, x in (cabeceras or {}).items()}.get("authorization", "")
        partes = v.split(" ", 1)
        if len(partes) != 2 or partes[0].lower() != "bearer" or not partes[1].strip():
            return False
        return hmac.compare_digest(hashlib.sha256(partes[1].strip().encode("utf-8", "replace")).digest(), self._huella)

    @staticmethod
    def _resp(codigo, mensaje="", extra=None):
        cab = {"Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
        cab.update(extra or {})
        return codigo, cab, mensaje.encode()

    # ---- punto de entrada ----
    def maneja(self, metodo, ruta, cabeceras):
        """Devuelve (codigo, cabeceras, cuerpo). El orden es: autenticacion -> metodo -> ruta/id -> origen."""
        if not self._autoriza(cabeceras):
            registra("clip_rechazado", codigo=401)
            return self._resp(401, "no autorizado", {"WWW-Authenticate": "Bearer"})
        if metodo != "GET":
            registra("clip_rechazado", codigo=405, metodo=str(metodo)[:10])
            return self._resp(405, "solo GET", {"Allow": "GET"})
        m = RUTA_CLIP.fullmatch(ruta or "")
        if not m or not ID_CLIP.fullmatch(m.group(1)) or ".." in m.group(1):
            registra("clip_rechazado", codigo=400)
            return self._resp(400, "identificador no valido")
        fid = m.group(1)
        if not self._plazas.acquire(blocking=False):
            registra("clip_rechazado", codigo=503, id=fid)
            return self._resp(503, "ocupado: demasiadas transmisiones de clip a la vez", {"Retry-After": "5"})
        try:
            codigo, datos = self._abre("%s/api/events/%s/clip.mp4" % (self.frigate, fid), self.timeout, self.max_bytes)
        except (urllib.error.URLError, OSError, TimeoutError, ValueError):
            registra("clip_rechazado", codigo=502, id=fid)
            return self._resp(502, "origen no disponible")
        finally:
            self._plazas.release()
        if codigo == 413:
            registra("clip_rechazado", codigo=413, id=fid, max_bytes=self.max_bytes)
            return self._resp(413, "el clip excede el limite (%d bytes)" % self.max_bytes)
        if codigo == 404:
            return self._resp(404, "sin clip")
        if codigo != 200:
            registra("clip_rechazado", codigo=502, id=fid, origen=codigo)
            return self._resp(502, "origen no disponible")
        registra("clip_servido", id=fid, bytes=len(datos))
        return 200, dict(CABECERAS), datos
