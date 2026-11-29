"""T1.21: canal de alertas del conector que no depende de Odoo.

Cada alerta va (1) al registro estructurado (stdout), (2) a /data/alertas.json y (3) a una cola de `mail.activity` para el
administrador tecnico que se entrega cuando Odoo responde. Un mismo codigo no se repite antes de `antirrepeticion_s`.
"""
import json
import os
import threading
import time

from .ingesta import registra


class Alertas:
    def __init__(self, db, ruta="/data/alertas.json", antirrepeticion_s=30):
        self.db, self.ruta, self.anti = db, ruta, antirrepeticion_s
        self._ult = {}
        self._cerrojo = threading.Lock()

    def _lee(self):
        try:
            with open(self.ruta, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {"activas": {}, "alertas": []}

    def _escribe(self, d):
        tmp = self.ruta + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.ruta)

    def emitir(self, codigo, detalle="", severidad="alta"):
        ahora = time.time()
        with self._cerrojo:
            if ahora - self._ult.get(codigo, 0) < self.anti:
                return False
            self._ult[codigo] = ahora
            d = self._lee()
            d["activas"][codigo] = ahora
            d["alertas"] = (d["alertas"] + [{"ts": ahora, "codigo": codigo, "detalle": detalle, "severidad": severidad}])[-200:]
            self._escribe(d)
        registra("alerta", codigo=codigo, detalle=detalle, severidad=severidad)
        self.db.con.execute("INSERT INTO actividades(cuerpo) VALUES(?)", (json.dumps(
            {"summary": "[conector] " + codigo, "note": detalle, "res_model": "condo.incidencia", "activity_type": "alerta_conector"}),))
        self.db.contar("alertas")
        return True

    def resuelve(self, codigo):
        with self._cerrojo:
            d = self._lee()
            if codigo in d["activas"]:
                del d["activas"][codigo]
                self._escribe(d)

    def activas(self):
        return self._lee()["activas"]
