"""Motor de reglas del conector (3.3.1 y Anexo A, Tabla 2). Sin red ni reloj propio: el tiempo (`ahora`) se inyecta.

Normas: 1 persona fuera de la franja del reglamento (permanencia 5 s, contada desde el cierre de la franja si el objeto
ya estaba), 2 perro o gato en zona sin mascotas (3 s, todo el dia), 3 automovil detenido mayor que T = 5 min (un aviso por
vehiculo detenido). Antirrebote de 120 s por (camara, zona, etiqueta, regla), tambien entre ids distintos (A6); espera de
foto de 10 s (A6, H10); un vehiculo que reaparece antes de 120 s es el mismo hecho (A12). Clave de idempotencia:
`frigate_id|regla`. La inercia de 3 cuadros NO se reimplementa (T1.22): la aplica Frigate en la zona (CG).
Estado en SQLite; cada mensaje y cada pulso del reloj se procesan en una transaccion (estado + cola de salida atomicos).
"""
import copy
import os
import sys
import threading

sys.path.insert(0, "/app/comun")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "comun"))
import huso  # noqa: E402
from . import accesos_cfg  # noqa: E402
from .sentido import Sentido  # noqa: E402


def _hm(texto):
    h, m = texto.split(":")
    return int(h) * 3600 + int(m) * 60


class Motor:
    def __init__(self, db, cfg, log=None):
        self.db, self.cfg = db, cfg
        self.log = log or (lambda *a, **k: None)
        self.tz = huso.zona(cfg.get("huso"))
        self.reglas = cfg["reglas"]
        self.acc = accesos_cfg.valida(cfg)          # T4.1: invalida = no arranca
        self.sentido = Sentido(self.acc, db, self.log) if self.acc else None     # T4.2
        self.etiquetas = {e for r in self.reglas for e in r["etiquetas"]}
        self.antirrebote = float(cfg.get("antirrebote_s", 120))
        self.reaparicion = float(cfg.get("reaparicion_s", 120))
        self.espera_foto = float(cfg.get("espera_foto_s", 10))
        self.caducidad = float(cfg.get("caducidad_objeto_s", 3600))
        self.cerrojo = threading.RLock()

    # ---------------- horario ----------------
    def fuera_de_franja(self, r, ahora):
        loc = huso.epoch_a_local(ahora, self.tz)
        seg = loc.hour * 3600 + loc.minute * 60 + loc.second
        return not (_hm(r["horario_permitido_desde"]) <= seg < _hm(r["horario_permitido_hasta"]))

    def inicio_periodo_fuera(self, r, ahora):
        """Epoch en que empezo el periodo fuera de franja que contiene `ahora` (cierre de la franja)."""
        loc = huso.epoch_a_local(ahora, self.tz)
        seg = loc.hour * 3600 + loc.minute * 60 + loc.second
        dia = loc.date()
        if seg < _hm(r["horario_permitido_desde"]):
            dia = dia.fromordinal(dia.toordinal() - 1)
        return huso.local_a_epoch(dia.isoformat(), r["horario_permitido_hasta"] + ":00", self.tz)

    # ---------------- entrada de mensajes ----------------
    def mensaje(self, m, ahora, t=(None, None, None)):
        """Procesa un mensaje valido de frigate/events. t = (t0, t1, t2) para la latencia."""
        a = m["after"]
        oid = a["id"]
        with self.cerrojo, self.db.tx() as con:
            self.db.contar("mensajes")
            if a["label"] not in self.etiquetas:
                self.db.contar("ignorados")
                return
            obj = self.db.objeto(oid)
            tardio = obj is None and m["type"] != "new"     # primer mensaje visto a mitad de vida (el `new` se perdio)
            if obj is None:
                p = con.execute("SELECT fin FROM procesados WHERE id=?", (oid,)).fetchone()
                if p is not None and p["fin"]:
                    self.db.contar("tardios")
                    return
                if tardio and m["type"] == "end" and not (a["current_zones"] or a["entered_zones"]):
                    # primer mensaje visto = `end` sin zonas: no hay nada que evaluar y registrarlo como procesado taparia al
                    # objeto ante la reconciliacion (T6.5, repeticion: b190); se deja sin tocar para que la API lo traiga entero
                    self.db.contar("fin_sin_inicio")
                    return
                con.execute("INSERT OR IGNORE INTO procesados(id,inicio,fin) VALUES(?,?,0)", (oid, a["start_time"]))
                obj = {"id": oid, "camara": a["camera"], "label": a["label"], "inicio": a["start_time"], "ultima_vista": ahora,
                       "stationary": False, "top_score": 0.0, "has_snapshot": False, "has_clip": False, "zonas": {},
                       "avisados": [], "suprimidas": [], "espera": {}, "adjunto_pend": [], "incidentes": {}, "falso": False,
                       "ult": {}, "reaparicion": 0}
            obj["ultima_vista"] = ahora
            obj["stationary"] = a["stationary"]
            obj["top_score"] = max(obj["top_score"], a["top_score"])
            obj["has_snapshot"] = obj["has_snapshot"] or a["has_snapshot"]
            obj["has_clip"] = obj["has_clip"] or a["has_clip"]
            obj["falso"] = obj["falso"] or a["false_positive"]
            obj["ult"] = {"t0": t[0], "t1": t[1], "t2": t[2]}
            self.db.pon_meta("ultimo_start_time", max(self.db.meta("ultimo_start_time", 0), a["start_time"]))
            if self.sentido is not None:
                sub = a.get("sub_label")
                self.sentido.observa(a["camera"], a["label"], oid, a["current_zones"], ahora, fin=m["type"] == "end",
                                     sub_label=sub[0] if isinstance(sub, list) and sub else sub)
            if m["type"] != "end" or tardio:         # `end` visto sin su `new`: se evalua con las zonas que trae
                actuales = set(a["current_zones"]) | (set(a["entered_zones"]) if tardio else set())
                for z in [z for z in obj["zonas"] if z not in actuales]:
                    self._sale(obj, z, ahora)
                for z in actuales - set(obj["zonas"]):
                    # a mitad de vida se usa start_time del objeto como cota de su presencia (limite declarado: puede
                    # sobrestimar si entro a la zona despues de aparecer)
                    self._entra(obj, z, ahora, min(ahora, a["start_time"]) if tardio else ahora)
            self._evalua(obj, ahora)
            self._adjunta(obj)
            self._enriquece(obj)
            if m["type"] == "end":
                self._cierra(obj, ahora, a["end_time"])
            else:
                self.db.guarda_objeto(obj)

    # ---------------- reloj interno (1 s) ----------------
    def tick(self, ahora):
        with self.cerrojo, self.db.tx():
            if self.sentido is not None:
                for r in self.sentido.tick(ahora):
                    self._emite_acceso(r)
                self.db.con.execute("DELETE FROM accesos_emitidos WHERE ts < ?", (ahora - 172800,))      # claves de hace mas de 2 dias
            for obj in self.db.objetos():
                if 0 <= ahora - obj["ultima_vista"] > self.caducidad:
                    self.log("objeto_caducado", id=obj["id"])
                    self.db.contar("caducados")
                    self._cierra(obj, ahora, ahora)
                    continue
                antes = copy.deepcopy(obj)
                self._evalua(obj, ahora)
                self._adjunta(obj)
                if obj != antes:
                    self.db.guarda_objeto(obj)

    # ---------------- zonas y hechos ----------------
    def _reglas(self, zona, label):
        return [r for r in self.reglas if r["zona"] == zona and label in r["etiquetas"]]

    @staticmethod
    def _clave_hecho(obj, zona, r):
        return "|".join((obj["camara"], zona, obj["label"], r["codigo"]))

    def _entra(self, obj, z, ahora, desde=None):
        primera = ahora if desde is None else desde
        for r in self._reglas(z, obj["label"]):
            if not r.get("aviso_unico"):
                continue
            ch = self._clave_hecho(obj, z, r)
            h = self.db.hecho(ch)
            if h["ultima_salida"] is not None:
                if 0 <= ahora - h["ultima_salida"] <= self.reaparicion:      # A12: mismo hecho; la ausencia no cuenta
                    primera = ahora - h["presencia"]
                    if h["avisado"]:
                        obj["avisados"].append(obj["id"] + "|" + r["codigo"])   # ya avisado: sin re-aviso
                        obj["reaparicion"] += 1
                else:                                                            # A12: hecho nuevo
                    h["presencia"], h["avisado"] = 0.0, False
                h["ultima_salida"] = None
                self.db.guarda_hecho(ch, h)
        obj["zonas"][z] = {"primera": primera, "real": ahora}

    def _sale(self, obj, z, ahora):
        info = obj["zonas"].pop(z, None)
        if info is None:
            return
        for r in self._reglas(z, obj["label"]):
            if r.get("aviso_unico"):
                ch = self._clave_hecho(obj, z, r)
                h = self.db.hecho(ch)
                h["ultima_salida"], h["presencia"] = ahora, max(0.0, ahora - info["primera"])
                self.db.guarda_hecho(ch, h)

    # ---------------- evaluacion de reglas ----------------
    def _duracion(self, r, info, ahora):
        if "horario_permitido_desde" in r:
            if not self.fuera_de_franja(r, ahora):
                return None
            return ahora - max(info["primera"], self.inicio_periodo_fuera(r, ahora))
        return ahora - info["primera"]

    @staticmethod
    def _umbral(r):
        return float(r["t_min"]) * 60 if "t_min" in r else float(r["permanencia_s"])

    def _evalua(self, obj, ahora):
        if obj["falso"]:
            return
        for z, info in list(obj["zonas"].items()):
            for r in self._reglas(z, obj["label"]):
                clave = obj["id"] + "|" + r["codigo"]
                if clave in obj["avisados"] or clave in obj["suprimidas"]:
                    continue
                if r["codigo"] in obj["espera"]:
                    self._espera(obj, r, ahora)
                    continue
                d = self._duracion(r, info, ahora)
                if d is not None and d >= self._umbral(r):
                    self._dispara(obj, r, z, ahora)

    def _dispara(self, obj, r, zona, ahora):
        clave = obj["id"] + "|" + r["codigo"]
        ch = self._clave_hecho(obj, zona, r)
        h = self.db.hecho(ch)
        if h["ultimo_aviso"] is not None and 0 <= ahora - h["ultimo_aviso"] < self.antirrebote:
            obj["suprimidas"].append(clave)
            h["suprimidos"] += 1
            self.db.guarda_hecho(ch, h)
            self.db.contar("suprimidos")
            self.log("suprimido_antirrebote", clave=clave, hecho=ch)
            return
        h["ultimo_aviso"], h["avisado"] = ahora, True
        self.db.guarda_hecho(ch, h)
        if not obj["has_snapshot"] and self.espera_foto > 0:
            obj["espera"][r["codigo"]] = {"deadline": ahora + self.espera_foto, "zona": zona}
            return
        self._emite(obj, r, zona, ahora, con_foto=obj["has_snapshot"])

    def _espera(self, obj, r, ahora):
        e = obj["espera"][r["codigo"]]
        if obj["has_snapshot"]:
            del obj["espera"][r["codigo"]]
            self._emite(obj, r, e["zona"], ahora, con_foto=True)
        elif ahora >= e["deadline"]:
            del obj["espera"][r["codigo"]]
            obj["adjunto_pend"].append(r["codigo"])      # se emite sin foto y la foto se adjunta si llega despues
            self._emite(obj, r, e["zona"], ahora, con_foto=False)

    def _iso(self, epoch):
        return None if epoch is None else huso.epoch_a_local(epoch, self.tz).isoformat()

    def _emite(self, obj, r, zona, ahora, con_foto):
        clave = obj["id"] + "|" + r["codigo"]
        ch = self._clave_hecho(obj, zona, r)
        vals = {"frigate_id": obj["id"], "regla": r["codigo"], "camara": obj["camara"], "zona": zona,
                "etiqueta": obj["label"], "puntaje_max": obj["top_score"], "inicio": self._iso(obj["inicio"]), "fin": None,
                "tiene_foto": bool(con_foto), "tiene_clip": obj["has_clip"], "detectado_en": self._iso(ahora),
                "clave_idempotencia": clave, "suprimidos_previos": self.db.hecho(ch)["suprimidos"]}
        u = obj["ult"]
        self.db.encola("condo.incidencia", "recibir_evento", "creacion", clave, vals,
                       foto_de=obj["id"] if con_foto else None, t=(u.get("t0"), u.get("t1"), u.get("t2")))
        obj["avisados"].append(clave)
        obj["incidentes"][r["codigo"]] = clave
        self.db.con.execute("INSERT OR IGNORE INTO incidencias(clave,obj_id,regla,creado,enviado_max) VALUES(?,?,?,?,?)",
                            (clave, obj["id"], r["codigo"], ahora, obj["top_score"]))
        self.db.contar("incidencias_emitidas")
        self.log("incidencia", clave=clave, zona=zona, con_foto=bool(con_foto))

    def _emite_acceso(self, r):
        """T4.3: un cruce confirmado = un registro hacia `condo.registro_acceso.recibir_acceso` (idempotencia propia: la clave se anota en
        `accesos_emitidos`; un reinicio o un mensaje repetido no lo vuelve a encolar). Solo camara, fecha, hora, sentido y «desconocido»;
        `sub_label` unicamente si el perfil core lo habilita (`accesos.sub_label`); nunca placa ni foto. No crea ninguna incidencia."""
        if self.db.con.execute("INSERT OR IGNORE INTO accesos_emitidos(clave,ts) VALUES(?,?)", (r["clave"], r["t"])).rowcount == 0:
            self.db.contar("accesos_repetidos")
            return
        vals = {"camara": r["camara"], "fecha_hora": self._iso(r["t"]), "sentido": r["sentido"], "desconocido": True,
                "clave_idempotencia": r["clave"]}
        if self.acc["sub_label"] and r.get("sub_label"):
            vals.update(desconocido=False, sub_label=r["sub_label"])
        self.db.encola("condo.registro_acceso", "recibir_acceso", "acceso", r["clave"], vals)
        self.db.contar("accesos_emitidos")
        self.log("acceso", clave=r["clave"], sentido=r["sentido"], camara=r["camara"])

    def _adjunta(self, obj):
        if obj["has_snapshot"] and obj["adjunto_pend"]:
            for code in obj["adjunto_pend"]:
                clave = obj["incidentes"].get(code)
                if clave:
                    self.db.encola("condo.incidencia", "recibir_evento", "adjunto", clave,
                                   {"frigate_id": obj["id"], "regla": code, "camara": obj["camara"], "tiene_foto": True,
                                    "clave_idempotencia": clave, "actualizar": True}, foto_de=obj["id"])
            obj["adjunto_pend"] = []

    def _enriquece(self, obj):
        for code, clave in obj["incidentes"].items():
            r = self.db.con.execute("SELECT enviado_max FROM incidencias WHERE clave=?", (clave,)).fetchone()
            if r is not None and obj["top_score"] > r["enviado_max"] + 1e-9:
                self.db.encola("condo.incidencia", "recibir_evento", "enriquecimiento", clave,
                               {"frigate_id": obj["id"], "regla": code, "camara": obj["camara"], "puntaje_max": obj["top_score"],
                                "clave_idempotencia": clave, "actualizar": True})
                self.db.con.execute("UPDATE incidencias SET enviado_max=? WHERE clave=?", (obj["top_score"], clave))

    def _cierra(self, obj, ahora, fin):
        for code in list(obj["espera"]):                 # fin con foto en espera: se avisa sin foto
            e = obj["espera"].pop(code)
            r = next(x for x in self.reglas if x["codigo"] == code)
            self._emite(obj, r, e["zona"], ahora, con_foto=False)
        for code, clave in obj["incidentes"].items():
            self.db.encola("condo.incidencia", "recibir_evento", "cierre", clave,
                           {"frigate_id": obj["id"], "regla": code, "camara": obj["camara"], "puntaje_max": obj["top_score"],
                            "fin": self._iso(fin), "clave_idempotencia": clave, "actualizar": True})
            self.db.con.execute("UPDATE incidencias SET cerrada=1 WHERE clave=?", (clave,))
        for z in list(obj["zonas"]):
            self._sale(obj, z, ahora)
        self.db.con.execute("UPDATE procesados SET fin=1 WHERE id=?", (obj["id"],))
        self.db.borra_objeto(obj["id"])
