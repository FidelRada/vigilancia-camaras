# Evidencia D4: lado cámaras

(Lo completa el Claude de la computadora cámaras, paso a paso. Sin secretos, sin valores de `secrets/`, sin cifras que no se hayan observado. Cifras de una máquina, no extrapolables.)

## Datos del ensayo
- Fecha y hora de inicio: 
- Tipo de máquina (laptop física / VM; versión de Debian o distribución): 
- RAM libre al arrancar (`free -m`): 
- ¿Hay `/dev/dri/renderD128`? [ ] sí  [ ] no   Detector usado: 
- `ENLACE=lan`, IP_OFICINA=192.168.77.10, IP_CAMARAS=192.168.77.20: [ ] confirmado
- Versiones (`docker --version`, `docker compose version`): 

## Paso 1. Preparación
- [ ] `docker run --rm hello-world` correcto
- [ ] `docker compose version` es v2
- [ ] `timedatectl`: reloj sincronizado
- Observaciones: 

## Paso 2. Repo y direcciones
- [ ] `.env` con ENLACE=lan y las dos IP
- [ ] `ip -4 -br addr` muestra la IP de cámaras en esta máquina
- [ ] `ping` a la oficina responde
- Observaciones: 

## Paso 3. Secretos
- [ ] `token_clip_servicio` copiado (hash corto coincide con el de la oficina: `____________`)
- [ ] `odoo_bot_api_key` y `.meta` copiados
- [ ] `cache/ca/oficina_root.crt` instalado (asunto y caducidad: ______________)
- [ ] `secrets/` contiene solo los archivos esperados (nombres y permisos, sin contenido)
- Observaciones: 

## Paso 4. Arranque
- [ ] `perfil.sh --seco camaras` válido
- [ ] `perfil.sh camaras` terminó sin error
- [ ] Reloj: diferencia con la oficina ___ s (límite 2 s)
- [ ] Healthy: mosquitto [ ]  frigate [ ]  mediamtx [ ]  cam_sim [ ]  conector [ ]  proxy [ ]
- [ ] `ss -ltn` muestra el proxy solo en 192.168.77.20:38444 (nunca 0.0.0.0)
- [ ] 5000, 1883, 8000, 8971 y 8554 no escuchan en el anfitrión
- Observaciones: 

## Paso 5. Enlace
- [ ] `camaras_root.crt` exportada y entregada a la oficina
- [ ] La oficina confirmó `importa_ca.sh` y `fija_enlace.sh`
- Observaciones: 

## Paso 6. `verifica_camaras.sh`
- Código de salida: 
- Comprobaciones OK / total: ___ / ___
- Salida (pegar sin secretos):
```
```

## Paso 7. Pruebas
- `ataques_proxy_cam.sh`: casos OK / total: ___ / ___ ; inesperados: 
- Flujo con webcam o simulador (incidencia con foto, clip por HTTPS, descarte y borrado en Frigate): [ ] hecho  [ ] no aplica. Resultado: 
- Escaneo desde otro equipo de la LAN (`nmap` al puerto 1-10000 de IP_CAMARAS): puertos abiertos: 
- Certificado falso (la cola retiene): [ ] hecho  [ ] no hecho. Resultado: 
- Corte real del enlace (duración ___ s): eventos enviados ___ , entregados ___ , duplicados ___ , fallidos nuevos ___ 
- Observaciones: 

## Defectos o huecos encontrados
| # | Descripción | Severidad | Corrección (commit) |
|---|---|---|---|
|   |   |   |   |

## Cierre
- Fecha y hora de fin: 
- [ ] `git status` limpio salvo `evidencia_D4/`
- [ ] Commit y push de `evidencia_D4/`
