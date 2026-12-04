# Revision humana pendiente (camaras)

Semgrep, 2026-11-28, sobre el arbol copiado de mvp2 (c0b117f). El resultado es el MISMO que da mvp2 con las mismas reglas: no hay regresion por la separacion.
- ALTA `condo.sql-por-concatenacion` en `servicios/conector/conector_condo/almacen.py:62` (`libro()`): el SQL se arma solo con literales fijos del codigo (`WHERE resultado IN (...)`), sin datos externos. Falso positivo conocido; pendiente de confirmar por el autor.
- MEDIA `condo.secreto-en-codigo` (2) en pruebas unitarias: literales sinteticos de prueba, distintos de los secretos reales.

Hallazgos de la corrida (se acumulan abajo):
- [2026-11-28] Semgrep MEDIA devsecops.politica.semgrep.condo.secreto-en-codigo /src/pruebas/unitarias/test_clip_api.py:18: Posible secreto literal asignado en el codigo; leerlo de un archivo secreto. (pendiente de revision humana)
- [2026-11-28] Semgrep MEDIA devsecops.politica.semgrep.condo.secreto-en-codigo /src/pruebas/unitarias/test_correccion_b.py:18: Posible secreto literal asignado en el codigo; leerlo de un archivo secreto. (pendiente de revision humana)
- [2026-12-04] Semgrep MEDIA devsecops.politica.semgrep.condo.secreto-en-codigo /src/pruebas/unitarias/test_clip_api.py:18: Posible secreto literal asignado en el codigo; leerlo de un archivo secreto. (pendiente de revision humana)
- [2026-12-04] Semgrep MEDIA devsecops.politica.semgrep.condo.secreto-en-codigo /src/pruebas/unitarias/test_correccion_b.py:18: Posible secreto literal asignado en el codigo; leerlo de un archivo secreto. (pendiente de revision humana)
