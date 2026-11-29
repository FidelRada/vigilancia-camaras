"""Carga de config/reglas.yaml (RF-08, RNF-12) con un archivo opcional de pruebas que la sobreescribe."""
import os
import sys

sys.path.insert(0, "/app/comun")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "comun"))
import mini_yaml  # noqa: E402
from . import accesos_cfg  # noqa: E402


def _fusiona(base, extra):
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _fusiona(base[k], v)
        else:
            base[k] = v
    return base


def carga(ruta="/config/reglas.yaml", prueba="/config/prueba.yaml"):
    with open(ruta, encoding="utf-8") as f:
        cfg = mini_yaml.carga(f.read())
    if prueba and os.path.isfile(prueba):          # solo para pruebas (ignorado por git); se declara en LIMITES.md
        with open(prueba, encoding="utf-8") as f:
            _fusiona(cfg, mini_yaml.carga(f.read()))
        cfg["_prueba"] = True
    accesos_cfg.valida(cfg)                        # T4.1: una configuracion de accesos invalida detiene el arranque
    cfg.setdefault("entrega", {})
    return cfg
