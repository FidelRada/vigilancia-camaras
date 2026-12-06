"""Almacen SQLite (modo WAL) del conector: estado de objetos, cola de salida, fallidos, rechazados, hechos y latencia.

Todo el estado esta en disco (volumen /data): tras `kill -9` se recupera. Una conexion por hilo.
"""
import json
import sqlite3
import threading
import time

ESQUEMA = """
CREATE TABLE IF NOT EXISTS objetos(id TEXT PRIMARY KEY, datos TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS procesados(id TEXT PRIMARY KEY, inicio REAL, fin INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS hechos(clave TEXT PRIMARY KEY, datos TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS incidencias(clave TEXT PRIMARY KEY, obj_id TEXT, regla TEXT, creado REAL, enviado_max REAL, cerrada INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS cola(seq INTEGER PRIMARY KEY AUTOINCREMENT, modelo TEXT, metodo TEXT, tipo TEXT, clave TEXT,
  cuerpo TEXT NOT NULL, foto_de TEXT, intentos INTEGER DEFAULT 0, proximo REAL DEFAULT 0, creado REAL,
  t0 REAL, t1 REAL, t2 REAL);
CREATE TABLE IF NOT EXISTS fallidos(seq INTEGER PRIMARY KEY, modelo TEXT, metodo TEXT, tipo TEXT, clave TEXT, cuerpo TEXT,
  motivo TEXT, codigo INTEGER, intentos INTEGER, fallido_en REAL, foto_de TEXT);
CREATE TABLE IF NOT EXISTS rechazados(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, motivo TEXT, tema TEXT, payload TEXT);
CREATE TABLE IF NOT EXISTS contadores(nombre TEXT PRIMARY KEY, valor INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS entregas(clave TEXT, tipo TEXT, t0 REAL, t1 REAL, t2 REAL, t3 REAL, t4 REAL, t5 REAL, origen TEXT);
CREATE TABLE IF NOT EXISTS actividades(seq INTEGER PRIMARY KEY AUTOINCREMENT, cuerpo TEXT, intentos INTEGER DEFAULT 0, proximo REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS accesos_emitidos(clave TEXT PRIMARY KEY, ts REAL);
CREATE TABLE IF NOT EXISTS libro_borrados(id INTEGER PRIMARY KEY AUTOINCREMENT, evidencia TEXT, motivo TEXT, fecha REAL);
CREATE TABLE IF NOT EXISTS libro_borrados_v2(id INTEGER PRIMARY KEY AUTOINCREMENT, orden_id INTEGER, incidencia_id INTEGER,
  frigate_id TEXT NOT NULL, motivo TEXT, estado_final TEXT, resultado TEXT NOT NULL, fecha REAL NOT NULL, detalle TEXT,
  legacy_id INTEGER UNIQUE, UNIQUE(orden_id, frigate_id, resultado));
CREATE TABLE IF NOT EXISTS borrado_orden(orden_id INTEGER PRIMARY KEY, incidencia_id INTEGER, motivo TEXT, estado_final TEXT,
  refs TEXT NOT NULL, hechos TEXT NOT NULL DEFAULT '{}', intentos INTEGER DEFAULT 0, proximo REAL DEFAULT 0,
  resultado TEXT, ultimo_error TEXT, creado REAL);
"""


class Almacen:
    def __init__(self, ruta):
        self.ruta = ruta
        self._local = threading.local()
        self.con.executescript(ESQUEMA)
        self._migra_fallidos()
        self._migra_libro()

    def _migra_fallidos(self):
        """Bases creadas antes de conservar la foto: agrega `fallidos.foto_de` (idempotente)."""
        cols = [r["name"] for r in self.con.execute("PRAGMA table_info(fallidos)")]
        if "foto_de" not in cols:
            self.con.execute("ALTER TABLE fallidos ADD COLUMN foto_de TEXT")

    def _migra_libro(self):
        """T3.7: copia las filas de `libro_borrados` (v1, insuficiente para restaurar) a `libro_borrados_v2` sin perder ni duplicar
        (INSERT OR IGNORE sobre legacy_id UNIQUE): es idempotente aunque el arranque se interrumpa (kill -9) a mitad."""
        self.con.execute(
            "INSERT OR IGNORE INTO libro_borrados_v2(frigate_id,motivo,resultado,fecha,detalle,legacy_id) "
            "SELECT COALESCE(evidencia,''),motivo,'migrado',COALESCE(fecha,0),'fila de libro_borrados v1',id FROM libro_borrados")

    # ---- libro externo de borrados (T3.7): nunca lo toca reinicia() ----
    def libro_anota(self, orden_id, incidencia_id, frigate_id, motivo, estado_final, resultado, detalle=""):
        """True si inserto la fila; False si ya existia (misma orden, id y resultado: idempotente tras un kill -9)."""
        c = self.con.execute(
            "INSERT OR IGNORE INTO libro_borrados_v2(orden_id,incidencia_id,frigate_id,motivo,estado_final,resultado,fecha,detalle) "
            "VALUES(?,?,?,?,?,?,?,?)", (orden_id, incidencia_id, frigate_id, motivo, estado_final, resultado, time.time(), detalle))
        return c.rowcount > 0

    def libro(self, reaplicables=False):
        if reaplicables:
            sql = "SELECT * FROM libro_borrados_v2 WHERE resultado IN ('ejecutada','ya_inexistente','migrado') ORDER BY id"
        else:
            sql = "SELECT * FROM libro_borrados_v2 ORDER BY id"
        return [dict(r) for r in self.con.execute(sql)]

    @property
    def con(self):
        c = getattr(self._local, "con", None)
        if c is None:
            c = sqlite3.connect(self.ruta, timeout=30, isolation_level=None)   # autocommit; transacciones explicitas
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=FULL")
            c.execute("PRAGMA busy_timeout=30000")
            self._local.con = c
        return c

    def tx(self):
        return _Tx(self.con)

    # ---- utilidades genericas ----
    def contar(self, nombre, n=1):
        self.con.execute("INSERT INTO contadores(nombre,valor) VALUES(?,?) ON CONFLICT(nombre) DO UPDATE SET valor=valor+?",
                         (nombre, n, n))

    def contador(self, nombre):
        r = self.con.execute("SELECT valor FROM contadores WHERE nombre=?", (nombre,)).fetchone()
        return r["valor"] if r else 0

    def meta(self, k, defecto=None):
        r = self.con.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return json.loads(r["v"]) if r else defecto

    def pon_meta(self, k, v):
        self.con.execute("INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, json.dumps(v)))

    # ---- objetos ----
    def objeto(self, oid):
        r = self.con.execute("SELECT datos FROM objetos WHERE id=?", (oid,)).fetchone()
        return json.loads(r["datos"]) if r else None

    def guarda_objeto(self, o):
        self.con.execute("INSERT INTO objetos(id,datos) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET datos=excluded.datos",
                         (o["id"], json.dumps(o)))

    def borra_objeto(self, oid):
        self.con.execute("DELETE FROM objetos WHERE id=?", (oid,))

    def objetos(self):
        return [json.loads(r["datos"]) for r in self.con.execute("SELECT datos FROM objetos")]

    def hecho(self, clave):
        r = self.con.execute("SELECT datos FROM hechos WHERE clave=?", (clave,)).fetchone()
        return json.loads(r["datos"]) if r else {"ultimo_aviso": None, "ultima_salida": None, "presencia": 0.0,
                                                  "avisado": False, "suprimidos": 0}

    def guarda_hecho(self, clave, h):
        self.con.execute("INSERT INTO hechos(clave,datos) VALUES(?,?) ON CONFLICT(clave) DO UPDATE SET datos=excluded.datos",
                         (clave, json.dumps(h)))

    # ---- cola de salida ----
    def encola(self, modelo, metodo, tipo, clave, vals, foto_de=None, t=(None, None, None)):
        self.con.execute("INSERT INTO cola(modelo,metodo,tipo,clave,cuerpo,foto_de,creado,t0,t1,t2) VALUES(?,?,?,?,?,?,?,?,?,?)",
                         (modelo, metodo, tipo, clave, json.dumps(vals), foto_de, time.time(), *t))

    def cabeza(self):
        return self.con.execute("SELECT * FROM cola ORDER BY seq LIMIT 1").fetchone()

    def tam_cola(self):
        return self.con.execute("SELECT COUNT(*) c FROM cola").fetchone()["c"]

    def tam_fallidos(self):
        return self.con.execute("SELECT COUNT(*) c FROM fallidos").fetchone()["c"]

    def rechaza(self, motivo, tema, payload):
        self.con.execute("INSERT INTO rechazados(ts,motivo,tema,payload) VALUES(?,?,?,?)",
                         (time.time(), motivo, tema, payload[:2000]))
        self.contar("rechazados")

    def reinicia(self):
        """Solo para pruebas: vacia todo el estado (CLI `reset`)."""
        for sentencia in (
                "DELETE FROM objetos", "DELETE FROM procesados", "DELETE FROM hechos", "DELETE FROM incidencias",
                "DELETE FROM cola", "DELETE FROM fallidos", "DELETE FROM rechazados", "DELETE FROM contadores",
                "DELETE FROM meta", "DELETE FROM accesos_emitidos", "DELETE FROM entregas", "DELETE FROM actividades", "DELETE FROM borrado_orden"):
            self.con.execute(sentencia)


class _Tx:
    def __init__(self, con):
        self.con = con

    def __enter__(self):
        self.con.execute("BEGIN IMMEDIATE")
        return self.con

    def __exit__(self, tipo, valor, tb):
        self.con.execute("ROLLBACK" if tipo else "COMMIT")
        return False
