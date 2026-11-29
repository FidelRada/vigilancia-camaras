# Clip de prueba de la Fase 5 (T5.3)

Un solo clip, para la prueba de humo con Frigate real (una cámara). Sin anotaciones ni capa C.

| Dato | Valor |
|---|---|
| Título en Wikimedia Commons | `File:Pedestrian crossing on Saint Anthony Street at the intersection with Głowackiego Street in Tomaszów Mazowiecki, Poland.ogg` |
| URL de la página | https://commons.wikimedia.org/wiki/File:Pedestrian_crossing_on_Saint_Anthony_Street_at_the_intersection_with_G%C5%82owackiego_Street_in_Tomasz%C3%B3w_Mazowiecki,_Poland.ogg |
| URL del archivo descargado | https://upload.wikimedia.org/wikipedia/commons/f/f0/Pedestrian_crossing_on_Saint_Anthony_Street_at_the_intersection_with_G%C5%82owackiego_Street_in_Tomasz%C3%B3w_Mazowiecki%2C_Poland.ogg |
| Autor | WrS.tm.pl (usuario de Commons, obra propia), https://commons.wikimedia.org/wiki/User:WrS.tm.pl |
| Fecha de la toma | 2022-01-02 (Tomaszów Mazowiecki, Polonia) |
| Licencia | Dominio público por dedicación del autor (plantilla `PD-user`) |
| Descargado | 2026-11-27T13:24:45Z, con `curl` |
| Comprobación de integridad | SHA-1 del archivo = `3d7a79ceb4a36649e7259f25f5cbd2cc110bb70a`, igual al que informa la API de Commons |

## Licencia (texto citado de la página del archivo, en inglés)
> This work has been released into the public domain by its author, WrS.tm.pl. This applies worldwide. In some countries this may not be legally possible; if so: WrS.tm.pl grants anyone the right to use this work for any purpose, without any conditions, unless such conditions are required by law.

La API de Commons informa «copyright status: copyrighted, dedicated to the public domain by copyright holder» y `UsageTerms: Public domain`. Permite reutilizar y redistribuir; no se exige atribución, pero se cita al autor. Evidencia: `evidencia/busqueda_clip/` (wikitext de la página y texto de la licencia).

## Archivos
| Archivo | Qué es | SHA-256 |
|---|---|---|
| `clip_original_wrs_peatonal.ogg` | Original descargado sin cambios (Theora 640x480 30 fps + Vorbis, 11,6 s, 7 578 316 bytes) | `d6058d1827dd2e651e915c3744e3b80e281e42a3576961e1724375ad834fce8f` |
| `clip_peatonal_h264.mp4` | **Versión derivada**: una sola recodificación con ffmpeg (libx264 High, `-crf 20`, yuv420p, 30 fps, GOP 30, sin audio), 640x480, 345 cuadros, 11,5 s, 3 724 247 bytes. Es la que sirve `cam-sim` | `513cf60e22fae8f16de9fd6e5755a0371aae8923047853f23a341ba799e3062b` |

Ambos pesan menos de 20 MB y van en git. La recodificación fue necesaria porque el original es Theora, no H.264. La versión derivada hereda la licencia (dominio público).

## Qué se ve
Exterior, de día y nublado, invierno (árboles sin hojas), calle con un paso de peatones y cámara fija desde la acera. Pasan unos 8 vehículos (SUV, sedán, hatchback; varios cruzan cerca de la cámara) y se ven 4 o 5 peatones: dos o tres de pie esperando a la derecha y uno que cruza al fondo. Es una escena de calle, no un portón de condominio.

## Inspección (por muestreo, no cuadro por cuadro)
- Muestreo a 1 cuadro por segundo (12 cuadros, hoja de contacto `evidencia/clip_cuadros/hoja.jpg`) más dos ampliaciones (`p1.png`, `p2.png`).
- Peatones: pequeños y lejanos, de espaldas o de lado; rostros no distinguibles a 640x480. Personas identificables: no se observaron.
- Placas: en el vehículo más cercano (cuadro 1) la placa es una mancha borrosa no legible; en el resto, no legibles.
- Límite de la inspección: solo 12 de 345 cuadros; un cuadro intermedio con una placa legible no se descarta. Debe confirmarlo el autor antes de usarlo fuera de la prueba local (PT-RNF-54).
- Audio: eliminado en la versión derivada (el original puede traer voces ambientales; no se escuchó).
- Duración corta: 11,5 s, en bucle; no sirve para medir nada, solo para la prueba de humo.
