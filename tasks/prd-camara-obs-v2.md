[PRD]
# PRD: Camara OBS v2 — Alto Rendimiento (Rust/PyO3), Transparencia Real Spout2 RGBA, Detección Limpia y Canon EOS R100 EDSDK

## Overview
Evolución mayor de `camara-obs` orientada a resolver los tres cuellos de botella detectados en uso real con OBS Studio y Canon EOS R100 sobre Intel Core i5-1035G1 (Windows 10, sin GPU NVIDIA):

1. **Rendimiento / FPS (de ≤ 15 FPS a 24–30+ FPS):** arquitectura de pipeline multi-hilo productor/consumidor, procesamiento de máscara en escala interna optimizada y núcleo nativo en **Rust (PyO3)** para la generación de contornos animados y composición RGBA/BGR sin cuello de botella en Python.
2. **Fondo 100% transparente real en OBS (sin fondo verde):** nueva salida principal **Spout2 RGBA (`SpoutGL` + *Premultiplied Alpha*)** con detección automática y asistente guiado del plugin `obs-spout2-plugin`, manteniendo la cámara virtual Chroma Key únicamente como modo secundario opcional.
3. **Calidad de detección y compatibilidad Canon EOS R100:** eliminación de puntos y objetos aislados mediante filtrado por componentes conexas + relleno de huecos + refinamiento de bordes, más soporte opcional de captura directa con **`EDSDK.dll`** (ya presente en `C:\Program Files\Canon\EOS Webcam Utility Pro\`) con fallback automático a `EOS Webcam Utility` / UVC.

## Goals
- Superar de forma estable los **25–30 FPS** en `1280×720` (o **30 FPS** constantes en `854×480`) en el Intel Core i5-1035G1 reduciendo el tiempo de composición a `< 4 ms/frame` con Rust/PyO3.
- Eliminar por completo el fondo verde al transmitir hacia OBS Studio usando **Spout2 RGBA con canal alfa real**, preservando la suavidad del *glow* y contornos animados directamente sobre la escena de OBS.
- Eliminar puntos flotantes y objetos pequeños detectados por error en el fondo mediante filtrado de componentes conexas y relleno de huecos.
- Ofrecer compatibilidad óptima con la **Canon EOS R100**, permitiendo alternar entre captura directa vía `EDSDK.dll` y captura UVC / `EOS Webcam Utility` / capturadora HDMI-USB.
- Detectar automáticamente si `obs-spout2-plugin` está instalado en OBS Studio y guiar al usuario paso a paso desde la app.

## Quality Gates

These commands must pass for every user story:
- `uv run ruff check .` - Linting y estilo Python
- `uv run mypy src` - Verificación estricta de tipos estáticos en Python
- `uv run pytest -v` - Pruebas unitarias e integración headless (`QT_QPA_PLATFORM=offscreen`)
- `cargo test --manifest-path rust/camara_obs_native/Cargo.toml` - Pruebas unitarias del núcleo Rust
- `cargo clippy --manifest-path rust/camara_obs_native/Cargo.toml -- -D warnings` - Linting estricto de Rust

For performance stories, also include:
- Benchmark automatizado de CPU a 720p verificando latencia de composición `< 4 ms/frame` y mejora medible frente al pipeline v1

For UI stories, also include:
- Pruebas automatizadas headless PySide6 (`QT_QPA_PLATFORM=offscreen`)
- Verificación visual de la ventana de escritorio mediante captura de pantalla (cuadrícula de transparencia en vista previa, métricas desglosadas y controles sin recortes ni solapamientos)

## User Stories
- **US-001:** Extender el esquema de configuración v2 con retrocompatibilidad (`OutputMode`, `CameraSourceMode`, `WorkScale`, anti-ruido).
- **US-002:** Núcleo nativo en Rust (`PyO3 + maturin`) para composición RGBA/Chroma y los 4 modos de animación.
- **US-003:** Refinamiento inteligente de máscara (`connectedComponentsWithStats`, relleno de huecos, refinamiento de bordes y escala interna).
- **US-004:** Pipeline multi-hilo productor/consumidor y telemetría de rendimiento desglosada.
- **US-005:** Salida Spout2 RGBA transparente (`SpoutGL`) y detector de `obs-spout2-plugin`.
- **US-006:** Captura directa Canon EOS R100 vía `EDSDK.dll` con fallback automático a UVC.
- **US-007:** Interfaz PySide6 v2 con vista previa en cuadrícula transparente (*checkerboard*), controles anti-ruido y telemetría.
- **US-008:** Asistente de detección e instalación de `obs-spout2-plugin` y guía Canon EDSDK en la UI.

## Functional Requirements
- FR-1: Núcleo nativo en Rust (`pyo3` + `maturin`) para Windows x86-64 y Python 3.12 con fallback Python/NumPy.
- FR-2: En `spout_rgba`, `alpha == 0` exacto fuera de silueta/contorno/glow (cero verde).
- FR-3: Soporte de *premultiplied alpha* (`C_out = C * A / 255`) para OBS `obs-spout2-plugin`.
- FR-4: Vista previa con cuadrícula de transparencia (*checkerboard*) en modo Spout2.
- FR-5: Eliminación de puntos/objetos aislados por área mínima y conservación de silueta principal + relleno de huecos.
- FR-6: Pipeline desacoplado productor/consumidor con descarte de frames obsoletos.
- FR-7: Escala interna configurable (`50%`, `75%`, `100%`).
- FR-8: Detección automática de `EDSDK.dll` y captura EVF Live View con `EdsRelease` balanceado y fallback a UVC.
- FR-9: Detección automática de `obs-spout2-plugin` y guía con instalador local / enlace oficial.
- FR-10: Retrocompatibilidad total con `config.json` de v1.
- FR-11: Actualización en caliente sin reiniciar cámara.

## Non-Goals (Out of Scope for v2)
- Uso del lenguaje experimental **Rattle** de Anthropic (actualmente *research preview* solo Linux x86-64).
- Redistribución binaria de `EDSDK.dll` o `EdsImage.dll` dentro del repositorio.
- Instalación silenciosa con elevación UAC dentro de `C:\Program Files\obs-studio\`.
- Modelos ONNX/GPU pesados de múltiples GB.
- Control de disparo RAW / ISO / apertura manual en la EOS R100.
[/PRD]
