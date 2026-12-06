cd ~/camaras; . scripts/enlace.sh
docker rm -f condo_cam_simtmp >/dev/null 2>&1
docker compose -f compose.yaml -p condo_cam up -d --no-deps --force-recreate conector 2>&1 | tail -1
docker start condo_cam_frigate >/dev/null
