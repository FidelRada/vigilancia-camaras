"""T4.2: sentido de paso por el orden de aparicion en dos zonas contiguas (H4, RF-06, RNF-16).

Una persona o un automovil entra a la zona de origen (exterior o interior) y, a lo sumo `ventana_s` segundos despues, aparece en la de
destino (la otra del par): el sentido sale del ORDEN en que cada zona aparecio por primera vez (con `frame_time`, no con la hora de
recepcion), exterior -> interior es «entrada» e interior -> exterior es «salida». El destino debe seguir siendo la zona actual
(`current_zones`) cuando pasa la ventana: si el objeto vuelve a la zona de origen (rebote, cruce incompleto) no hay registro. El
registro se emite al cumplirse `ventana_s` desde la aparicion en el destino (un solo registro por cruce, clave estable).

Un mismo objeto puede cambiar de zona (Frigate real) o el cruce puede venir en dos ids distintos (el simulador; Frigate re-asigna ids):
las dos formas se encadenan por camara y etiqueta. Limites declarados: dos personas del mismo tipo que se cruzan en la misma camara y
en la misma ventana pueden emparejarse al reves; otra persona que aparezca en la zona de origen mientras la primera ya no se ve en el
destino cancela el cruce; una zona de origen ocupada mas de `ventana_s` antes de pasar al destino no cuenta (la ventana se mide entre
primeras apariciones).

Sin red ni reloj propio: el tiempo se inyecta. Estado en la tabla `meta` del almacen (se guarda dentro de la misma transaccion del motor).
"""
import json

CLAVE_META = "sentido"
TERMINALES = ("emitida", "cancelada", "descartada")


class Sentido:
    def __init__(self, acc, db, log=None):
        self.acc, self.db = acc, db
        self.log = log or (lambda *a, **k: None)
        self.ventana = acc["ventana_s"]
        self.etiquetas = acc["etiquetas"]
        self.reciente = acc["reciente_s"]
        self.zonas = acc["zonas"]
        self.max_tramos = acc.get("max_tramos", 2000)

    # ---- estado ----
    def _carga(self):
        e = self.db.meta(CLAVE_META)
        return e if isinstance(e, dict) else {"tramos": {}, "cadenas": {}, "n": 0}

    def _guarda(self, e):
        self.db.pon_meta(CLAVE_META, e)

    def _tipo(self, cam, zona):
        z = self.zonas.get((cam, zona))
        return z["tipo"] if z else None

    @staticmethod
    def _cadena(e, tr):
        c = e["cadenas"].get(tr["cad"]) if tr.get("cad") else None
        return c if c and c["est"] not in TERMINALES else None

    def _nueva(self, e, tr, oid, z, t):
        e["n"] += 1
        cid = str(e["n"])
        e["cadenas"][cid] = {"cam": tr["cam"], "lab": tr["lab"], "est": "origen", "o_zona": z, "t_o": t, "o_oid": oid,
                             "d_zona": None, "t_d": None, "d_oid": None}
        tr["cad"] = cid

    def _sigue_en(self, e, oid, zona, t):
        """True si ese tramo sigue visto en `zona` (vivo, su ultima zona es esa y se vio hace menos de `reciente_s`)."""
        tr = e["tramos"].get(oid)
        return bool(tr and tr["vivo"] and tr["ult"] == zona and t - tr["visto"] < self.reciente)

    # ---- entrada de observaciones ----
    def observa(self, camara, label, oid, zonas_actuales, t, fin=False, sub_label=None):
        """Un mensaje de Frigate: `zonas_actuales` = current_zones del objeto en el instante `t`. No emite: lo hace `tick`."""
        if label not in self.etiquetas:
            return
        acc = [z for z in zonas_actuales if (camara, z) in self.zonas]
        e = self._carga()
        tr = e["tramos"].get(oid)
        if tr is None and not acc:       # R-2: un objeto que no esta en una zona de acceso no abre tramo (camaras sin zonas, patio, etc.)
            return
        if tr is None:
            tr = {"cam": camara, "lab": label, "ult": None, "prev": [], "vivo": True, "visto": t, "cad": None, "sub": None}
            e["tramos"][oid] = tr
        nuevas = sorted(z for z in acc if z not in tr["prev"])
        if len(nuevas) > 1:              # dos zonas a la vez: no hay orden de aparicion; no se encadena (se cuenta aparte)
            self.db.contar("accesos_ambiguos")
            self.log("acceso_ambiguo", id=oid, zonas=nuevas)
            nuevas = []
            if tr["cad"] is None:
                tr["cad"] = ""
        if sub_label and isinstance(sub_label, str):
            tr["sub"] = sub_label[:128]
        c = self._cadena(e, tr)
        if c and c["est"] == "dest" and c["d_oid"] == oid and tr.get("org") and c["o_oid"] != oid and acc and c["d_zona"] not in acc \
                and t > c["t_d"]:
            self._libera_destino(e, c, tr, oid)       # este objeto no era destino de nadie: cambia de zona por si mismo
            c = self._cadena(e, tr)
        # regreso del propio objeto a la zona de origen despues de llegar al destino: rebote
        if c and c["est"] == "dest" and c["d_oid"] == oid and c["o_zona"] in acc and c["d_zona"] not in acc and t > c["t_d"]:
            c["est"] = "cancelada"
            self.db.contar("accesos_cancelados")
            self.log("acceso_cancelado", motivo="regreso_mismo_objeto", id=oid)
        for z in nuevas:
            self._entra(e, tr, oid, z, t)
        if acc:
            tr["ult"] = nuevas[-1] if nuevas else (tr["ult"] if tr["ult"] in acc else acc[-1])
        tr["prev"] = acc
        tr["visto"] = t
        if fin:
            tr["vivo"] = False
        self._poda(e)
        self._guarda(e)

    def _poda(self, e):
        """R-2: tope del estado (`max_tramos`) para que el coste por mensaje, que es el de serializar todo el estado, no crezca sin limite
        con una inundacion de ids. Si hay mas tramos se descartan los menos recientemente vistos que no formen parte de un cruce ya hecho
        (cadena con destino), hasta el 90 % del tope; las cadenas que solo tienen origen se acotan igual (las mas antiguas). Un tramo
        descartado que vuelve a verse cuenta como objeto nuevo: solo ocurre bajo inundacion o con objetos quietos de mas de 1 hora."""
        n_c = len(e["cadenas"])
        if n_c > self.max_tramos:
            solo_origen = sorted((c["t_o"], k) for k, c in e["cadenas"].items() if c["est"] == "origen")
            for _, k in solo_origen[:max(n_c - int(self.max_tramos * 0.9), 0)]:
                del e["cadenas"][k]
                self.db.contar("accesos_cadenas_podadas")
        ca = e["cadenas"]
        if len(ca) > self.max_tramos:         # cadenas de origen sin destino: se descartan las mas antiguas
            for cid, _ in sorted(((k, v["t_o"]) for k, v in ca.items() if v["est"] == "origen"), key=lambda x: x[1])[:len(ca) - int(self.max_tramos * 0.9)]:
                del ca[cid]
                self.db.contar("accesos_cadenas_podadas")
        tr = e["tramos"]
        if len(tr) <= self.max_tramos:
            return
        en_cadena = {c[k] for c in ca.values() if c["est"] == "dest" for k in ("o_oid", "d_oid") if c.get(k)}
        libres = sorted((v["visto"], k) for k, v in tr.items() if k not in en_cadena)
        for _, k in libres[:max(len(tr) - int(self.max_tramos * 0.9), 0)]:
            del tr[k]
            self.db.contar("accesos_tramos_podados")

    def _libera_destino(self, e, c, tr, oid):
        """El objeto `oid` figuraba como destino de la cadena `c` solo porque aparecio despues en la otra zona; si en realidad cambia de
        zona por si mismo (o el origen de `c` llega al destino por si mismo) era origen de su propio cruce: la cadena `c` vuelve a esperar
        un destino y `oid` recupera su propia cadena de origen (zona y hora de su primera aparicion)."""
        z0, t0 = tr["org"]
        c.update(est="origen", d_zona=None, t_d=None, d_oid=None)
        e["n"] += 1
        cid = str(e["n"])
        e["cadenas"][cid] = {"cam": tr["cam"], "lab": tr["lab"], "est": "origen", "o_zona": z0, "t_o": t0, "o_oid": oid,
                             "d_zona": None, "t_d": None, "d_oid": None}
        tr["cad"], tr["org"] = cid, None

    def _entra(self, e, tr, oid, z, t):
        cam, lab = tr["cam"], tr["lab"]
        c = self._cadena(e, tr)
        if c is not None and c["est"] == "dest" and c["o_oid"] == oid and c["d_oid"] != oid and z == c["d_zona"] \
                and 0 < t - c["t_o"] <= self.ventana:
            # el origen de la cadena cambia de zona por si mismo: ese cruce de un solo id manda sobre el emparejamiento por tiempos
            otro = e["tramos"].get(c["d_oid"])
            if otro and otro.get("org") and otro.get("cad") == tr["cad"]:
                nuevo_id = c["d_oid"]
                self._libera_destino(e, c, otro, nuevo_id)
                c.update(est="dest", d_zona=z, t_d=t, d_oid=oid)
                return
        if c is not None and c["est"] == "origen" and c["o_oid"] == oid:       # el mismo objeto pasa a la otra zona
            if z != c["o_zona"] and 0 < t - c["t_o"] <= self.ventana:
                c.update(est="dest", d_zona=z, t_d=t, d_oid=oid)
                return
            c["est"] = "descartada"                                           # fuera de ventana o sin orden
            self.db.contar("accesos_fuera_de_ventana")
            c = None
        elif c is not None:
            return                                                             # ya tiene destino: no se vuelve a encadenar
        par = self.zonas[(cam, z)]["par"]
        # 1) este objeto es el destino de un origen abierto (otra zona del par, aparecio antes, dentro de la ventana); si el objeto de origen
        #    sigue en el origen despues de esto se trata en `tick` (eran dos objetos distintos)
        cand = [(cc["t_o"], cid) for cid, cc in e["cadenas"].items()
                if cc["est"] == "origen" and cc["cam"] == cam and cc["lab"] == lab and cc["o_zona"] == par
                and 0 < t - cc["t_o"] <= self.ventana]
        if cand:
            cc = e["cadenas"][min(cand)[1]]
            cc.update(est="dest", d_zona=z, t_d=t, d_oid=oid)
            tr["cad"] = min(cand)[1]
            tr["org"] = [z, t]                 # por si este objeto era en realidad el origen de otro cruce (ver `_libera_destino`)
            return
        # 2) este objeto aparece en la zona de origen de un cruce ya hecho y el destino ya no se ve: el cruce se deshace (rebote)
        for cid, cc in e["cadenas"].items():
            if (cc["est"] == "dest" and cc["cam"] == cam and cc["lab"] == lab and cc["o_zona"] == z and cc["d_oid"] != oid
                    and 0 < t - cc["t_d"] <= self.ventana and not self._sigue_en(e, cc["d_oid"], cc["d_zona"], t)):
                cc["est"] = "cancelada"
                self.db.contar("accesos_cancelados")
                self.log("acceso_cancelado", motivo="regreso_otro_id", id=oid)
                break
        # 3) origen de un posible cruce
        self._nueva(e, tr, oid, z, t)

    # ---- reloj ----
    def tick(self, ahora):
        """Cierra lo vencido: devuelve los registros listos [{clave, camara, sentido, t, sub_label}] y descarta lo caducado."""
        e = self._carga()
        listos, cambio = [], False
        for cid, c in list(e["cadenas"].items()):
            if c["est"] == "origen" and ahora - c["t_o"] > self.ventana:
                del e["cadenas"][cid]
                cambio = True
            elif c["est"] in ("cancelada", "descartada"):
                del e["cadenas"][cid]
                cambio = True
            elif c["est"] == "dest" and ahora - c["t_d"] >= self.ventana:
                d = e["tramos"].get(c["d_oid"]) or {}
                o = e["tramos"].get(c["o_oid"]) or {}
                if d and (d.get("ult") not in (None, c["d_zona"])):          # el destino dejo de ser la zona actual
                    self.db.contar("accesos_cancelados")
                    del e["cadenas"][cid]
                    cambio = True
                    continue
                if o and c["o_oid"] != c["d_oid"] and o.get("ult") == c["o_zona"] and o.get("visto", 0) > c["t_d"] + 1e-9:
                    self.db.contar("accesos_cancelados")                       # el origen sigue visto en su zona: eran dos objetos
                    self.log("acceso_cancelado", motivo="origen_sigue_en_su_zona", id=c["o_oid"])
                    del e["cadenas"][cid]
                    cambio = True
                    continue
                # la clave lleva el instante del cruce (t_d entero): un mismo id que cruza dos veces da dos claves; el reenvio del mismo cruce
                # (mismo frame_time) da la misma
                listos.append({"clave": "acceso|%s|%s|%s|%s>%s|%d" % (c["cam"], c["o_oid"], c["d_oid"], c["o_zona"], c["d_zona"], int(c["t_d"])),
                               "camara": c["cam"], "t": c["t_d"], "sub_label": d.get("sub"),
                               "sentido": "entrada" if self._tipo(c["cam"], c["o_zona"]) == "exterior" else "salida"})
                c["est"] = "emitida"
                del e["cadenas"][cid]
                cambio = True
        for oid, tr in list(e["tramos"].items()):
            viejo = ahora - tr["visto"] > (2 * self.ventana + 60 if not tr["vivo"] else 3600)
            if viejo and not any(c["o_oid"] == oid or c["d_oid"] == oid for c in e["cadenas"].values()):
                del e["tramos"][oid]
                cambio = True
        if cambio:
            self._guarda(e)
        return sorted(listos, key=lambda r: (r["t"], r["clave"]))

    def estado(self):
        e = self._carga()
        return {"tramos": len(e["tramos"]), "cadenas": len(e["cadenas"])}
