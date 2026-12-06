set -e
cd ~/camaras; . scripts/enlace.sh
printf 'services:\n  conector:\n    environment:\n      FRIGATE_URL: http://frigate-sim:5001\n      ORIGEN: simulador\n' > ~/t4/ov.yaml
docker stop condo_cam_frigate >/dev/null
docker compose -f compose.yaml -f ~/t4/ov.yaml -p condo_cam up -d --no-deps --force-recreate conector 2>&1 | tail -2
docker rm -f condo_cam_simtmp >/dev/null 2>&1 || true
docker run -d --name condo_cam_simtmp --network condo_cam_core --network-alias frigate-sim --read-only --entrypoint python \
  -e MQTT_USUARIO=frigate -e MQTT_HOST=mosquitto -e ESCENARIOS=/app/sim/escenarios -e MQTT_CLAVE=/run/secrets/m \
  -v "$PWD/servicios/simulador:/app/sim:ro" -v "$PWD/comun:/app/comun:ro" -v "$PWD/secrets/mqtt_frigate_password:/run/secrets/m:ro" \
  condo_cam_conector:0.3.0 /app/sim/sim_server.py >/dev/null
for i in $(seq 1 30); do docker exec -i condo_cam_conector python - < ~/t4/est.py >/dev/null 2>&1 && break; sleep 2; done
sleep 5
