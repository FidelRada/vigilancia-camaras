# devsecops (repo camaras)
`pipeline.sh` (Gitleaks, Semgrep, Trivy, política y aprobación humana; escáneres efímeros del perfil `pipeline`, sin red), `despliega.sh` y `rollback.sh` (conector o proxy_cam),
`politica/` (`check_policy.py` + `politica.yaml`, `excepciones.*` de Trivy, reglas Semgrep) y `entorno/` (registro de imágenes anteriores).
Reglas del MVP distribuido que vigila `check_policy.py`: frigate, mosquitto y conector sin `ports`; solo `proxy_cam` publica (un puerto, ligado por defecto a 127.0.0.1; en `lan` lo cambia `scripts/enlace.sh`);
imágenes por digest; redes `core` y `cam` internas; solo `conector` y `proxy_cam` en la red de enlace; secretos por archivo; el conector usa HTTPS y `ODOO_CA`; el Caddyfile de `proxy_cam` usa CA interna y solo expone `GET /clip/<id>`.
Casos negativos: `bash pruebas/pipeline/caso_politica.sh`. Trivy necesita su base de vulnerabilidades en el volumen `condo_cam_trivy_cache` (aún no cargado en este repo: queda para D2/D3).
