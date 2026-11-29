"""T3.6: ejecucion de las ordenes de borrado de Odoo en el origen (Frigate o simulador).

Flujo por orden (R6 del plan de Fase 3): `condo.orden_borrado.listar_pendientes` -> `DELETE /api/events/<id>` por cada referencia
-> libro externo (`libro_borrados_v2`) -> UN solo `condo.orden_borrado.marcar_resultado`.
* El reintento es interno (retroceso exponencial con tope, estado en SQLite `borrado_orden`): un `kill -9` retoma sin perder la
  orden. Si cae entre el DELETE y el marcado, el segundo DELETE da 404 y la orden se cierra como `ya_inexistente`.
* 404 = el evento ya no existe: se anota aparte (resultado `ya_inexistente`), cuenta como ejecutada.
* Superado el tope: se anota `fallida` en el libro, se marca `fallida` (una vez) y se alerta al administrador; reabrirla es del
  cron del servidor (el bot no puede reabrir).
* `evidencia_ref` viene de Odoo pero se valida con lista blanca: nunca se arma una URL con texto no validado (evita SSRF hacia
  `/control/*` del simulador).
* Un fallo de Odoo (red, 5xx, 401/403, 404 del metodo en el stub) no emite alertas aqui: de eso se ocupa `entrega.py`.
"""
import json
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.request

from .ingesta import registra

# Misma lista blanca que Odoo (orden_borrado.py) y clip_api.py; se usa con fullmatch y termina en \Z (con `$`, match() aceptaria un \n final).
ID_VALIDO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
MOTIVO_ESTADO = {"descartada": "descartada", "archivada": "archivada_sin_revisar", "vencida": "archivada_sin_revisar"}


def refs_validas(evidencia_ref):
    """Devuelve (lista de ids, lista de rechazados). Separadores admitidos: coma, punto y coma, espacio y salto de linea."""
    ok, mal = [], []
    for t in re.split(r"[,;\s]+", evidencia_ref or ""):
        if not t:
            continue
        (ok if ID_VALIDO.fullmatch(t) and ".." not in t else mal).append(t)
    return list(dict.fromkeys(ok)), mal


class Borrador(threading.Thread):
    def __init__(self, db, cfg, alertas, odoo_url, frigate_url, clave, bd, post=None, delete=None):
        super().__init__(daemon=True, name="borrados")
        b = cfg.get("borrado", {}) or {}
        self.sondeo = float(b.get("sondeo_s", 5))
        self.base, self.maximo = float(b.get("backoff_base_s", 2)), float(b.get("backoff_max_s", 60))
        self.tope = int(b.get("tope_reintentos", 6))
        self.alerta_desde = int(b.get("alerta_desde", 3))
        self.timeout = float(b.get("timeout_s", 10))
        self.db, self.alertas = db, alertas
        self.odoo, self.frigate, self.clave, self.bd = odoo_url.rstrip("/"), frigate_url.rstrip("/"), clave, bd
        self.ctx = ssl.create_default_context(cafile=os.environ.get("ODOO_CA") or None) if self.odoo.startswith("https") else None
        self._post_f = post or self._post          # inyectables para las pruebas
        self._delete_f = delete or self._delete
        self._parar = threading.Event()
        self._ultimo_sondeo = 0.0

    def parar(self):
        self._parar.set()

    # ---- HTTP ----
    def _post(self, modelo, metodo, args):
        """JSON-2 con argumentos por nombre (listar_pendientes no admite `vals`, a diferencia de recibir_evento)."""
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

    def _delete(self, frigate_id):
        """Devuelve el codigo HTTP del DELETE; 0 si hay error de red."""
        r = urllib.request.Request("%s/api/events/%s" % (self.frigate, frigate_id), method="DELETE")
        try:
            with urllib.request.urlopen(r, timeout=self.timeout) as x:
                return x.status
        except urllib.error.HTTPError as e:
            return e.code
        except (urllib.error.URLError, OSError, TimeoutError):
            return 0

    # ---- bucle ----
    def run(self):
        while not self._parar.is_set():
            try:
                self.paso()
            except Exception as e:  # noqa: BLE001 - el hilo no debe morir
                registra("error_borrados", error=repr(e)[:200])
            self._parar.wait(0.5)

    def paso(self, ahora=None):
        """Un ciclo: sondeo (si toca) y proceso de las ordenes cuyo reintento vence. Devuelve cuantas ordenes toco."""
        t = time.time() if ahora is None else ahora
        if t - self._ultimo_sondeo >= self.sondeo:
            self._ultimo_sondeo = t
            self._sondea()
        n = 0
        for f in self.db.con.execute("SELECT * FROM borrado_orden WHERE proximo<=? ORDER BY orden_id", (t,)).fetchall():
            self._procesa(f, t)
            n += 1
        return n

    def _sondea(self):
        try:
            codigo, ordenes = self._post_f("condo.orden_borrado", "listar_pendientes", {})
        except (urllib.error.URLError, OSError, TimeoutError):
            return
        if codigo != 200 or not isinstance(ordenes, list):
            return                              # 404 del stub, 401/403, 5xx: sin alerta aqui (R18)
        for o in ordenes:
            try:
                oid = o["id"]
                if isinstance(oid, bool) or not isinstance(oid, int):
                    raise ValueError("id")
                inc = o.get("incidencia_id")
                inc = inc[0] if isinstance(inc, (list, tuple)) and inc else inc
                ok, mal = refs_validas(o.get("evidencia_ref"))
            except (KeyError, ValueError, TypeError, AttributeError):
                registra("orden_invalida", orden=repr(o)[:120])
                continue
            if mal:
                registra("evidencia_ref_rechazada", orden=oid, rechazados=[m[:40] for m in mal])
                self.db.contar("borrado_ref_rechazada", len(mal))
            motivo = str(o.get("motivo") or "")
            self.db.con.execute(
                "INSERT OR IGNORE INTO borrado_orden(orden_id,incidencia_id,motivo,estado_final,refs,creado) VALUES(?,?,?,?,?,?)",
                (oid, inc if isinstance(inc, int) and not isinstance(inc, bool) else None, motivo,
                 str(o.get("estado_final") or MOTIVO_ESTADO.get(motivo, "")), json.dumps(ok), time.time()))

    def _procesa(self, f, t):
        oid, refs, hechos = f["orden_id"], json.loads(f["refs"]), json.loads(f["hechos"])
        if f["resultado"] is None:
            for r in refs:
                if r in hechos:
                    continue
                cod = self._delete_f(r)
                if cod in (200, 204):
                    hechos[r] = "ejecutada"
                elif cod == 404:
                    hechos[r] = "ya_inexistente"
                else:
                    self.db.con.execute("UPDATE borrado_orden SET hechos=? WHERE orden_id=?", (json.dumps(hechos), oid))
                    return self._falla(f, "delete_%s" % (cod or "red"), t)
                # libro ANTES de marcar y antes del siguiente DELETE: la fila existe aunque se caiga el proceso despues
                self.db.libro_anota(oid, f["incidencia_id"], r, f["motivo"], f["estado_final"], hechos[r])
                self.db.contar("borrados_" + hechos[r])
                self.db.con.execute("UPDATE borrado_orden SET hechos=? WHERE orden_id=?", (json.dumps(hechos), oid))
            # H4: sin ninguna referencia valida NO se afirma un borrado que no hubo: la orden se cierra `fallida` (una vez) y se alerta
            res = "ejecutada" if refs else "fallida"
            if not refs:
                self.db.contar("borrados_fallidos")
                self.alertas.emitir("borrado_fallido_%d" % oid, "la orden de borrado %d no trae ninguna referencia valida: no se borro "
                                    "nada en el origen; revisar la incidencia %s" % (oid, f["incidencia_id"]), "critica")
            self.db.con.execute("UPDATE borrado_orden SET resultado=?, hechos=? WHERE orden_id=?", (res, json.dumps(hechos), oid))
            f = dict(f, resultado=res)
        self._marca(f, t)

    def _marca(self, f, t):
        """UN solo marcar_resultado exitoso por orden; si Odoo no contesta se reintenta SOLO el marcado, nunca el DELETE."""
        oid, res = f["orden_id"], f["resultado"]
        try:
            codigo, _ = self._post_f("condo.orden_borrado", "marcar_resultado", {"orden_id": oid, "resultado": res})
        except (urllib.error.URLError, OSError, TimeoutError):
            codigo = 0
        if 200 <= codigo < 300 or codigo in (400, 409, 422):
            # 400/409/422: Odoo dice que la orden ya no esta pendiente (p. ej. se perdio la respuesta de un marcado anterior que si
            # llego): es un estado final ya conocido, no se reabre ni se reintenta; en 422 se avisa para que no pase en silencio (H2).
            self.db.con.execute("DELETE FROM borrado_orden WHERE orden_id=?", (oid,))
            self.db.contar("ordenes_cerradas")
            if res == "ejecutada":
                self.alertas.resuelve("borrado_fallido_%d" % oid)
            if codigo == 422:
                self.alertas.emitir("borrado_estado_final_%d" % oid, "Odoo rechazo con 422 el marcado `%s` de la orden %d: ya estaba en "
                                    "un estado final; se cierra en el conector sin reintentos" % (res, oid), "media")
            if res != "fallida" or codigo == 422:
                self.alertas.resuelve("borrado_reintentando_%d" % oid)      # H6: la orden ya no esta reintentando
            registra("orden_cerrada", orden=oid, resultado=res, http=codigo)
            return
        pausa = min(self.base * 2 ** min(f["intentos"], 10), self.maximo)
        self.db.con.execute("UPDATE borrado_orden SET intentos=intentos+1, proximo=?, ultimo_error=? WHERE orden_id=?",
                            (t + pausa, "marcar_http_%s" % codigo, oid))

    def _falla(self, f, motivo, t):
        oid, n = f["orden_id"], f["intentos"] + 1
        # D3: con Frigate inaccesible o arrancando (error de red, 500/502/503/504: un reinicio de Frigate tarda ~90 s) la orden NO se da por
        # fallida: sigue pendiente con el retroceso acotado y se ejecuta al volver. Pasado el tope se alerta como CRITICA (`borrado_atascado_N`)
        # pero no se abandona. Un rechazo explicito de Frigate (4xx distinto de 404) si agota el tope y queda `fallida` como antes.
        infraestructura = motivo in ("delete_red", "delete_500", "delete_502", "delete_503", "delete_504")
        if n >= self.tope and infraestructura:
            self.alertas.emitir("borrado_atascado_%d" % oid, "la orden de borrado %d lleva %d intentos sin que Frigate responda (%s): sigue "
                                "pendiente y se reintenta; revisar Frigate" % (oid, n, motivo), "critica")
        if n >= self.tope and not infraestructura:
            ts = {r: "fallida" for r in json.loads(f["refs"]) if r not in json.loads(f["hechos"])}
            for r in ts:
                self.db.libro_anota(oid, f["incidencia_id"], r, f["motivo"], f["estado_final"], "fallida", motivo)
            self.db.con.execute("UPDATE borrado_orden SET resultado='fallida', intentos=?, ultimo_error=?, proximo=? WHERE orden_id=?",
                                (n, motivo, t, oid))
            self.db.contar("borrados_fallidos")
            self.alertas.emitir("borrado_fallido_%d" % oid, "la orden de borrado %d agoto %d intentos (%s): el original sigue en el "
                                "origen; revisar y reabrir" % (oid, n, motivo), "critica")
            return
        pausa = min(self.base * 2 ** (n - 1), self.maximo)
        self.db.con.execute("UPDATE borrado_orden SET intentos=?, proximo=?, ultimo_error=? WHERE orden_id=?", (n, t + pausa, motivo, oid))
        self.db.contar("borrados_reintentos")
        registra("borrado_reintento", orden=oid, intento=n, motivo=motivo, pausa_s=pausa)
        if n >= self.alerta_desde:
            self.alertas.emitir("borrado_reintentando_%d" % oid, "la orden de borrado %d lleva %d intentos fallidos (%s)" % (oid, n, motivo),
                                "media")
