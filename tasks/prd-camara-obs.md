[PRD]
# PRD: Camara OBS — Recorte de Silueta con Contorno Animado y Chroma Key en Vivo

## Overview
Aplicación local de escritorio en Python para Windows que captura la cámara en vivo del usuario (`EOS Webcam Utility` o webcam UVC), recorta en tiempo real únicamente a la persona mediante segmentación ligera por IA en CPU, dibuja un contorno/brillo personalizable (estático o animado: arcoíris, onda arcoíris, respiración) alrededor de su silueta sobre un fondo Chroma Key puro y envía el resultado a OBS Studio a través de una cámara virtual.

El objetivo es permitir que durante un directo en OBS se muestre exclusivamente la silueta recortada del usuario con un borde/brillo configurable (sin mostrar el fondo de la habitación), manteniendo un consumo de CPU bajo apto para un procesador portátil Intel Core i5-1035G1 sin GPU dedicada.

## Goals
- Mostrar únicamente la cámara recortada de la persona con contorno/brillo estático o animado sobre un fondo Chroma Key sólido listo para *Clave cromática* en OBS Studio.
- Mantener una tasa estable de 24–30 FPS a 720p (con opción de 360p/480p) con baja carga de CPU en Intel Core i5-1035G1 + Intel UHD Graphics.
- Permitir cambiar cámara, color/grosor/brillo/animación del contorno, suavizado de máscara, color de Chroma Key y presets en tiempo real desde una interfaz nativa de escritorio sin reiniciar el directo.
- Garantizar una configuración reproducible con Python 3.12 y `uv`, tipado estático, linting y pruebas automatizadas desacopladas del hardware de cámara.

## Quality Gates

These commands must pass for every user story:
- `uv run ruff check .` - Linting y verificación de estilo Python
- `uv run mypy src` - Verificación de tipos estáticos
- `uv run pytest` - Pruebas unitarias e integración headless

For UI stories, also include:
- Pruebas automatizadas headless de la interfaz PySide6 (`QT_QPA_PLATFORM=offscreen`)
- Verificación visual de la ventana de escritorio mediante captura de pantalla (layout legible, controles sin recortes ni solapamientos y vista previa visible)

## User Stories

### US-001: Inicializar proyecto Python y esquema de configuración tipado
**Description:** As a developer, I want a structured Python 3.12 project managed with `uv` and strongly typed configuration models so that every downstream vision, video, and UI module shares a validated contract.

**Acceptance Criteria:**
- [ ] Crear `pyproject.toml` configurado para Python 3.12 con `uv`, estructura `src/camara_obs/` y `tests/`, y herramientas de desarrollo (`ruff`, `mypy`, `pytest`, `pytest-qt`).
- [ ] Definir modelos de configuración tipados en `src/camara_obs/config/models.py` (`AppConfig`, `CameraConfig`, `MaskConfig`, `OutlineConfig`, `ChromaConfig`, `Preset`).
- [ ] Validar rangos de parámetros: resolución permitida (`640x360`, `854x480`, `1280x720`), FPS (`15`, `24`, `30`), umbral de máscara (`0.1`–`0.9`), suavizado temporal (`0.0`–`0.95`), grosor de contorno (`0`–`30` px), opacidad (`0.0`–`1.0`), radio de glow (`0`–`40` px), intensidad de glow (`0.0`–`1.0`), modo de animación (`static`, `rainbow`, `rainbow_wave`, `breathing`), velocidad de animación (`0.1`–`5.0`) y colores hexadecimales válidos `#RRGGBB`.
- [ ] Proveer valores por defecto listos para usar: `1280x720` @ `30` FPS, Chroma Key verde `#00FF00`, contorno activo color `#00FFFF`, grosor `6` px, glow `10` px, animación `static`.
- [ ] Incluir pruebas unitarias en `tests/test_config_models.py` que validen serialización/deserialización, valores por defecto y rechazo de valores fuera de rango.

### US-002: Persistencia de configuración y gestor de presets
**Description:** As a streamer, I want my settings and custom visual presets to be saved on disk so that I do not have to reconfigure my camera and outline before every livestream.

**Acceptance Criteria:**
- [ ] Implementar `ConfigStore` en `src/camara_obs/config/store.py` que lea y guarde `config.json` en `%APPDATA%\camara-obs\config.json` por defecto, aceptando una ruta inyectable para pruebas aisladas.
- [ ] Incluir presets iniciales integrados: `"Neón Cian"`, `"Arcoíris Vivo"`, `"Respiración Violeta"`, `"Borde Blanco Limpio"` y `"Solo Recorte (Sin Borde)"`.
- [ ] Soportar operaciones CRUD sobre presets: listar, aplicar, crear nuevo, sobrescribir existente y eliminar (impidiendo borrar el último preset).
- [ ] Manejar archivos inexistentes o JSON corrupto restaurando la configuración por defecto sin cerrar la aplicación y registrando una advertencia en el log.
- [ ] Incluir pruebas unitarias en `tests/test_config_store.py` cubriendo lectura, escritura atómica, CRUD de presets y recuperación ante JSON corrupto.

### US-003: Motor de segmentación de persona ligero para CPU
**Description:** As a streamer using an Intel i5 laptop CPU without an NVIDIA GPU, I want a fast CPU-friendly segmentation engine with temporal smoothing so that my cutout stays stable without dropping frames in OBS.

**Acceptance Criteria:**
- [ ] Definir el protocolo `PersonSegmenter` en `src/camara_obs/vision/segmenter.py` para permitir inyectar implementaciones reales o simuladas en pruebas.
- [ ] Implementar `MediaPipeSegmenter` usando MediaPipe Tasks `ImageSegmenter` con el modelo `selfie_segmenter_landscape.tflite` y descarga/caché local automática en una carpeta de modelos configurable (`%LOCALAPPDATA%\camara-obs\models\`).
- [ ] Implementar `MaskProcessor` en `src/camara_obs/vision/mask_processor.py` con umbral de confianza, filtrado morfológico para eliminar ruido aislado, suavizado de bordes (*feathering*) y suavizado temporal exponencial (EMA) entre fotogramas consecutivos.
- [ ] Garantizar que la salida del procesador sea una máscara `float32` normalizada en `[0.0, 1.0]` con la misma altura y ancho que el fotograma de entrada.
- [ ] Incluir pruebas unitarias en `tests/test_mask_processor.py` verificando eliminación de píxeles aislados, estabilidad temporal entre frames sintéticos y respeto de dimensiones.

### US-004: Compositor de silueta recortada, contorno/brillo animado y fondo Chroma Key
**Description:** As a streamer, I want only my cutout silhouette with a customizable static or animated outline and glow rendered over a pure Chroma Key background so that OBS removes the background cleanly and overlays just me on the stream.

**Acceptance Criteria:**
- [ ] Implementar `FrameCompositor` en `src/camara_obs/vision/compositor.py` usando operaciones vectorizadas de OpenCV y NumPy.
- [ ] Reemplazar completamente el fondo original por un color Chroma Key sólido y uniforme (configurable: verde `#00FF00`, magenta `#FF00FF` o color personalizado) de forma que nunca se filtre el fondo real de la habitación.
- [ ] Generar el contorno exterior alrededor de la máscara de la persona con color, grosor (`0`–`30` px), opacidad (`0.0`–`1.0`) y opción de activar/desactivar el contorno.
- [ ] Generar efecto opcional de brillo exterior (*glow*) difuminado alrededor del contorno con radio e intensidad configurables, evitando artefactos oscuros o ruido en el fondo Chroma Key.
- [ ] Soportar los 4 modos de animación del contorno desde v1: `static`, `rainbow` (ciclo HSV uniforme), `rainbow_wave` (onda arcoíris espacial con grilla cacheada) y `breathing` (pulso senoidal de opacidad, brillo y grosor).
- [ ] Incluir pruebas unitarias en `tests/test_compositor.py` con frames y máscaras sintéticas que verifiquen: píxeles de fondo exactos al color Chroma Key, preservación de la persona en el interior de la máscara, presencia y color del anillo de contorno, desactivación limpia cuando `enabled=False` y los 4 modos de animación.

### US-005: Captura de webcam, salida a Cámara Virtual y pipeline en hilo de trabajo
**Description:** As a streamer, I want the app to read from my `EOS Webcam Utility` or built-in webcam and publish processed frames to OBS Virtual Camera asynchronously so that configuration changes apply live without freezing the UI.

**Acceptance Criteria:**
- [ ] Implementar `CameraDiscovery` y `OpenCVCameraSource` en `src/camara_obs/video/capture.py` usando DirectShow (`cv2.CAP_DSHOW`) en Windows para listar cámaras disponibles por índice/nombre y abrir la seleccionada a la resolución y FPS configurados.
- [ ] Implementar `VirtualCamSink` en `src/camara_obs/video/virtual_cam.py` sobre `pyvirtualcam` (usando backend `obs` por defecto y permitiendo seleccionar `unitycapture` o `auto`), convirtiendo frames al formato esperado (`RGB`) y reportando errores claros si el driver no está disponible o está ocupado.
- [ ] Implementar `VideoPipeline` en `src/camara_obs/video/pipeline.py` ejecutando captura -> segmentación -> procesamiento de máscara -> composición -> cámara virtual en un hilo dedicado con actualización *thread-safe* de `AppConfig` en caliente (sin reiniciar la captura para cambios de contorno/máscara/chroma/animación).
- [ ] Exponer métricas en tiempo real (FPS reales y latencia media de procesamiento en milisegundos) y acceso al último fotograma procesado para la vista previa.
- [ ] Incluir pruebas unitarias en `tests/test_pipeline.py` con fuentes, segmentadores y salidas simuladas verificando inicio/detención limpia, actualización en caliente de parámetros, cálculo de métricas, pausa de vista previa y manejo de desconexión de cámara sin bloquear el hilo principal.

### US-006: Ventana principal de escritorio con vista previa y control de cámara virtual
**Description:** As a streamer, I want a native desktop window to preview my silhouette cutout, pick my camera, and start/stop the virtual camera with CPU-saving options while live.

**Acceptance Criteria:**
- [ ] Implementar `MainWindow` en `src/camara_obs/ui/main_window.py` y el punto de entrada CLI/GUI `camara-obs` en `src/camara_obs/app.py` usando PySide6.
- [ ] Mostrar un área de vista previa en vivo respetando la relación de aspecto del video, acompañada de un interruptor `"Pausar vista previa (ahorro de CPU)"` que detiene el renderizado en la ventana sin interrumpir la salida hacia la cámara virtual.
- [ ] Incluir selector de cámara de entrada con botón `"Actualizar cámaras"`, selector de resolución/FPS y botón principal `"Iniciar / Detener Cámara Virtual"` con indicador visual de estado (`Activa`, `Detenida`, `Error`).
- [ ] Mostrar en la barra de estado los FPS actuales y el tiempo de procesamiento por fotograma (`ms/frame`).
- [ ] Mostrar avisos claros y no bloqueantes si la cámara física está en uso o si la cámara virtual de OBS está ocupada (indicando no activar "Iniciar cámara virtual" dentro de OBS simultáneamente).

### US-007: Panel de controles en tiempo real para contorno animado, brillo, máscara y Chroma Key
**Description:** As a streamer, I want sliders and color pickers in the desktop sidebar so that I can fine-tune my silhouette outline, animation, glow, cutout smoothness, and Chroma Key color live during a stream.

**Acceptance Criteria:**
- [ ] Añadir sección **"Contorno y Brillo"** en `src/camara_obs/ui/controls_panel.py` con casilla activar/desactivar contorno, selector de color con código hexadecimal visible, deslizador de grosor (`0`–`30` px), deslizador de opacidad (`0`–`100%`), deslizadores de radio/intensidad de brillo (*glow*), selector de modo de animación (`Estático`, `Arcoíris`, `Onda Arcoíris`, `Respiración`) y deslizador de velocidad (`0.1x`–`5.0x`).
- [ ] Añadir sección **"Recorte de Silueta"** con deslizadores de umbral de detección, suavizado de bordes y estabilidad temporal (anti-parpadeo).
- [ ] Añadir sección **"Fondo Chroma Key"** con botones rápidos para Verde (`#00FF00`) y Magenta (`#FF00FF`) más selector de color personalizado.
- [ ] Propagar cada cambio al `VideoPipeline` de forma inmediata (< 100 ms) sin reiniciar la cámara y guardar la configuración en disco con *debounce* (500 ms tras el último ajuste).

### US-008: Gestión de presets en la UI y guía rápida de conexión en OBS
**Description:** As a streamer, I want to switch or save silhouette presets in one click and view exact OBS Chroma Key instructions so that I can set up my stream quickly without trial and error.

**Acceptance Criteria:**
- [ ] Añadir barra/panel de presets en la interfaz con selector desplegable (cambio instantáneo), botón `"Guardar nuevo"`, botón `"Actualizar"` y botón `"Eliminar"` con diálogo de confirmación.
- [ ] Sincronizar todos los deslizadores y selectores de color/animación de la UI automáticamente al seleccionar un preset distinto.
- [ ] Añadir un botón `"Cómo usar en OBS"` que abra un diálogo conciso con los pasos exactos: añadir fuente *Dispositivo de captura de video* -> seleccionar *OBS Virtual Camera* -> añadir filtro *Clave cromática* con el color activo de la app y recomendaciones para evitar el conflicto de doble escritura en cámara virtual.

## Functional Requirements
- FR-1: La aplicación debe ejecutarse localmente en Windows 10/11 (64-bit) usando Python 3.12 gestionado por `uv`.
- FR-2: El sistema debe detectar y permitir alternar entre múltiples cámaras instaladas en Windows, incluyendo cámaras DSLR virtuales como `EOS Webcam Utility` y webcams UVC estándar.
- FR-3: El motor de segmentación debe aislar a la persona del fondo en tiempo real utilizando inferencia en CPU sin requerir GPU NVIDIA ni CUDA.
- FR-4: La salida de video debe mostrar únicamente la silueta recortada de la persona (con o sin contorno/brillo) sobre un fondo Chroma Key completamente sólido y uniforme; nunca debe mostrar el fondo original de la cámara.
- FR-5: El contorno de la silueta debe permitir configurar encendido/apagado, color RGB/hex, grosor en píxeles, opacidad, brillo exterior (*glow*), modo de animación (`static`, `rainbow`, `rainbow_wave`, `breathing`) y velocidad.
- FR-6: El usuario debe poder seleccionar el color de Chroma Key entre verde puro (`#00FF00`), magenta puro (`#FF00FF`) o cualquier color hexadecimal personalizado.
- FR-7: La aplicación debe transmitir el video compuesto a OBS Studio a través de `pyvirtualcam` usando por defecto el driver de OBS Virtual Camera ya instalado en el sistema.
- FR-8: Todos los ajustes visuales (contorno, animación, glow, máscara, Chroma Key y cambio de preset) deben aplicarse en tiempo real sin reiniciar el flujo de cámara virtual ni causar cortes en OBS.
- FR-9: La interfaz debe ofrecer un modo de pausa de vista previa para reducir el consumo de CPU/GPU integrada mientras la transmisión está activa.
- FR-10: La configuración actual y los presets personalizados deben persistirse automáticamente en disco en formato JSON y recargarse al abrir la aplicación.
- FR-11: Si ocurre un error de hardware (cámara desconectada, cámara ocupada o cámara virtual en conflicto), la aplicación debe mostrar un mensaje comprensible en la interfaz y permitir reintentar sin cerrarse.

## Non-Goals (Out of Scope for v1)
- Reemplazo del fondo por imágenes personalizadas, videos o efecto de desenfoque (*background blur*) de la habitación.
- Modo de "silueta oscura / anónima" que oculte el rostro real del usuario.
- Desarrollo de un plugin nativo en C/C++ compilado contra `libobs`.
- Salida con canal alfa nativo vía Spout2 o NDI (el recorte transparente en OBS se resuelve vía Chroma Key en v1).
- Filtros faciales AR, seguimiento multi-persona o grabación directa de video a archivo desde la app.

## Roadmap v2
- **Unity Video Capture como backend alternativo:** permitir que el usuario utilice simultáneamente la función "Iniciar cámara virtual" propia de OBS (por ejemplo, para enviar la escena final a Zoom/Discord) mientras `camara-obs` envía la silueta recortada a OBS.
- **Atajos de teclado globales (hotkeys):** cambiar presets o activar/desactivar el contorno sin salir del juego o ventana principal.
- **Integración opcional con OBS WebSocket** para sincronizar presets con escenas.

## Technical Considerations
- **Hardware objetivo:** Intel Core i5-1035G1 (4 núcleos / 8 hilos), 20 GB RAM, Intel UHD Graphics integrada (sin CUDA), Windows 10 Pro 64-bit.
- **Presupuesto de rendimiento:** A 30 FPS el presupuesto total es de `33.3 ms/frame`. El modelo `selfie_segmenter_landscape.tflite` (entrada 256×144) mediante MediaPipe Tasks está diseñado para inferencia rápida en CPU (~5–12 ms/frame).
- **Cámara Virtual en Windows + OBS Studio:** `pyvirtualcam` con `backend="obs"` reutiliza el driver de OBS Virtual Camera ya registrado en el sistema (`C:\Program Files\obs-studio`). El usuario debe añadir `OBS Virtual Camera` como fuente *Dispositivo de captura de video* en OBS y **no** pulsar "Iniciar cámara virtual" dentro de OBS mientras la app esté escribiendo en ella.
- **Eficiencia de animaciones:** `rainbow_wave` precalcula y cachea la grilla diagonal normalizada `(H, W)` para evitar recalcularla en cada fotograma, y solo escribe sobre los píxeles del anillo/glow (`effect_alpha > 0`).
- **Arquitectura testeable:** Separar estrictamente `config/`, `vision/`, `video/` y `ui/` mediante protocolos Python para que `uv run pytest` y `uv run mypy src` ejecuten al 100% en entorno headless sin requerir webcam física conectada ni acceso a OBS.

## Success Metrics
- La aplicación procesa y envía video a `1280×720` manteniendo >= 24 FPS estables (objetivo 30 FPS) en el Intel i5-1035G1 mientras OBS Studio está abierto en segundo plano.
- Latencia de procesamiento del pipeline por debajo de `30 ms/frame` en promedio a 720p (o `< 20 ms/frame` a 480p).
- Cero píxeles del fondo real de la habitación visibles en la salida cuando la máscara identifica fondo.
- Tiempo de aplicación de cambios de color/grosor/animación/preset en vivo inferior a `100 ms` sin reiniciar la cámara virtual.
- Todos los *Quality Gates* (`ruff`, `mypy`, `pytest` y verificación visual de UI) pasan en verde.
[/PRD]
