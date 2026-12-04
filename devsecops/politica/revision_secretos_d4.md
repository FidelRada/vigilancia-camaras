# Revisión humana de Semgrep (D4, camaras): `condo.secreto-en-codigo`

Semgrep marca 2 hallazgos MEDIA de `condo.secreto-en-codigo`. Los clasificó el agente que ejecutó el pipeline D4 tras leer las líneas;
**la confirmación final es del autor y no está dada**.

| # | Archivo:línea | Propuesta | Motivo |
|---|---|---|---|
| 1 | `pruebas/unitarias/test_clip_api.py:18` | Falso positivo (literal de prueba) | Asigna el literal sintético `tok-prueba-del-servicio` a una variable de la prueba; no es un token real ni sale de `secrets/`; Gitleaks (árbol e historial) no encuentra fugas |
| 2 | `pruebas/unitarias/test_correccion_b.py:18` | Falso positivo (literal de prueba) | Mismo literal sintético en otra prueba unitaria |

**Pendiente del autor:** confirmar que `tok-prueba-del-servicio` no coincide con ningún valor de `secrets/token_clip_servicio` (el token real es aleatorio, generado por `scripts/gen_secrets.sh`).
