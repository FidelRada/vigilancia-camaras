"""Reproductor determinista del defecto «b190» de T6.5 (Fase 6, repeticion). SIN contenedores: motor real + reloj virtual + una API de
eventos local con la misma logica que `sim_server.py` (se registra cada mensaje reproducido, llegue o no al conector).

Hipotesis que verifica: con la caida del broker el SIMULADOR (cliente MQTT, QoS 0) tarda ~15 s en reconectar tras volver el broker y pierde
todo lo que publica mientras tanto; a un objeto cuyo `new` y `update` caen en ese hueco pero cuyo `end` llega ya despues, el conector solo
le ve el `end` (sin `new`). El motor lo abre como «tardio», no entra a sus zonas (en `end` no se procesan), lo cierra de inmediato y lo marca
`procesados.fin=1`: sin incidencia y, como ya figura procesado, la reconciliacion tampoco lo recupera.

Uso: python3 repro_b190.py [--hueco-desde 15] [--hueco-hasta 45]   (codigo de salida 1 si pierde objetos: el defecto)
Cifras de un modelo sin red ni laptop de por medio: no miden rendimiento; solo la logica del motor/reconciliacion."""
import argparse
import http.server
import json
import os
import sys
import threading

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "..", "unitarias"))
import ayuda  # noqa: E402,F401  (fija sys.path para conector_condo y comun)
import escenario  # noqa: E402
from conector_condo import ingesta, reconcilia  # noqa: E402


def api_local(eventos):
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            cuerpo = json.dumps(sorted(eventos.values(), key=lambda e: e["start_time"])).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)

        def log_message(self, *a):
            pass
    s = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def registra_api(eventos, a):
    """Misma logica que sim_server.reproduce: el evento entra a la API aunque el mensaje MQTT se pierda."""
    e = eventos.setdefault(a["id"], {"id": a["id"], "camera": a["camera"], "label": a["label"], "start_time": a["start_time"],
                                     "end_time": None, "zones": [], "has_snapshot": False, "has_clip": False,
                                     "false_positive": False, "data": {"top_score": 0, "type": "object"}})
    e["top_score"] = e["data"]["top_score"] = max(e["data"]["top_score"], a.get("top_score", 0))
    e["zones"] = sorted(set(e["zones"]) | set(a.get("current_zones", [])))
    e["has_snapshot"] = e["has_snapshot"] or a.get("has_snapshot", False)
    e["has_clip"] = e["has_clip"] or a.get("has_clip", False)
    e["end_time"] = a.get("end_time", e["end_time"])


def corre(desde, hasta, escenario_id="ESC-24", verbose=True):
    esc = ayuda.escenarios()[escenario_id]
    esperadas = esc["esperado"]["incidencias"]
    db, mot, rel = ayuda.nuevo()
    msgs = escenario.mensajes(esc, "2033-01-01", "rep-")
    base = msgs[0][1]["after"]["frame_time"] - msgs[0][0]
    eventos = {}
    perdidos_mqtt, entregados = 0, 0
    solo_end = set()
    vistos_new = set()
    s, i = 0, 0
    tmax = max(t for t, _ in msgs) + 20
    while s <= tmax:
        while i < len(msgs) and msgs[i][0] <= s:
            t, m = msgs[i]
            i += 1
            registra_api(eventos, m["after"])
            if desde <= t < hasta:               # el simulador esta desconectado: el mensaje no llega al conector
                perdidos_mqtt += 1
                continue
            oid = m["after"]["id"]
            if m["type"] == "new":
                vistos_new.add(oid)
            elif m["type"] == "end" and oid not in vistos_new:
                solo_end.add(oid)
            rel.t = base + t
            ingesta.ingiere(db, mot, rel, "frigate/events", json.dumps(m).encode())
            entregados += 1
        rel.t = base + s
        mot.tick(rel.t)
        s += 1
    srv = api_local(eventos)
    url = "http://127.0.0.1:%d" % srv.server_address[1]
    for _ in range(2):                           # la reconciliacion de reconexion y la periodica
        reconcilia.reconcilia(db, mot, url)
        for k in range(30):
            rel.t += 1
            mot.tick(rel.t)
    srv.shutdown()
    claves = {r["clave"].split("|")[0] for r in db.con.execute("SELECT clave FROM cola WHERE tipo='creacion'")}
    ids = {a["after"]["id"] for _, a in msgs}
    perdidas = sorted(ids - claves)
    cerrados_sin_inc = [p for p in perdidas if db.con.execute("SELECT fin FROM procesados WHERE id=?", (p,)).fetchone()]
    if verbose:
        print("hueco MQTT [%s, %s) s: %d mensajes perdidos, %d entregados; objetos que solo vieron el `end`: %d" % (
            desde, hasta, perdidos_mqtt, entregados, len(solo_end)))
        print("esperadas=%d creadas=%d PERDIDAS=%d %s" % (esperadas, len(claves), len(perdidas), [p.split("-")[-1] for p in perdidas][:12]))
        print("de ellas procesadas y cerradas sin incidencia: %d | solo-end que quedaron perdidos: %d de %d" % (
            len(cerrados_sin_inc), len(set(perdidas) & solo_end), len(solo_end)))
    return perdidas, solo_end


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hueco-desde", type=float, default=15.0)
    ap.add_argument("--hueco-hasta", type=float, default=45.0)
    a = ap.parse_args()
    perdidas, _ = corre(a.hueco_desde, a.hueco_hasta)
    sys.exit(1 if perdidas else 0)


if __name__ == "__main__":
    main()
