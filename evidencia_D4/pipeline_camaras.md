# Pipeline DevSecOps local, repo camaras (paso 1)

- Fecha: 2026-12-04 (corrida 07:07 -04:00)
- Commit: 2ffa807 (rama feature/d4-vm)
- Comando: `devsecops/pipeline.sh paso1`, ejecutado por etapas (ver "Desviaciones"): `scripts/perfil.sh pipeline`, `pipeline.sh gitleaks`, `pipeline.sh semgrep`, `pipeline.sh politica`. Trivy no se ejecutó.
- Verificaciones previas: RAM disponible ~11,3 GiB; disco libre 129 GiB; sin contenedores `condo_cam_*` ni `condo_ofi_*`. El único cerrojo flock es `.pila.lock`, que toma `scripts/perfil.sh` (sin otro proceso en espera).
- Duración: ~5 s (perfil + Gitleaks + Semgrep); la política, un par de segundos más.
- Salida cruda: `evidencia_D4/pipeline_camaras_salida.txt`.

## Resultado por etapa

| Etapa | Resultado | Cifras |
|---|---|---|
| Perfil pipeline | OK | configuración válida, pila apagada |
| Gitleaks, árbol | OK | ~5,22 MB escaneados, 0 fugas |
| Gitleaks, historial | OK | 11 commits, 0 fugas |
| Semgrep | FALLA (política: 1 ALTA) | 1 ALTA, 2 MEDIA, 0 errores de ejecución |
| Trivy fs | NO EJECUTADA | falta el volumen `condo_cam_trivy_cache` |
| Trivy imagen `condo_cam_conector:0.3.0` | NO EJECUTADA | mismo motivo |
| check_policy | OK | 0 incumplimientos |

`paso1` completo se habría detenido en Semgrep (etapa 2 de 4) por la ALTA. La política se corrió aparte para el panorama completo.

## Hallazgos de Semgrep (sin valores secretos)

- ALTA `condo.sql-por-concatenacion`: `servicios/conector/conector_condo/almacen.py:62`. El SQL se completa solo con un literal fijo del código; no entra dato externo (ya anotado en `revision_humana.md`). Pendiente de decisión humana.
- MEDIA `condo.secreto-en-codigo`: 2 hallazgos, `pruebas/unitarias/test_clip_api.py:18` y `pruebas/unitarias/test_correccion_b.py:18`. Literales sintéticos de prueba.
- Los medios los escribió el script en `revision_humana.md` (archivo versionado; queda modificado en el árbol, +2 líneas, sin commit). Cuenta por regla: `secreto-en-codigo` = 2.

## Trivy

- Base de vulnerabilidades: no disponible. `docker volume ls` no muestra `condo_cam_trivy_cache` (solo existe `condo_mvp2_trivy_cache`, de otro proyecto, que no se tocó). No se descargó nada ni se creó el volumen (`docker run -v` y `compose run` lo habrían creado vacío). Fecha UpdatedAt/DownloadedAt: no disponible.
- El README del repo ya dice que la base queda para D2/D3.

## Límites

- Trivy (fs e imagen propia) no se ejecutó: no hay evidencia de vulnerabilidades CRITICAL en dependencias ni en la imagen del conector.
- `IMAGENES_TERCEROS` en este `pipeline.sh` SÍ incluye `ghcr.io/blakeblackshear/frigate:0.18.2` y `bluenviron/mediamtx:1.21.2-ffmpeg` (junto con caddy y mosquitto), a diferencia de lo supuesto en la consigna. Aun así `paso1` no las escanea: solo se escanean con `pipeline.sh trivy-terceros`, que no se corrió (sin base). Las imágenes de terceros quedan sin análisis en esta corrida.
- No se reconstruyó la imagen del conector (se usó la existente `condo_cam_conector:0.3.0`, `paso1` la construiría).
- Gitleaks usa `--redact`; Semgrep excluye `evidencia`, `entorno`, `secrets`, `cache` y `.git`. Los controles verifican, no garantizan.
- `.github/workflows/` y `RAMAS.md` (escritos por otros agentes) no existían todavía en el momento del escaneo; no aparecen en los resultados.
- No se corrigió código, no hubo commit ni cambio de rama.

## Segunda corrida (tras corrección)

- Fecha: 2026-12-04 (09:53 -04:00, según la salida cruda). Rama `feature/d4-vm`, sin commit. Comando: `devsecops/pipeline.sh paso1` completo (construye la imagen propia sin arrancar contenedores). Salida cruda: `pipeline_camaras_salida.txt` (sección «SEGUNDA CORRIDA»).
- Corrección: `almacen.py`, método `libro`, con dos consultas SQL constantes completas (sin concatenar). Pruebas unitarias del conector: **174 OK** (`python3 -I -m unittest discover -s pruebas/unitarias`, 45 s).
- Base de Trivy descargada para esta corrida (`--download-db-only` en el volumen `condo_cam_trivy_cache`, misma imagen `aquasec/trivy:0.76.0` del servicio `trivy`): **UpdatedAt=2026-12-04T07:08:40Z, DownloadedAt=2026-12-04T11:14:09Z**.
- Duración: `paso1` ~8 s (imagen en caché de build).

| Etapa | Resultado | Cifras |
|---|---|---|
| Perfil pipeline | OK | pila apagada |
| Gitleaks, árbol | OK | ~5,25 MB, 0 fugas |
| Gitleaks, historial | OK | 11 commits, 0 fugas |
| Semgrep | OK | 0 ALTA, 2 MEDIA, 0 errores de ejecución |
| Trivy fs (CRITICAL con corrección) | OK | 0; no había archivos con dependencias analizables («Not scanned») |
| Trivy imagen `condo_cam_conector:0.3.0` | OK | 0 CRITICAL (debian 12.15: 0; pip 25.0.1: 0) |
| check_policy | OK | 0 incumplimientos |
| Trivy terceros | NO EJECUTADA | pendiente: escaneo de terceros por separado, con `trivy image` contra el daemon o en CI (el `docker save` de Frigate a tar de varios GB se considera causa probable del cuelgue de la máquina) |

- Las 2 MEDIA (`condo.secreto-en-codigo`, tests con el literal `tok-prueba-del-servicio`) se anotan como falsos positivos propuestos en `devsecops/politica/revision_secretos_d4.md`; la confirmación es del autor. `revision_humana.md` queda modificado (+2 líneas, el script agrega en cada corrida).
- CVE críticas con corrección: ninguna. No se crearon excepciones.
- Límites: los escaneos verifican, no garantizan; las imágenes de terceros siguen sin análisis.
