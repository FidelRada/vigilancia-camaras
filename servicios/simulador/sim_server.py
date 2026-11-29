"""T1.4 y T1.5: simulador de Frigate (instrumento de prueba, perfil core).

* Publica `frigate/events`, `frigate/available` y `frigate/<cam>/status/detect` en el broker con QoS 0 (como Frigate
  real, CG: se verifica en la Fase 5). Todo mensaje inyectado lleva `_origen: "simulador"`, `_t0` (hecho de la verdad de
  terreno) y `_t1` (instante de publicacion).
* API HTTP interna tipo Frigate: GET /api/events?after=, /api/events/<id>/snapshot.jpg, /clip.mp4, DELETE /api/events/<id>.
* API de control (127.0.0.1:25001 solo con el perfil core): /control/reproducir, pausar, reanudar, caida, silencio,
  publicar_crudo, reiniciar, estado.
No es Frigate: no analiza video; el contenido (foto y clip) es sintetico.
"""
import http.server
import json
import os
import socketserver
import sys
import threading
import time
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "comun"))
sys.path.insert(0, "/app/comun")
import escenario  # noqa: E402
import huso  # noqa: E402
from mqtt_min import Cliente  # noqa: E402

ESCENARIOS = os.environ.get("ESCENARIOS", "/app/escenarios")
HOST_MQTT = os.environ.get("MQTT_HOST", "mosquitto")
PUERTO_MQTT = int(os.environ.get("MQTT_PUERTO", "1883"))
CLAVE_MQTT = open(os.environ.get("MQTT_CLAVE", "/run/secrets/mqtt_sim_password")).read().strip()
LATIDO_S = float(os.environ.get("LATIDO_S", "10"))
JPEG = bytes.fromhex(
    "ffd8ffe000104a46494600010100000100010000ffdb004300080606070605080707070909080a0c140d0c0b0b0c1912130f141d1a1f1e1d1a1c1c"
    "20242e2720222c231c1c2837292c30313434341f27393d38323c2e333432ffc0000b080001000101011100ffc4001f0000010501010101010100"
    "000000000000000102030405060708090a0bffc400b5100002010303020403050504040000017d01020300041105122131410613516107227114"
    "328191a1082342b1c11552d1f02433627282090a161718191a25262728292a3435363738393a434445464748494a535455565758595a63646566"
    "6768696a737475767778797a838485868788898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3"
    "d4d5d6d7d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7f8f9faffda0008010100003f00fbfcffd9")
CLIP = b"CLIP-SINTETICO-SIMULADOR\n" * 40   # no es un video: bytes de relleno rotulados

CERROJO = threading.Lock()
EVENTOS = {}          # id -> evento tipo Frigate
BORRADOS = set()
ESTADO = {"borrado_rechazos": 0, "borrado_codigo": 503, "delete_intentos": 0, "clip_bytes": None, "pausado": False, "silencio": False, "publicados": 0, "reproducciones": {}}
CLI = None


def clip_actual():
    """Clip sintetico; /control/clip_tamano lo agranda para PT-RES-09 (clip sobre el limite)."""
    n = ESTADO["clip_bytes"]
    if not n:
        return CLIP
    return (CLIP * (n // len(CLIP) + 1))[:n]


def publica(tema, obj, qos=0, retener=False):
    if not CLI or not CLI.conectado.is_set():
        return False
    try:
        CLI.publicar(tema, obj if isinstance(obj, (bytes, str)) else json.dumps(obj), qos=qos, retener=retener)
        ESTADO["publicados"] += 1
        return True
    except Exception:  # noqa: BLE001
        return False


def latido():
    while True:
        if not ESTADO["silencio"]:
            publica("frigate/available", "online", retener=True)
            publica("frigate/cam1/status/detect", "online", retener=True)
        time.sleep(LATIDO_S)


def reproduce(esc, fecha, prefijo, ejecucion):
    w0 = time.time() + 0.3
    for n, (t, msg) in enumerate(escenario.mensajes(esc, fecha, prefijo)):
        espera = w0 + t - time.time()
        if espera > 0:
            time.sleep(espera)
        while ESTADO["pausado"]:
            time.sleep(0.1)
        a = msg["after"]
        if "id" in a and "camera" in a:      # un mensaje mal formado (escenarios de contrato) no entra a la API
            with CERROJO:
                e = EVENTOS.setdefault(a["id"], {
                    "id": a["id"], "camera": a.get("camera"), "label": a["label"], "start_time": a["start_time"],
                    "end_time": None, "zones": [], "has_snapshot": False, "has_clip": False, "false_positive": False,
                    "data": {"top_score": 0, "type": "object"}})
                e["top_score"] = e["data"]["top_score"] = max(e["data"]["top_score"], a.get("top_score", 0))
                e["zones"] = sorted(set(e["zones"]) | set(a.get("current_zones", [])))
                e["has_snapshot"] = e["has_snapshot"] or a.get("has_snapshot", False)
                e["has_clip"] = e["has_clip"] or a.get("has_clip", False)
                e["end_time"] = a.get("end_time", e["end_time"])
        msg.update({"_origen": "simulador", "_t0": w0 + t, "_msg": "%s:%s:%d" % (esc["id"], ejecucion, n)})
        msg["_t1"] = time.time()
        publica("frigate/events", msg)
    ESTADO["reproducciones"][ejecucion] = "terminada"


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _r(self, codigo, cuerpo, tipo="application/json", extra=None):
        b = cuerpo if isinstance(cuerpo, bytes) else json.dumps(cuerpo).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("X-Origen", "simulador")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/":
            return self._r(200, {"ok": True, "origen": "simulador"})
        if u.path == "/api/events":
            despues = float(q.get("after", ["0"])[0])
            lim = int(q.get("limit", ["1000"])[0])
            with CERROJO:
                lst = sorted((e for e in EVENTOS.values() if e["start_time"] > despues and e["id"] not in BORRADOS),
                             key=lambda e: e["start_time"])[:lim]
            return self._r(200, lst)
        partes = u.path.strip("/").split("/")
        if len(partes) >= 3 and partes[:2] == ["api", "events"]:
            eid = partes[2]
            with CERROJO:
                e = EVENTOS.get(eid)
                borrado = eid in BORRADOS
            if e is None or borrado:
                return self._r(404, {"message": "evento no existe"})
            if len(partes) == 3:
                return self._r(200, e)
            if partes[3] == "snapshot.jpg":
                return self._r(200, JPEG, "image/jpeg") if e["has_snapshot"] else self._r(404, {"message": "sin foto"})
            if partes[3] == "clip.mp4":
                return self._r(200, clip_actual(), "video/mp4") if e["has_clip"] else self._r(404, {"message": "sin clip"})
        if u.path == "/control/estado":
            with CERROJO:
                return self._r(200, {"publicados": ESTADO["publicados"], "eventos": len(EVENTOS), "borrados": len(BORRADOS), "delete_intentos": ESTADO["delete_intentos"],
                                     "borrado_rechazos": ESTADO["borrado_rechazos"], "clip_bytes": ESTADO["clip_bytes"],
                                     "ids_borrados": sorted(BORRADOS),
                                     "pausado": ESTADO["pausado"], "silencio": ESTADO["silencio"],
                                     "mqtt": bool(CLI and CLI.conectado.is_set()), "reproducciones": ESTADO["reproducciones"]})
        self._r(404, {"message": "no existe"})

    def do_DELETE(self):
        partes = urlparse(self.path).path.strip("/").split("/")
        if len(partes) == 3 and partes[:2] == ["api", "events"]:
            with CERROJO:
                ESTADO["delete_intentos"] += 1
                if ESTADO["borrado_rechazos"] != 0:      # /control/borrado_modo: rechaza n DELETE (n < 0: todos) sin borrar
                    if ESTADO["borrado_rechazos"] > 0:
                        ESTADO["borrado_rechazos"] -= 1
                    return self._r(ESTADO["borrado_codigo"], {"success": False, "message": "rechazado por el control de prueba"})
                if partes[2] in EVENTOS and partes[2] not in BORRADOS:
                    BORRADOS.add(partes[2])
                    return self._r(200, {"success": True, "message": "Event %s deleted" % partes[2]})
            return self._r(404, {"success": False, "message": "evento no existe"})
        self._r(404, {"message": "no existe"})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            c = json.loads(self.rfile.read(n)) if n else {}
        except ValueError:
            return self._r(400, {"message": "json invalido"})
        p = urlparse(self.path).path
        if p == "/control/reproducir":
            nombre = c["escenario"]
            ruta = os.path.join(ESCENARIOS, nombre + ".json")
            if not os.path.isfile(ruta):
                return self._r(404, {"message": "escenario desconocido"})
            with open(ruta, encoding="utf-8") as f:
                esc = json.load(f)
            fecha = c.get("fecha") or huso.epoch_a_local(time.time()).strftime("%Y-%m-%d")
            ej = "%s-%d" % (nombre, int(time.time() * 1000))
            ESTADO["reproducciones"][ej] = "en curso"
            threading.Thread(target=reproduce, args=(esc, fecha, c.get("prefijo", nombre.lower().replace("-", "") + "-"), ej),
                             daemon=True).start()
            return self._r(200, {"ejecucion": ej, "duracion_s": esc["eventos"][-1]["t"], "origen": "simulador"})
        if p == "/control/pausar":
            ESTADO["pausado"] = True
        elif p == "/control/reanudar":
            ESTADO["pausado"] = False
        elif p == "/control/caida":     # simula la caida de Frigate: available y estado de camara 'offline'
            publica("frigate/available", "offline", retener=True)
            publica("frigate/cam1/status/detect", "offline", retener=True)
            ESTADO["silencio"] = True
        elif p == "/control/borrado_modo":   # {"rechazos": n (-1 = siempre, 0 = normal), "codigo": 500|503}
            codigo = int(c.get("codigo", 503))
            if codigo not in (500, 502, 503, 504):
                return self._r(400, {"message": "codigo debe ser 5xx"})
            ESTADO["borrado_rechazos"], ESTADO["borrado_codigo"] = int(c.get("rechazos", 0)), codigo
        elif p == "/control/clip_tamano":    # {"bytes": n} (0 o ausente = clip de fabrica); tope 64 MiB
            n = int(c.get("bytes", 0))
            if n < 0 or n > 64 * 1024 * 1024:
                return self._r(400, {"message": "bytes fuera de rango (0 a 67108864)"})
            ESTADO["clip_bytes"] = n or None
        elif p == "/control/silencio":  # deja de publicar available (sin mensaje de caida)
            ESTADO["silencio"] = bool(c.get("on", True))
        elif p == "/control/publicar_crudo":
            ok = publica(c["tema"], c["payload"], qos=int(c.get("qos", 0)), retener=bool(c.get("retener", False)))
            return self._r(200 if ok else 503, {"publicado": ok})
        elif p == "/control/reiniciar":
            with CERROJO:
                EVENTOS.clear()
                BORRADOS.clear()
            ESTADO.update(borrado_rechazos=0, borrado_codigo=503, delete_intentos=0, clip_bytes=None)
            ESTADO["silencio"] = False
            ESTADO["pausado"] = False
        else:
            return self._r(404, {"message": "no existe"})
        self._r(200, {"ok": True})

    def log_message(self, *a):
        pass


class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


if __name__ == "__main__":
    # MQTT_USUARIO: en el MVP distribuido la ACL solo deja escribir en frigate/# al usuario `frigate` (pruebas/distribuido/corte_enlace.sh lo usa).
    CLI = Cliente(HOST_MQTT, PUERTO_MQTT, "frigate-sim", os.environ.get("MQTT_USUARIO", "frigate_sim"), CLAVE_MQTT, keepalive=30)
    threading.Thread(target=CLI.correr_siempre, daemon=True).start()
    threading.Thread(target=latido, daemon=True).start()
    S(("0.0.0.0", int(os.environ.get("PUERTO", "5001"))), H).serve_forever()
