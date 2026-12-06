# Revisión humana de Semgrep (D4, camaras): `condo.secreto-en-codigo`

Semgrep marca 2 hallazgos MEDIA de `condo.secreto-en-codigo`. Los clasificó el agente que ejecutó el pipeline D4 tras leer las líneas;
**la confirmación final la dio el autor el 2026-12-06** (ver la línea final).

| # | Archivo:línea | Propuesta | Motivo |
|---|---|---|---|
| 1 | `pruebas/unitarias/test_clip_api.py:18` | Falso positivo (literal de prueba) | Asigna el literal sintético `tok-prueba-del-servicio` a una variable de la prueba; no es un token real ni sale de `secrets/`; Gitleaks (árbol e historial) no encuentra fugas |
| 2 | `pruebas/unitarias/test_correccion_b.py:18` | Falso positivo (literal de prueba) | Mismo literal sintético en otra prueba unitaria |

**Confirmado por el autor:** que `tok-prueba-del-servicio` no coincide con ningún valor de `secrets/token_clip_servicio` (el token real es aleatorio, generado por `scripts/gen_secrets.sh`).

Confirmado por el autor (Andrés Fidel Rada Rojas), 2026-12-06.
