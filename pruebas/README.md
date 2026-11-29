# pruebas (repo camaras)
- `unitarias/`: sin Docker. `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s pruebas/unitarias` (las rutas parten de la raiz del repo).
  `test_borrados` verifica ademas que la lista blanca de identificadores coincida con la del modulo de Odoo del repo hermano `../oficina`
  (o `ODOO_MODULO_DIR`); si no lo encuentra, ese caso se omite (skip).
- `evaluacion/`: solo los modulos que usan las pruebas unitarias (reglas de accesos, reproduccion b190, verdad de terreno).
- `pipeline/caso_politica.sh`: casos negativos de `check_policy.py` sobre copias descartables.
- `distribuido/`: guion de la prueba del enlace (D2): ver `distribuido/README.md`. No se ejecuta en D0/D1.
