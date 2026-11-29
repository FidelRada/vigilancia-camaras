import hashlib
import os
import subprocess
import sys
import tempfile
import unittest

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
GEN = os.path.join(RAIZ, "servicios", "simulador", "generador.py")


def corre(semilla):
    d = tempfile.mkdtemp()
    subprocess.run([sys.executable, GEN, "--semilla", str(semilla), "--salida", d], check=True)
    h = {}
    for f in sorted(os.listdir(d)):
        with open(os.path.join(d, f), "rb") as fh:
            h[f] = hashlib.sha256(fh.read()).hexdigest()
    return h


class TestGenerador(unittest.TestCase):
    def test_misma_semilla_mismo_hash(self):
        a, b = corre(42), corre(42)
        self.assertEqual(a, b)
        for f, h in list(a.items())[:5]:
            print("  %-16s sha256=%s" % (f, h[:16]))
        print("  %d archivos idénticos en dos ejecuciones con semilla 42" % len(a))

    def test_otra_semilla_distinto(self):
        self.assertNotEqual(corre(42), corre(7))

    def test_cinco_base_y_mas_de_veinte(self):
        import json
        d = os.path.join(RAIZ, "servicios", "simulador", "escenarios")
        esc = [json.load(open(os.path.join(d, f), encoding="utf-8")) for f in os.listdir(d)]
        self.assertEqual(sum(1 for e in esc if e["base"]), 5)
        self.assertGreaterEqual(len(esc), 20)
        for e in esc:
            self.assertIn("incidencias", e["esperado"])   # verdad de terreno
        print("  %d escenarios, 5 base, todos con verdad de terreno" % len(esc))

    def test_versionado_coincide(self):
        """Lo versionado en simulador/escenarios es lo que genera la semilla 42."""
        d = os.path.join(RAIZ, "servicios", "simulador", "escenarios")
        ver = {f: hashlib.sha256(open(os.path.join(d, f), "rb").read()).hexdigest() for f in sorted(os.listdir(d))}
        self.assertEqual(ver, corre(42))


if __name__ == "__main__":
    unittest.main(verbosity=2)
