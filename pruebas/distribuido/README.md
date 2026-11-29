# pruebas/distribuido (repo camaras)
Guion de la fase D2 (prueba del enlace en modo simulado con las dos pilas en la laptop, mvp2 apagado). Ninguno se corre en D0/D1.
1. `verifica_camaras.sh`: estado sano, un solo puerto publicado, 404 fuera de `/clip/`, puertos 5000/1883/8000 cerrados, conector->oficina con su CA y rechazo con CA falsa.
2. Flujo completo con webcam (`scripts/demo_webcam.sh iniciar`): persona frente a la camara -> incidencia en la oficina con foto -> clip abierto desde Odoo por HTTPS verificado -> descarte con borrado del evento en Frigate.
3. Corte del enlace 5 min (desconectar la red `condo_dist_enlace` del proxy de la oficina o parar `condo_ofi_proxy`): la cola del conector entrega 250/250 sin duplicados al volver (misma metodologia que la Fase 6 de mvp2).
4. Escaneo de puertos desde otro punto de la red en modo lan: abiertos solo los proxies.
5. Certificado falso: con otra CA montada como `ODOO_CA` el conector no entrega; con otra CA en `condo.conector_ca` Odoo rechaza el clip.

## Pruebas de D3 (adversarial)
- `escanea_enlace.sh`: desde un contenedor auxiliar en `condo_dist_enlace`, escanea los puertos 1-10000 de todos los miembros; exige abiertos solo 443 (oficina) y 8443 (camaras). `verifica_camaras.sh` lo llama en modo simulado.
- `ataques_proxy_cam.sh`: 26 casos contra el proxy de camaras (metodos, rutas, `..`, mayusculas, `//`, codificados, id fuera de la lista blanca, sin token / token malo). Solo debe pasar `GET /clip/<id>` con token.
- `corte_enlace.sh [SEGUNDOS]`: corte del enlace con el simulador de Frigate (ESC-24, 250 objetos): 250/250, 0 duplicados y ningun fallido nuevo (por defecto 300 s; en D3 se probo con 310 s). Restaura todo al terminar.
