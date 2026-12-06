# Modelo de ramas (repo camaras)

Este documento describe cómo se promueve el código del repo `camaras` (proyecto Compose `condo_cam`; servicios propios desplegables: `conector` y `proxy_cam`). El repo hermano `oficina` tiene su propio `RAMAS.md`.

| Rama | Rol |
|---|---|
| `main` | Producción. Solo se actualiza con un PR desde `staging` (o `hotfix/*`). |
| `staging` | Preproducción. Se valida en las VM de D4 antes de pasar a `main`. |
| `feature/*` | Trabajo diario. Siempre nace de `staging`. |
| `hotfix/*` | Corrección urgente. Nace de `main`. |

## Flujo

1. `feature/*` abre un PR hacia `staging`; corre el workflow `pipeline-staging.yml`.
2. Con el PR en verde y fusionado, se valida en staging (VM de D4).
3. Se abre un PR `staging` -> `main`; corre `pipeline-produccion.yml` y se exige aprobación humana en el entorno protegido «produccion» de GitHub.
4. Aprobado y fusionado, se despliega **localmente** con `devsecops/despliega.sh <servicio>` (`conector` o `proxy_cam`).
5. Si el servicio no queda sano, `despliega.sh` invoca `devsecops/rollback.sh <servicio>`; también se puede ejecutar a mano.
6. Hotfix: `hotfix/*` desde `main`, PR a `main` y, después, merge de `main` de vuelta a `staging`.

## Diagrama 1: historial de ramas

```mermaid
gitGraph
   commit id: "base"
   branch staging
   checkout staging
   commit id: "staging inicial"
   branch feature/conector-cola
   checkout feature/conector-cola
   commit id: "cambio en conector"
   commit id: "pruebas unitarias"
   checkout staging
   merge feature/conector-cola id: "PR a staging"
   commit id: "validado en VM D4" tag: "staging OK"
   checkout main
   merge staging id: "PR a main" tag: "produccion"
   branch hotfix/proxy-cam
   checkout hotfix/proxy-cam
   commit id: "correccion urgente"
   checkout main
   merge hotfix/proxy-cam id: "PR hotfix a main"
   checkout staging
   merge main id: "hotfix de vuelta a staging"
```

## Diagrama 2: pipeline por rama

```mermaid
flowchart TD
    A["PR de feature/* a staging<br/>pipeline-staging.yml"] --> G1
    P["PR de staging a main<br/>pipeline-produccion.yml"] --> G1

    subgraph CTRL["Controles automaticos (mismas etapas en ambos workflows)"]
        G1["Gitleaks<br/>secretos"] --> G2["Semgrep<br/>SAST"]
        G2 --> G3["Trivy<br/>vulnerabilidades CRITICAL (fs e imagen propia)"]
        G3 --> G4["check_policy.py<br/>politica del compose"]
        G4 --> G5["Pruebas<br/>unitarias del conector"]
    end

    G5 --> R{"Algun control en rojo?"}
    R -- "si" --> B["Bloquea el PR<br/>no se puede fusionar"]
    B --> FIX["Corregir en la rama y volver a empujar"]
    FIX --> A
    R -- "no" --> V{"Destino del PR"}
    V -- "staging" --> S["Merge a staging<br/>validacion manual en las VM de D4"]
    V -- "main" --> H["Aprobacion humana<br/>entorno protegido produccion"]
    H --> M["Merge a main"]
    M --> D["Despliegue local<br/>devsecops/despliega.sh conector o proxy_cam"]
    D --> OK{"Servicio sano con --wait?"}
    OK -- "si" --> FIN["Produccion actualizada"]
    OK -- "no" --> RB["rollback.sh<br/>vuelve a la imagen anterior registrada"]
```

## Diagrama 3: promoción staging a producción

```mermaid
sequenceDiagram
    actor Aut as Autor (desarrollador y aprobador)
    participant GH as GitHub (PR y Actions)
    participant ENV as Entorno produccion
    participant VM as VM de D4 (staging)
    participant LOC as Equipo local de produccion

    Aut->>GH: PR feature/* hacia staging
    GH->>GH: pipeline-staging.yml (escaneos, politica, pruebas)
    GH-->>Aut: checks en verde
    Aut->>GH: merge a staging
    Aut->>VM: despliega.sh y validacion manual
    VM-->>Aut: resultado de la validacion
    Aut->>GH: PR staging hacia main
    GH->>GH: pipeline-produccion.yml (escaneos, politica, pruebas)
    GH->>ENV: solicita aprobacion
    ENV-->>Aut: revision pendiente
    Aut->>ENV: aprueba
    ENV-->>GH: aprobado
    Aut->>GH: merge a main
    Aut->>LOC: git pull de main y devsecops/despliega.sh servicio
    alt servicio sano
        LOC-->>Aut: despliegue de servicio sano
    else falla el --wait
        LOC->>LOC: rollback.sh servicio
        LOC-->>Aut: ROLLBACK OK
    end
```

## Qué hacen `despliega.sh` y `rollback.sh` en este repo

- `devsecops/despliega.sh <conector|proxy_cam>`: lee la imagen del servicio en `compose.yaml` (proyecto `condo_cam`), guarda el ID de la imagen vigente en `cache/anterior/<servicio>` y en `devsecops/entorno/imagenes_registradas.log`, reconstruye y levanta solo ese servicio con `up -d --no-deps --wait` (espera `ESPERA`, 60 s por defecto). Si no queda sano, ejecuta `rollback.sh`. No toca los demás contenedores.
- `devsecops/rollback.sh <servicio>`: re-etiqueta la imagen anterior registrada y recrea el servicio con `--force-recreate --wait`. Falla si no hay imagen anterior registrada o si ya no existe localmente.
- El despliegue es **local** (no lo ejecuta GitHub Actions): el pipeline autoriza, el autor despliega con `despliega.sh` (CD manual o semiautomático, decisión del autor del 2026-12-06).

## Pruebas por etapa

Comandos que ejecuta o replica el pipeline (sin Docker salvo los escáneres efímeros):

```bash
devsecops/pipeline.sh paso1                                                    # Gitleaks, Semgrep, Trivy y política
python3 devsecops/politica/check_policy.py                                     # 0 incumplimientos
bash pruebas/pipeline/caso_politica.sh                                         # casos negativos sobre copias descartables (solo local, NO corre en CI)
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s pruebas/unitarias    # pruebas unitarias del conector (sin Docker)
```

Lo que **no** corre en CI: levantar el stack completo, Frigate (detección con GPU/CPU), MQTT real ni el guion de `pruebas/distribuido/`. Eso se valida a mano en las VM de D4.

## Configuración en GitHub (hecha el 2026-12-06)

> Estos pasos los hizo el autor a mano en la web de GitHub y **ya están configurados** en este repo: `main` protegida (exige PR) y entorno «produccion» con revisor requerido. Se usaron en el PR n.º 2 (2026-12-06): el pipeline de producción se detuvo en «Aprobación humana» hasta que el autor aprobó en el entorno. Los pasos siguientes quedan como referencia para reproducir la configuración.

1. **Protección de `main` y de `staging`** (Settings > Branches > Add branch protection rule, una regla por rama):
   - Require a pull request before merging (PR obligatorio).
   - Require status checks to pass before merging, marcando los checks de las etapas del workflow que corresponda: en `staging`, los de `pipeline-staging.yml` (Gitleaks, Semgrep, Trivy, política, pruebas); en `main`, los de `pipeline-produccion.yml`. Los nombres exactos de los jobs aparecen en la lista de GitHub después de la primera ejecución de cada workflow.
   - Require branches to be up to date before merging.
   - Do not allow bypassing the above settings (incluye administradores).
   - Sin push directo: no marcar «Allow specific actors to bypass» ni permitir pushes a la rama.
   - Force-push y borrado de la rama: dejar desactivados (Allow force pushes y Allow deletions sin marcar).
2. **Entorno «produccion»** (Settings > Environments > New environment, nombre `produccion`):
   - Required reviewers: agregar al autor (único revisor disponible, ver límites).
   - Opcional: Deployment branches restringido a `main`.
   - El job de producción de `pipeline-produccion.yml` debe declarar `environment: produccion` para que GitHub pida la aprobación.

## Comandos git

Promoción normal:

```bash
git switch staging && git pull --ff-only
git switch -c feature/mi-cambio
# ... trabajo y commits ...
git push -u origin feature/mi-cambio
gh pr create --base staging --head feature/mi-cambio       # corre pipeline-staging.yml

# tras fusionar y validar en las VM de D4:
gh pr create --base main --head staging                    # corre pipeline-produccion.yml; pide aprobación en «produccion»

# tras fusionar el PR a main, en el equipo de producción:
git switch main && git pull --ff-only
devsecops/despliega.sh conector        # o proxy_cam
devsecops/rollback.sh conector         # solo si hace falta revertir a mano
```

Hotfix:

```bash
git switch main && git pull --ff-only
git switch -c hotfix/descripcion
# ... corrección y commit ...
git push -u origin hotfix/descripcion
gh pr create --base main --head hotfix/descripcion         # mismos controles y misma aprobación

# después de fusionar, devolver el arreglo a staging (mediante PR si staging está protegida):
git switch staging && git pull --ff-only
git switch -c sync/main-a-staging
git merge main
git push -u origin sync/main-a-staging
gh pr create --base staging --head sync/main-a-staging
```

## Límites

- **Un solo actor:** el autor es a la vez desarrollador y aprobador. La aprobación humana del entorno «produccion» deja un registro y obliga a una pausa, pero no es una separación de funciones real.
- **CI parcial:** el CI no levanta el stack ni Frigate/GPU; solo escanea, aplica la política y corre las pruebas unitarias. El comportamiento integrado se comprueba a mano en las VM de D4.
- **Los controles verifican, no garantizan:** un pipeline en verde significa que no se detectó nada con estas herramientas y reglas, no que el sistema sea seguro. Trivy local necesita su base de vulnerabilidades en el volumen `condo_cam_trivy_cache` (descargada el 2026-12-04; caduca y hay que renovarla); en CI el runner la descarga en cada corrida. Las imágenes de terceros no se escanean en `paso1` ni en CI (solo con `trivy-terceros`, no ejecutado).
- **Despliegue local y sin imagen anterior no hay rollback:** `rollback.sh` depende de que exista la imagen previa registrada en `cache/anterior/`.
- **Alcance de los datos:** datos sintéticos, una laptop; cualquier cifra no es extrapolable al servidor del condominio (ver `LIMITES.md`).
