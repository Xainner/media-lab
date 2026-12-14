# 0.24.0 · Escalar imágenes con Kandinsky ImageSR 2.0

Imágenes `media-lab-web` y `media-lab-agent` 0.24.0 y `media-lab-comfyui` 0.14.0 (misma ComfyUI
v0.45.0, `989d93d`). El runtime cambia (`media-lab-runtime`, misma etiqueta 0.6.0; se reconstruye).
Hay un grupo de modelos nuevo, `image-sr` (~9 GB), que entra en los presets `recommended` y `all`.

Kandinsky ImageSR 2.0 (Kandinsky Lab, MIT) escala imágenes en un solo paso, sin prompt: ×2, ×4, o
×1 para limpiar y afinar una imagen a su mismo tamaño. Hasta ahora el estudio solo escalaba vídeo.

## Cómo se usa

| Dónde | Cómo |
|---|---|
| Web | Modo **Escalar** en el compositor de imagen, o **Escalar** en el visor de una imagen. Chips **Escala** (×2, ×4, Mejorar ×1) y **Detalle** (Normal, Suave, Creativo) |
| API y MCP | `upscale_image` (`POST /v1/jobs/upscale-image`) con `image`, `scale` y `creativity` |
| Agente | `image_upscale` |

- **Escala:** 2 (por defecto), 4, o 1 para mejorar sin cambiar el tamaño.
- **Detalle (`creativity` 0–8, por defecto 4):** valores bajos se quedan más cerca del original;
  altos inventan más textura (piel, tela, follaje). En la web: Suave = 2, Normal = 4, Creativo = 6.
  En fuentes pequeñas o borrosas también puede inventar detalle que no estaba (letras sobre un logo
  borroso): para texto, logos o caras que deben quedar iguales, usa 0–2 (Suave).
- **Tope:** el resultado tiene como máximo 32 Mi píxeles (~33,5 MP), el límite de la biblioteca:
  ×4 para imágenes de hasta unos 2,1 MP y ×2 hasta unos 8,4 MP. Lo que se pase se rechaza antes de
  entrar a la cola, y la web lo avisa al elegir la escala.
- **Transparencia:** el modelo devuelve RGB; el runtime le pone de nuevo el alfa de la imagen
  original, escalado con Lanczos, así que los recortes siguen siendo PNG transparentes.
- **Fuentes:** imágenes generadas, editadas o subidas. El original no se modifica; el resultado es
  una imagen nueva en `images`.
- **Capacidades:** `/v1/capabilities` añade `image_upscale` (escalas, rango de detalle y tope).

## Modelos

`deploy/scripts/download-kandinsky-imagesr-models.sh` descarga, con revisión fija y SHA-256, el
bundle BF16 `kandinskylab/Kandinsky-ImageSR-2.0` (transformer de 7,4 GiB y el VAE de
FLUX.1-schnell, Apache-2.0) en `kandinsky-imagesr/Kandinsky-ImageSR-2.0`. ComfyUI corre sin red:
el nodo carga esa carpeta local, nunca descarga nada.

## Otros cambios

- **ComfyUI 0.14.0:** añade el pack oficial de ImageSR (`kandinsky-image-sr`, commit fijo), el
  paquete `kandinsky-image-sr` y Diffusers 0.43.0 / Accelerate 1.16.0, instalados sin mover torch,
  numpy ni transformers.
- **Reanudar:** un trabajo `upscale_image` fallido se reanuda como tal (no cae en la rama de
  producciones).
- **Descargas:** los scripts de modelos ya no muestran "FAILED open or read" antes de bajar un
  archivo nuevo. Era la comprobación previa de `sha256sum` sobre un archivo que aún no existía; no
  era un error.

## Resultados en server2

RTX 3090, una GPU por trabajo. Los tiempos son del trabajo completo (carga del modelo, subida e
importación del PNG):

| Prueba | Tiempo | Resultado |
|---|---|---|
| Retrato 1024² ×2 → 2048² | 21 s | Arrugas, barba y lana mucho más nítidas que con Lanczos; misma cara |
| Retrato 1024² ×4 → 4096² (26 MB) | 58 s | Pelos de cejas, tela de la gorra y lana creíbles; el fondo desenfocado sigue desenfocado |
| H3 Image 2400×1792 ×2 → 4800×3584 | 56 s | Más fino sin cambiar nada; no inventa letras en las pizarras |
| Recorte transparente 1024² ×2 | 21 s | Alfa conservado (45,1 % transparente frente a 45,4 %), bordes sin halo |
| JPEG subido 800×597 (calidad 70) ×4 → 3200×2388 | 24 s | Mucho mejor que Lanczos; con detalle 4 inventó letras en un delantal borroso |
| El mismo JPEG ×1 | 4 s | Limpieza leve, mismo tamaño |
| H3 Image 4,3 MP ×4 | — | Rechazado antes de la cola con el motivo |

- **Memoria:** pico de VRAM de 12,5 a 12,9 GB. El modelo carga desde la caché de disco; al
  liberarlo, ComfyUI lo pasa un momento a RAM (de +5 a +7,4 GiB durante 3–4 s) y luego vuelve al nivel
  de antes.
- **Regresión con la ComfyUI nueva:** Qwen Turbo (60 s), quitar fondo (73 s), H3 Image 2K (97 s),
  Kandinsky 6 (4,3 min), H3 Turbo (2,2 min) y FlashVSR ×2 rápido (83 s) y calidad (4,5 min)
  funcionan igual.
- La imagen de prueba se construyó desde cero en server2, sin caché. Por eso trae versiones de
  parche más nuevas de algunos paquetes (transformers 5.27.1, huggingface_hub 2.7.0…). Donde ya está
  la caché de 0.13.0, como en Saturno, solo cambia la capa de ImageSR.
- **Web:** el modo Escalar se probó en la web local con la API de pruebas (`web-qa`): menú de modo,
  chips Escala y Detalle, botón Escalar del visor, petición enviada (`scale` 4, `creativity` 2) y la
  línea "Kandinsky ImageSR ×4 · detalle suave" en Mis trabajos.
- **Sin probar:** el agente de punta a punta (server2 no tiene proveedor de IA) y la web contra un
  servidor real con sesión de usuario.

## Kandinsky VSR 2.0 (vídeo): no entra

Se probó el pack oficial de VSR 2.0 contra FlashVSR, con el mismo clip de Kandinsky 6 (5 s,
864×480) a ×2 en una 3090. Se quedó sin memoria en los dos caminos del nodo: con el *latent
upscaler* oficial (pedía 3,2 GiB con 16,4 ocupados) y en la ruta de píxeles (6,4 GiB con 14
ocupados). Las dos veces falló al decodificar el VAE a 1728×960. Coincide con lo que publica
Kandinsky Lab: 25,8 GiB de pico en una H100 para ese mismo caso. FlashVSR sigue siendo el
escalador de vídeo: ×2 calidad en 4,5 min, o rápido en 83 s con 15,9 GB de VRAM.
