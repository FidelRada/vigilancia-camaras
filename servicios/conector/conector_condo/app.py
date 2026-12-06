"""Servicio `conector`: consume frigate/events por MQTT (QoS 1, sesion persistente, client_id fijo), evalua las reglas,
entrega a Odoo y vigila a Frigate. Salud y estado en HTTP interno (puerto 8000, no publicado)."""
import http.server
import json
import os
import shutil
import socketserver
import threading
import time

from . import almacen, alertas as al, borrados, clip_api, config, copia, entrega, ingesta, motor, reconcilia, reloj
from .ingesta import registra

import sys  # noqa: E402
sys.path.insert(0, "/app/comun")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "comun"))
from mqtt_min import Cliente  # noqa: E402


def lee_secreto(ruta):
    with open(ruta, encoding="utf-8") as f:
        return f.read().strip()


class Servicio:
    def __init__(self):
        self.cfg = config.carga(os.environ.get("REGLAS", "/config/reglas.yaml"), os.environ.get("PRUEBA", "/config/prueba.yaml"))
        self.db = almacen.Almacen(os.environ.get("DB", "/data/conector.db"))
        self.alertas = al.Alertas(self.db, os.environ.get("ALERTAS", "/data/alertas.json"))
        self.reloj = reloj.Reloj()
        previo = self.db.meta("reloj")
        if previo:                                  # la hora de la fuente sigue corriendo mientras el conector estuvo apagado
            self.reloj.ancla(previo[0] + (time.time() - previo[1]))
        self.motor = motor.Motor(self.db, self.cfg, registra)
        self.frigate = os.environ.get("FRIGATE_URL", "http://frigate-sim:5001")
        self.entrega = entrega.Entregador(self.db, self.cfg, self.alertas, os.environ.get("ODOO_URL", "http://odoo-stub:8069"),
                                          self.frigate, lee_secreto(os.environ.get("CLAVE_BOT", "/run/secrets/odoo_bot_api_key")),
                                          os.environ.get("ODOO_DB", "condo"))
        self.borrador = borrados.Borrador(self.db, self.cfg, self.alertas, os.environ.get("ODOO_URL", "http://odoo-stub:8069"),
                                          self.frigate, self.entrega.clave, os.environ.get("ODOO_DB", "condo"))
        try:                                        # T3.3: sin secreto el endpoint de clip responde 401 a todo (falla cerrado)
            token_clip = lee_secreto(os.environ.get("TOKEN_CLIP", "/run/secrets/token_clip_servicio"))
        except OSError:
            token_clip = ""
            registra("token_clip_ausente")
        self.clip_api = clip_api.ClipApi(token_clip, self.frigate, int(float(self.cfg.get("entrega", {}).get("clip_max_mb", 25)) * 1024 * 1024))
        self.copiador = copia.Copiador(self.db, self.cfg, self.alertas, os.environ.get("ODOO_URL", "http://odoo-stub:8069"),
                                       self.frigate, self.entrega.clave, os.environ.get("ODOO_DB", "condo"))
        self.available = {"valor": None, "ts": time.time(), "camaras": {}}
        self.inicio = time.time()
        self.mqtt = Cliente(os.environ.get("MQTT_HOST", "mosquitto"), int(os.environ.get("MQTT_PUERTO", "1883")),
                            "condo-conector", "conector", lee_secreto(os.environ.get("MQTT_CLAVE", "/run/secrets/mqtt_conector_password")),
                            sesion_persistente=True, keepalive=30, al_mensaje=self.al_mensaje,
                            al_conectar=self.al_conectar, al_desconectar=self.al_desconectar)
        self.mqtt.suscribir("frigate/events", 1)
        self.mqtt.suscribir("frigate/available", 1)
        self.mqtt.suscribir("frigate/stats", 1)     # latido de Frigate real: available solo se publica (retenido) al conectar
        self.mqtt.suscribir("frigate/+/status/+", 1)
        self.reconciliar = threading.Event()
        self.reconciliar.set()

    # ---- MQTT ----
    def al_conectar(self, c):
        registra("mqtt_conectado", sesion_previa=c.sesion_previa)
        self.alertas.resuelve("mqtt_caido")
        self.reconciliar.set()

    def al_desconectar(self, c, e):
        registra("mqtt_desconectado", error=repr(e)[:120])

    def al_mensaje(self, tema, payload, qos, retenido, dup):
        if tema == "frigate/events":
            ingesta.ingiere(self.db, self.motor, self.reloj, tema, payload, registra)
            return
        if tema == "frigate/stats":
            # Frigate 0.18.2 publica `available` UNA vez (retenido) y despues solo `stats` periodico: cuenta como prueba de vida.
            self.available["ts"] = time.time()
            return
        valor = payload.decode(errors="replace").strip()
        if tema == "frigate/available":
            self.available.update(valor=valor, ts=time.time())
        else:
            self.available["camaras"][tema] = {"valor": valor, "ts": time.time()}

    # ---- hilos ----
    def pulso(self):
        while True:
            try:
                self.motor.tick(self.reloj.ahora())
            except Exception as e:  # noqa: BLE001
                registra("error_pulso", error=repr(e)[:200])
            time.sleep(1)

    def vigilancia(self):
        cfg, ultimo_fallidos, ultima_rec = self.cfg, 0, 0.0
        silencio = float(cfg.get("silencio_available_s", 120))
        while True:
            try:
                ahora = time.time()
                if self.available["valor"] == "offline":
                    self.alertas.emitir("frigate_offline", "frigate/available = offline")
                elif ahora - self.available["ts"] > silencio:
                    self.alertas.emitir("silencio_available", "sin frigate/available desde hace %.0f s (limite %.0f s)" % (
                        ahora - self.available["ts"], silencio))
                else:
                    self.alertas.resuelve("silencio_available")
                    self.alertas.resuelve("frigate_offline")
                for tema, c in self.available["camaras"].items():
                    if c["valor"] == "offline":
                        self.alertas.emitir("camara_caida", "%s = offline" % tema)
                f = self.db.tam_fallidos()
                if f > ultimo_fallidos or (f and ahora - ultima_rec > 300):
                    self.alertas.emitir("fallidos_no_vacia", "cola de fallidos: %d" % f)
                if f == 0:
                    self.alertas.resuelve("fallidos_no_vacia")
                ultimo_fallidos = f
                libre = shutil.disk_usage(os.path.dirname(self.db.ruta)).free // (1024 * 1024)
                if libre < float(cfg.get("disco_minimo_mb", 200)):
                    self.alertas.emitir("disco", "quedan %d MiB libres en /data" % libre)
                if self.reconciliar.is_set() or ahora - ultima_rec > float(cfg.get("reconciliacion_min", 5)) * 60:
                    self.reconciliar.clear()
                    try:
                        reconcilia.reconcilia(self.db, self.motor, self.frigate)
                        self.alertas.resuelve("reconciliacion_fallida")
                    except Exception as e:  # noqa: BLE001
                        self.alertas.emitir("reconciliacion_fallida", repr(e)[:160], "media")
                        self.reconciliar.set()
                    ultima_rec = ahora
            except Exception as e:  # noqa: BLE001
                registra("error_vigilancia", error=repr(e)[:200])
            time.sleep(3)

    def estado(self):
        c = self.db.con
        return {
            "cola": self.db.tam_cola(), "fallidos": self.db.tam_fallidos(), "detenida": self.db.meta("cola_detenida"),
            "objetos_activos": c.execute("SELECT COUNT(*) n FROM objetos").fetchone()["n"],
            "rechazados": self.db.contador("rechazados"), "suprimidos": self.db.contador("suprimidos"),
            "entregados": self.db.contador("entregados"), "reintentos": self.db.contador("reintentos"),
            "mensajes": self.db.contador("mensajes"), "incidencias_emitidas": self.db.contador("incidencias_emitidas"),
            "reconciliados": self.db.contador("reconciliados"), "reconciliados_cierre": self.db.contador("reconciliados_cierre"),
            "duplicados_tratados_como_exito": self.db.contador("duplicados_tratados_como_exito"),
            "mqtt": self.mqtt.conectado.is_set(), "sesion_previa": self.mqtt.sesion_previa, "alertas_activas": self.alertas.activas(),
            "available": self.available["valor"], "inicio": self.inicio,
            "borrados": {"ordenes_abiertas": c.execute("SELECT COUNT(*) n FROM borrado_orden").fetchone()["n"],
                         "ejecutados": self.db.contador("borrados_ejecutada"), "ya_inexistentes": self.db.contador("borrados_ya_inexistente"),
                         "reintentos": self.db.contador("borrados_reintentos"), "fallidos": self.db.contador("borrados_fallidos"),
                         "ordenes_cerradas": self.db.contador("ordenes_cerradas")},
            "accesos": {"emitidos": self.db.contador("accesos_emitidos"), "repetidos": self.db.contador("accesos_repetidos"),
                        "cancelados": self.db.contador("accesos_cancelados"), "fuera_de_ventana": self.db.contador("accesos_fuera_de_ventana"),
                        "ambiguos": self.db.contador("accesos_ambiguos")},
            "copias": {"enviadas": self.db.contador("copias_enviadas"), "reintentos": self.db.contador("copias_reintentos"),
                       "rechazadas": self.db.contador("copias_rechazadas"), "recortadas": self.db.contador("copias_recortadas"),
                       "ya_en_odoo": self.db.contador("copias_ya_en_odoo")},
        }

    def latencia_csv(self):
        filas = self.db.con.execute("SELECT * FROM entregas ORDER BY rowid").fetchall()
        sal = ["clave,t0,t1,t2,t3,t4,t5,origen"]
        for r in filas:
            sal.append(",".join("" if r[k] is None else str(r[k]) for k in ("clave", "t0", "t1", "t2", "t3", "t4", "t5", "origen")))
        return "\n".join(sal) + "\n"


TIMEOUT_SOCKET_S = 10        # R-5: espera maxima por operacion de lectura/escritura de una conexion (sin bytes = se cierra)
MAX_CONEXIONES = 64          # R-5: conexiones simultaneas; las que sobran se cierran de inmediato (evita agotar hilos y descriptores)


def crea_servidor(svc, puerto, host="0.0.0.0", timeout_socket=TIMEOUT_SOCKET_S, max_conexiones=MAX_CONEXIONES):
    class H(http.server.BaseHTTPRequestHandler):
        timeout = timeout_socket       # StreamRequestHandler lo aplica al socket: una conexion ociosa o a medias expira

        def _clip(self, metodo):
            codigo, cab, cuerpo = svc.clip_api.maneja(metodo, self.path, dict(self.headers))
            self.send_response(codigo)
            for k, v in cab.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            if metodo != "HEAD":
                self.wfile.write(cuerpo)

        def do_GET(self):
            if clip_api.es_clip(self.path):
                return self._clip("GET")
            if self.path == "/":
                cuerpo, tipo = b"ok", "text/plain"
            elif self.path == "/estado":
                cuerpo, tipo = json.dumps(svc.estado()).encode(), "application/json"
            elif self.path == "/latencia.csv":
                cuerpo, tipo = svc.latencia_csv().encode(), "text/csv"
            else:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)

        def _otro(self):
            if clip_api.es_clip(self.path):
                return self._clip(self.command)
            self.send_response(501)
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_HEAD = _otro

        def log_message(self, *a):
            pass

    class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
        daemon_threads = True
        allow_reuse_address = True
        plazas = threading.BoundedSemaphore(max_conexiones)

        def process_request(self, request, client_address):
            if not self.plazas.acquire(blocking=False):      # tope alcanzado: se cierra sin atender (no se crea otro hilo)
                self.shutdown_request(request)
                return
            super().process_request(request, client_address)

        def process_request_thread(self, request, client_address):
            try:
                super().process_request_thread(request, client_address)
            finally:
                self.plazas.release()

    return S((host, puerto), H)


def servidor_http(svc, puerto):
    # D3: BIND_HOST liga el servidor a la IP de la red interna (en el MVP distribuido el conector tambien esta en la red de enlace, solo para
    # SALIR hacia la oficina; si escuchara en 0.0.0.0, cualquier contenedor de esa red vería el 8000 sin TLS). Sin BIND_HOST: 0.0.0.0 como antes.
    crea_servidor(svc, puerto, host=os.environ.get("BIND_HOST", "0.0.0.0")).serve_forever()


def main():
    svc = Servicio()
    registra("arranque", reglas=[r["codigo"] for r in svc.cfg["reglas"]], prueba=bool(svc.cfg.get("_prueba")),
             cola=svc.db.tam_cola(), objetos=svc.db.con.execute("SELECT COUNT(*) n FROM objetos").fetchone()["n"])
    for fn in (svc.pulso, svc.vigilancia):
        threading.Thread(target=fn, daemon=True).start()
    svc.entrega.start()
    svc.borrador.start()
    svc.copiador.start()
    threading.Thread(target=svc.mqtt.correr_siempre, daemon=True).start()
    servidor_http(svc, int(os.environ.get("PUERTO", "8000")))


if __name__ == "__main__":
    main()
