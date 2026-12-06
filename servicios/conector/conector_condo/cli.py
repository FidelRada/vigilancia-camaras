"""Operacion local del conector (se ejecuta con `docker exec`): estado, reanudar, reintentar_fallidos, libro (exporta JSON), reset (solo pruebas; no toca el libro)."""
import json
import os
import sys
import time

from . import almacen


def main(argv):
    db = almacen.Almacen(os.environ.get("DB", "/data/conector.db"))
    cmd = argv[0] if argv else "estado"
    if cmd == "reanudar":
        db.con.execute("DELETE FROM meta WHERE k='cola_detenida'")
        print("cola reanudada")
    elif cmd == "reintentar_fallidos":
        n = 0
        for f in db.con.execute("SELECT * FROM fallidos ORDER BY seq").fetchall():
            db.con.execute("INSERT INTO cola(modelo,metodo,tipo,clave,cuerpo,foto_de,creado) VALUES(?,?,?,?,?,?,strftime('%s','now'))",
                           (f["modelo"], f["metodo"], f["tipo"], f["clave"], f["cuerpo"], f["foto_de"]))
            db.con.execute("DELETE FROM fallidos WHERE seq=?", (f["seq"],))
            n += 1
        print("fallidos devueltos a la cola:", n)
    elif cmd == "libro":
        # Exporta el libro externo de borrados en JSON (T3.7); `--reaplicables` deja solo lo que debe reaplicarse al restaurar.
        print(json.dumps({"libro": db.libro(reaplicables="--reaplicables" in argv), "exportado": time.time()},
                         ensure_ascii=False, indent=1))
    elif cmd == "reset":
        db.reinicia()
        try:
            os.remove(os.environ.get("ALERTAS", "/data/alertas.json"))
        except OSError:
            pass
        print("estado reiniciado (solo pruebas)")
    else:
        print(json.dumps({"cola": db.tam_cola(), "fallidos": db.tam_fallidos(), "detenida": db.meta("cola_detenida")}))


if __name__ == "__main__":
    main(sys.argv[1:])
