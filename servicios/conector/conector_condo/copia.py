"""T3.4 (lado conector): copia del clip a Odoo cuando el revisor confirma una incidencia.

Flujo: `condo.incidencia.listar_confirmadas_sin_copia` -> descarga acotada del clip en la API interna del origen (simulador o
Frigate) -> `condo.incidencia.recibir_clip(vals)` con `sha256` y tamano. El conector NO borra el original: lo borra la orden
(`motivo = confirmada`) que Odoo crea en la MISMA transaccion en que guarda el clip (D1 del plan), y la ejecuta `borrados.py`.
Asi el original nunca desaparece antes de que Odoo lo tenga, y un kill -9 en cualquier punto solo repite pasos idempotentes:
* tras descargar y antes de enviar: el estado sigue `pendiente` en SQLite y se repite;
* tras enviar y antes de anotarlo: se reenvia y Odoo contesta 400 (ya tiene clip) -> se cierra sin duplicar.
Limite de tamano (`entrega.clip_max_mb`, el mismo del endpoint de clip; PT-RES-09): por defecto se RECHAZA con aviso y no se reintenta
(Odoo ni se entera: no cae). Con `copia.sobre_limite: recortar` se envia el principio del clip con `recortado=true` y aviso: un MP4
recortado por bytes puede no ser reproducible (limite declarado; con el simulador solo hay bytes sinteticos).
`frigate_id` viene de Odoo pero se valida con lista blanca antes de armar la URL (SSRF hacia /control/*).
Memoria: el clip se lee entero (<= tope) y viaja en base64 dentro del JSON (~1,33x): con 25 MB son unos 33 MB por envio (limite declarado).
"""
import base64
import hashlib
import json
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.request

from .clip_api import abre_con_plazo
from .ingesta import registra

ID_FRIGATE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
SOBRE_LIMITE = ("rechazar", "recortar")


def id_valido(x):
    return isinstance(x, str) and bool(ID_FRIGATE.fullmatch(x)) and ".." not in x


def _entero(x):
    return isinstance(x, int) and not isinstance(x, bool) and x > 0


class Copiador(threading.Thread):
    def __init__(self, db, cfg, alertas, odoo_url, frigate_url, clave, bd, post=None, get=None):
        super().__init__(daemon=True, name="copia")
        c = cfg.get("copia", {}) or {}
        self.sondeo = float(c.get("sondeo_s", 5))
        self.base, self.maximo = float(c.get("backoff_base_s", 2)), float(c.get("backoff_max_s", 60))
        self.tope = int(c.get("tope_reintentos", 6))
        self.alerta_desde = int(c.get("alerta_desde", 3))
        self.timeout = float(c.get("timeout_s", 60))
        self.sobre_limite = c.get("sobre_limite", "rechazar") if c.get("sobre_limite", "rechazar") in SOBRE_LIMITE else "rechazar"
        self.max_bytes = int(float((cfg.get("entrega", {}) or {}).get("clip_max_mb", 25)) * 1024 * 1024)
        self.db, self.alertas = db, alertas
        self.odoo, self.frigate, self.clave, self.bd = odoo_url.rstrip("/"), frigate_url.rstrip("/"), clave, bd
        self.ctx = ssl.create_default_context(cafile=os.environ.get("ODOO_CA") or None) if self.odoo.startswith("https") else None
        self._post_f = post or self._post          # inyectables para las pruebas
        self._get_f = get or self._descarga
        self._parar = threading.Event()
        self._ultimo_sondeo = 0.0
        self.db.con.execute("CREATE TABLE IF NOT EXISTS copia_estado(incidencia_id INTEGER PRIMARY KEY, frigate_id TEXT NOT NULL, "
                            "estado TEXT NOT NULL DEFAULT 'pendiente', intentos INTEGER DEFAULT 0, proximo REAL DEFAULT 0, "
                            "ultimo_error TEXT, actualizado REAL, marcada INTEGER DEFAULT 0)")
        if "marcada" not in [f[1] for f in self.db.con.execute("PRAGMA table_info(copia_estado)").fetchall()]:       # base de una version anterior
            self.db.con.execute("ALTER TABLE copia_estado ADD COLUMN marcada INTEGER DEFAULT 0")

    def parar(self):
        self._parar.set()

    # ---- HTTP ----
    def _post(self, modelo, metodo, args):
        r = urllib.request.Request("%s/json/2/%s/%s" % (self.odoo, modelo, metodo), data=json.dumps(args).encode(), method="POST",
                                   headers={"Content-Type": "application/json; charset=utf-8", "Authorization": "bearer " + self.clave,
                                            "X-Odoo-Database": self.bd})
        try:
            with urllib.request.urlopen(r, timeout=self.timeout, context=self.ctx) as x:
                return x.status, json.loads(x.read() or b"null")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"{}")
            except ValueError:
                return e.code, {}

    def _descarga(self, frigate_id, max_bytes):
        """(codigo, bytes) con a lo sumo `max_bytes + 1` bytes: el byte de mas indica que excede el limite. Sin redirecciones.
        El plazo `timeout_s` es TOTAL por descarga (H1), no por operacion de socket."""
        return abre_con_plazo("%s/api/events/%s/clip.mp4" % (self.frigate, frigate_id), self.timeout, max_bytes)

    # ---- bucle ----
    def run(self):
        while not self._parar.is_set():
            try:
                self.paso()
            except Exception as e:  # noqa: BLE001 - el hilo no debe morir
                registra("error_copia", error=repr(e)[:200])
            self._parar.wait(0.5)

    def paso(self, ahora=None):
        t = time.time() if ahora is None else ahora
        if t - self._ultimo_sondeo >= self.sondeo:
            self._ultimo_sondeo = t
            self._sondea(t)
        n = 0
        for f in self.db.con.execute("SELECT * FROM copia_estado WHERE estado='pendiente' AND proximo<=? ORDER BY incidencia_id", (t,)).fetchall():
            self._procesa(f, t)
            n += 1
        self._marca_irrecuperables(t)
        return n

    def _marca_irrecuperables(self, t):
        """H2: una copia que ya no se puede hacer (origen sin clip tras los reintentos, clip sobre el limite) se cierra en Odoo con su motivo,
        para que deje de listarse: 50 imposibles no deben bloquear la cola de las siguientes. Odoo conserva el original y alerta al
        administrador (no hay orden de borrado). Si Odoo no contesta, se repite con retroceso."""
        for f in self.db.con.execute("SELECT * FROM copia_estado WHERE estado IN ('sin_clip','rechazada') AND COALESCE(marcada,0)=0 AND proximo<=? "
                                     "ORDER BY proximo, incidencia_id LIMIT 20", (t,)).fetchall():
            motivo = "sin_clip" if f["estado"] == "sin_clip" else "sobre_limite"
            try:
                codigo, _ = self._post_f("condo.incidencia", "marcar_copia_irrecuperable", {"incidencia_id": f["incidencia_id"], "motivo": motivo})
            except (urllib.error.URLError, OSError, TimeoutError):
                codigo = 0
            if 200 <= codigo < 300 or codigo in (400, 404, 409):      # 400/404/409: Odoo ya no la considera pendiente (datos, inexistente, con clip o no confirmada)
                self.db.con.execute("UPDATE copia_estado SET marcada=1, actualizado=? WHERE incidencia_id=?", (t, f["incidencia_id"]))
                registra("copia_irrecuperable_marcada", incidencia=f["incidencia_id"], motivo=motivo, http=codigo)
            else:
                self.db.con.execute("UPDATE copia_estado SET proximo=? WHERE incidencia_id=?", (t + min(self.base * 4, self.maximo), f["incidencia_id"]))

    def _sondea(self, t):
        try:
            codigo, items = self._post_f("condo.incidencia", "listar_confirmadas_sin_copia", {})
        except (urllib.error.URLError, OSError, TimeoutError):
            return
        if codigo != 200 or not isinstance(items, list):
            return                                      # metodo ausente (stub), 401/403, 5xx: sin alerta aqui (la da entrega.py)
        for it in items:
            if not isinstance(it, dict) or not _entero(it.get("id")):
                registra("copia_item_invalido", item=repr(it)[:100])
                continue
            fid = it.get("frigate_id")
            if not id_valido(fid):
                registra("copia_frigate_id_rechazado", incidencia=it["id"], frigate_id=repr(fid)[:40])
                self.db.contar("copias_id_rechazado")
                continue
            self.db.con.execute("INSERT OR IGNORE INTO copia_estado(incidencia_id,frigate_id,actualizado) VALUES(?,?,?)", (it["id"], fid, t))
            # Odoo aun la lista aunque se enviara hace rato (p. ej. restaurada una copia vieja): se reintenta una vez
            self.db.con.execute("UPDATE copia_estado SET estado='pendiente', intentos=0, proximo=0, actualizado=? "
                                "WHERE incidencia_id=? AND estado='enviada' AND ?-actualizado>120", (t, it["id"], t))

    def _estado(self, iid, estado, t, error=None):
        self.db.con.execute("UPDATE copia_estado SET estado=?, ultimo_error=?, actualizado=? WHERE incidencia_id=?", (estado, error, t, iid))

    def _procesa(self, f, t):
        iid, fid = f["incidencia_id"], f["frigate_id"]
        try:
            codigo, datos = self._get_f(fid, self.max_bytes)
        except (urllib.error.URLError, OSError, TimeoutError):
            return self._falla(f, "origen_red", t)
        if codigo == 404:
            return self._falla(f, "sin_clip", t, terminal="sin_clip")
        if codigo != 200:
            return self._falla(f, "origen_%s" % codigo, t)
        recortado = len(datos) > self.max_bytes
        if recortado:
            if self.sobre_limite == "rechazar":
                self._estado(iid, "rechazada", t, "sobre_limite")
                self.db.contar("copias_rechazadas")
                self.alertas.emitir("copia_rechazada_%d" % iid, "el clip de la incidencia %d excede el limite de %d bytes: no se copia a Odoo y "
                                    "el original NO se borra; revisar" % (iid, self.max_bytes), "media")
                registra("copia_rechazada", incidencia=iid, limite=self.max_bytes)
                return
            datos = datos[:self.max_bytes]
            self.db.contar("copias_recortadas")
            self.alertas.emitir("copia_recortada_%d" % iid, "el clip de la incidencia %d se recorto a %d bytes (limite)" % (iid, self.max_bytes), "media")
        vals = {"incidencia_id": iid, "frigate_id": fid, "mime": "video/mp4", "nombre": fid + ".mp4", "tamano": len(datos),
                "sha256": hashlib.sha256(datos).hexdigest(), "recortado": recortado, "datos": base64.b64encode(datos).decode()}
        try:
            codigo, _ = self._post_f("condo.incidencia", "recibir_clip", {"vals": vals})
        except (urllib.error.URLError, OSError, TimeoutError):
            codigo = 0
        if 200 <= codigo < 300:
            self._estado(iid, "enviada", t)
            self.db.contar("copias_enviadas")
            self.alertas.resuelve("copia_reintentando_%d" % iid)
            registra("copia_enviada", incidencia=iid, bytes=len(datos), recortado=recortado)
        elif codigo in (400, 409):                       # Odoo: ya tiene clip o no esta confirmada; no se reabre
            self._estado(iid, "cerrada_odoo", t, "http_%s" % codigo)
            self.db.contar("copias_ya_en_odoo")
            registra("copia_cerrada_odoo", incidencia=iid, http=codigo)
        else:
            self._falla(f, "recibir_http_%s" % codigo, t)

    def _falla(self, f, motivo, t, terminal=None):
        iid, n = f["incidencia_id"], f["intentos"] + 1
        if terminal and n >= self.tope:
            self.db.con.execute("UPDATE copia_estado SET estado=?, intentos=?, ultimo_error=?, actualizado=? WHERE incidencia_id=?",
                                (terminal, n, motivo, t, iid))
            self.alertas.emitir("copia_%s_%d" % (terminal, iid), "no se pudo copiar el clip de la incidencia %d (%s tras %d intentos): el original "
                                "sigue en el origen" % (iid, motivo, n), "media")
            return
        pausa = min(self.base * 2 ** (n - 1), self.maximo)
        self.db.con.execute("UPDATE copia_estado SET intentos=?, proximo=?, ultimo_error=? WHERE incidencia_id=?", (n, t + pausa, motivo, iid))
        self.db.contar("copias_reintentos")
        registra("copia_reintento", incidencia=iid, intento=n, motivo=motivo, pausa_s=pausa)
        if n >= self.alerta_desde and not terminal:
            self.alertas.emitir("copia_reintentando_%d" % iid, "la copia del clip de la incidencia %d lleva %d intentos fallidos (%s)" % (iid, n, motivo),
                                "media")
