"""T1.13 y T1.15: entrega a Odoo (JSON-2). Cola SQLite FIFO: un registro se borra solo tras un 2xx.

* red o 5xx: reintento con retroceso exponencial y tope; superado el tope pasa a `fallidos` y alerta.
  Excepcion (D3): la red caida, el timeout y los 502/504 del proxy (oficina inaccesible) no agotan el tope: el evento espera en la cola.
* 4xx de negocio: a `fallidos` sin reintento y con alerta. 401/403: se DETIENE la cola sin consumirla y se alerta.
* 409 'clave_idempotencia_unica' (violacion de la unicidad (frigate_id, regla), p. ej. tras un 5xx con commit): se trata como
  exito y se reenvia como actualizacion (H2).
Marcas de tiempo: t3 = justo antes de enviar; t4 y t5 (creacion y aviso en Odoo) si la respuesta las trae.
"""
import base64
import json
import os
import ssl
import threading
import time
import urllib.error
import urllib.request

from .ingesta import registra


class Entregador(threading.Thread):
    def __init__(self, db, cfg, alertas, odoo_url, frigate_url, clave, bd):
        super().__init__(daemon=True, name="entrega")
        e = cfg.get("entrega", {})
        self.base, self.maximo, self.tope = float(e.get("backoff_base_s", 2)), float(e.get("backoff_max_s", 30)), int(e.get("tope_reintentos", 12))
        self.clip_max = int(e.get("clip_max_mb", 25)) * 1024 * 1024
        self.foto_max = int(float(e.get("foto_max_mb", 5)) * 1024 * 1024)   # igual al parametro condo.foto_max_mb de Odoo (H12)
        self.db, self.alertas = db, alertas
        self.odoo, self.frigate, self.clave, self.bd = odoo_url.rstrip("/"), frigate_url.rstrip("/"), clave, bd
        self.ctx = ssl.create_default_context(cafile=os.environ.get("ODOO_CA") or None)
        self._parar = threading.Event()

    def parar(self):
        self._parar.set()

    # ---- HTTP ----
    def _post(self, modelo, metodo, vals):
        cuerpo = json.dumps({"vals": vals}).encode()
        r = urllib.request.Request("%s/json/2/%s/%s" % (self.odoo, modelo, metodo), data=cuerpo, method="POST", headers={
            "Content-Type": "application/json; charset=utf-8", "Authorization": "bearer " + self.clave,
            "X-Odoo-Database": self.bd})
        try:
            with urllib.request.urlopen(r, timeout=20, context=self.ctx if self.odoo.startswith("https") else None) as x:
                return x.status, json.loads(x.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"{}")
            except ValueError:
                return e.code, {}

    def _foto(self, frigate_id):
        """None si la foto no existe (404); lanza si hay error de red."""
        try:
            with urllib.request.urlopen("%s/api/events/%s/snapshot.jpg" % (self.frigate, frigate_id), timeout=5) as x:
                return base64.b64encode(x.read()).decode()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise

    # ---- bucle ----
    def run(self):
        while not self._parar.is_set():
            try:
                if not self._paso():
                    self._parar.wait(0.2)
            except Exception as e:  # noqa: BLE001 - el hilo no debe morir
                registra("error_entrega", error=repr(e)[:200])
                self._parar.wait(1)

    def _paso(self):
        if self.db.meta("cola_detenida"):
            return False
        fila = self.db.cabeza()
        if fila is None:
            return self._actividad()
        espera = fila["proximo"] - time.time()
        if espera > 0:
            self._parar.wait(min(espera, 0.5))
            return True
        vals = json.loads(fila["cuerpo"])
        try:
            if fila["foto_de"]:
                foto = self._foto(fila["foto_de"])
                if foto is not None:
                    if len(foto) * 3 // 4 > self.foto_max:
                        self.alertas.emitir("foto_excede_limite", "la foto de %s excede %d bytes y no se envia (aviso sin foto)" % (
                            fila["foto_de"], self.foto_max))
                        foto = None
                    vals["foto"] = foto
                    vals["tiene_foto"] = foto is not None
                else:
                    vals["tiene_foto"] = False
            t3 = time.time()
            codigo, resp = self._post(fila["modelo"], fila["metodo"], vals)
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            self._reintento(fila, "red:%s" % type(e).__name__)
            return True
        if 200 <= codigo < 300:
            self._exito(fila, t3, resp)
        elif codigo == 409 and "clave_idempotencia_unica" in json.dumps(resp):
            self.db.contar("duplicados_tratados_como_exito")
            registra("duplicado_como_exito", clave=fila["clave"])
            if not vals.get("actualizar"):
                v2 = dict(vals, actualizar=True)
                v2.pop("foto", None)
                self.db.encola(fila["modelo"], fila["metodo"], "actualizacion_tras_duplicado", fila["clave"], v2,
                               foto_de=fila["foto_de"], t=(fila["t0"], fila["t1"], fila["t2"]))
            self.db.con.execute("DELETE FROM cola WHERE seq=?", (fila["seq"],))
        elif codigo in (401, 403):
            self.db.pon_meta("cola_detenida", {"codigo": codigo, "desde": time.time()})
            self.alertas.emitir("auth_odoo_%d" % codigo, "Odoo respondio %d: cola detenida sin consumirse (%d en cola)" % (
                codigo, self.db.tam_cola()), "critica")
        elif 400 <= codigo < 500:
            self._a_fallidos(fila, "http_%d" % codigo, codigo)
        else:
            self._reintento(fila, "http_%d" % codigo)
        return True

    def _exito(self, fila, t3, resp):
        with self.db.tx() as con:
            con.execute("DELETE FROM cola WHERE seq=?", (fila["seq"],))
            if fila["tipo"] == "creacion":
                con.execute("INSERT INTO entregas(clave,tipo,t0,t1,t2,t3,t4,t5,origen) VALUES(?,?,?,?,?,?,?,?,?)",
                            (fila["clave"], fila["tipo"], fila["t0"], fila["t1"], fila["t2"], t3, resp.get("t4"), resp.get("t5"),
                             os.environ.get("ORIGEN", "real")))
        self.db.contar("entregados")
        self.alertas.resuelve("odoo_inaccesible")

    def _reintento(self, fila, motivo):
        n = fila["intentos"] + 1
        # D3: la oficina inaccesible (red caida, proxy sin respuesta, 502/504 del proxy porque Odoo esta caido) NO es un fallo del mensaje: no se
        # agota el tope y el evento sigue en cola (retroceso acotado a `backoff_max_s`) hasta que la oficina vuelva. Un 5xx del propio Odoo
        # (500/503...) sigue contando: es el caso del mensaje que Odoo no logra procesar (T1.13).
        infraestructura = motivo.startswith("red") or motivo in ("http_502", "http_504")
        if n >= self.tope and not infraestructura:
            self._a_fallidos(fila, "tope_reintentos(%s)" % motivo, 0, n)
            return
        if infraestructura and n >= 3:
            self.alertas.emitir("odoo_inaccesible", "Odoo no responde (%s) tras %d intentos; %d en cola" % (motivo, n, self.db.tam_cola()))
        pausa = min(self.base * 2 ** (n - 1), self.maximo)
        self.db.con.execute("UPDATE cola SET intentos=?, proximo=? WHERE seq=?", (n, time.time() + pausa, fila["seq"]))
        self.db.contar("reintentos")
        registra("reintento", clave=fila["clave"], intento=n, motivo=motivo, pausa_s=pausa)

    def _a_fallidos(self, fila, motivo, codigo, intentos=None):
        with self.db.tx() as con:
            con.execute("INSERT INTO fallidos(seq,modelo,metodo,tipo,clave,cuerpo,motivo,codigo,intentos,fallido_en,foto_de) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        (fila["seq"], fila["modelo"], fila["metodo"], fila["tipo"], fila["clave"], fila["cuerpo"], motivo, codigo,
                         intentos if intentos is not None else fila["intentos"], time.time(), fila["foto_de"]))
            con.execute("DELETE FROM cola WHERE seq=?", (fila["seq"],))
        self.db.contar("fallidos_total")
        self.alertas.emitir("fallidos_no_vacia", "cola de fallidos: %d (ultimo: %s, %s)" % (self.db.tam_fallidos(), fila["clave"], motivo))
        registra("a_fallidos", clave=fila["clave"], motivo=motivo)

    def _actividad(self):
        """Alertas pendientes: condo.alerta.recibir_alerta crea la mail.activity del administrador tecnico. Solo cuando Odoo
        responde; mejor esfuerzo (20 intentos)."""
        f = self.db.con.execute("SELECT * FROM actividades WHERE proximo<=? ORDER BY seq LIMIT 1", (time.time(),)).fetchone()
        if f is None:
            return False
        try:
            codigo, _ = self._post("condo.alerta", "recibir_alerta", json.loads(f["cuerpo"]))
        except (urllib.error.URLError, OSError, TimeoutError):
            codigo = 0
        if 200 <= codigo < 300 or f["intentos"] >= 20:
            self.db.con.execute("DELETE FROM actividades WHERE seq=?", (f["seq"],))
            if 200 <= codigo < 300:
                self.db.contar("actividades_enviadas")
        else:
            self.db.con.execute("UPDATE actividades SET intentos=intentos+1, proximo=? WHERE seq=?", (time.time() + 15, f["seq"]))
        return True
