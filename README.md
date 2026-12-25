# Camara OBS

Real-time silhouette cutout desktop app for Windows with a **Rust/PyO3** compositor, animated neon outlines, true transparent **Spout2 RGBA** output for **OBS Studio**, and optional **Canon EOS R100 EDSDK** capture.

[![CI](https://github.com/gtamayoc/camara-obs/actions/workflows/ci.yml/badge.svg)](https://github.com/gtamayoc/camara-obs/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/github/license/gtamayoc/camara-obs)](LICENSE)
[![Version](https://img.shields.io/badge/version-0.2.0-blue)](CHANGELOG.md)
[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Rust PyO3](https://img.shields.io/badge/rust-PyO3-dea584?logo=rust&logoColor=white)](https://pyo3.rs/)
[![Platform Windows](https://img.shields.io/badge/platform-Windows-0078D6?logo=windows&logoColor=white)](https://www.microsoft.com/windows)

## Why Camara OBS?

Standard webcam background removal often relies on chroma key green screens, which cause color spill and jagged edges, or heavy GPU pipelines that drop frames on laptops. **Camara OBS** solves both on CPU:

- **No green screen required:** Sends a real alpha channel directly to OBS Studio over **Spout2 RGBA** with *Premultiplied Alpha*, keeping soft glow and animated outlines intact.
- **Fast native composition:** Moves RGBA/BGR compositing and outline effects into a **Rust (`PyO3`)** extension (`camara_obs._native`) targeting `< 4 ms/frame` at 720p on CPU, with a NumPy fallback.
- **Cleaner cutouts:** Filters floating background artifacts with connected-components analysis, hole filling, edge refinement, and temporal smoothing.
- **Canon EOS R100 ready:** Auto-detects `EDSDK.dll` from Canon EOS Webcam Utility Pro and automatically falls back to UVC / EOS Webcam Utility when unavailable.

## Features

- **Native Rust/PyO3 compositor** with four outline animation modes: `static`, `rainbow`, `rainbow_wave`, and `breathing`.
- **Dual output modes:** Primary **Spout2 RGBA** transparent sender (`SpoutGL`) and secondary **Virtual Camera (Chroma Key)** fallback (`pyvirtualcam`).
- **Multi-threaded producer/consumer pipeline** that decouples camera capture from segmentation and compositing to avoid latency buildup.
- **Anti-noise mask refinement:** `keep_largest_only`, `min_area_ratio`, internal hole filling, morphological cleanup, edge feathering, and selectable internal work scale (`50%`, `75%`, `100%`).
- **Desktop control panel (PySide6)** with a checkerboard transparency preview, hot-reloaded settings (no camera restart required), broken-out performance telemetry, and 5 built-in presets.
- **In-app OBS & Canon guidance:** Detects whether `obs-spout2-plugin` is installed and guides you through setup and Canon EDSDK conflicts.

## Prerequisites

- **Windows 10 or 11** (64-bit)
- **Python 3.12**
- **[`uv`](https://docs.astral.sh/uv/)** package manager
- **Rust toolchain** (`cargo` + MSVC build tools) to compile `camara_obs._native`
- **OBS Studio** with [`obs-spout2-plugin`](https://github.com/Off-World-Live/obs-spout2-plugin/releases) for transparent RGBA output *(optional if using Virtual Camera Chroma Key mode)*

## Quick Start

```powershell
# 1. Clone the repository
git clone https://github.com/gtamayoc/camara-obs.git
Set-Location camara-obs

# 2. Install Python dependencies and build the Rust extension
uv sync --python 3.12
uv run maturin develop --release

# 3. Launch the desktop app
uv run camara-obs
```

## OBS Studio Setup (Transparent Spout2 RGBA)

1. Close **OBS Studio** and install `obs-spout2-plugin` from the [official releases](https://github.com/Off-World-Live/obs-spout2-plugin/releases).
   *(Optionally place `OBS_Spout2_Plugin_Install_v1.15.0.exe` in `installers/` so the in-app guide dialog can launch it directly.)*
2. Open **Camara OBS**, keep **Spout2 Transparente (RGBA)** selected, and click **Iniciar Salida**.
3. In **OBS Studio**, add a **Spout2 Capture** source to your scene.
4. Select sender **`Camara OBS`** and set **Composite Mode** to **`Premultiplied Alpha`**.

> If you prefer not to install OBS plugins, switch the output selector in the top bar to **Cámara Virtual (Chroma Key)** and apply a Chroma Key filter in OBS Studio.

## Configuration & Architecture

<details>
<summary><strong>Configuration details</strong></summary>

Settings are stored atomically in `%APPDATA%\camara-obs\config.json` (with automatic migration from v1 configs):

- **Supported resolutions:** `640×360`, `854×480`, `1280×720`
- **Supported FPS:** `15`, `24`, `30`
- **Internal work scales:** `0.5` (50%), `0.75` (75%), `1.0` (100%)
- **Camera sources:** `auto_uvc` (default) or `canon_edsdk` (auto-detects `C:\Program Files\Canon\EOS Webcam Utility Pro\EDSDK.dll` with UVC fallback)
- **Built-in presets:** `Neón Cian`, `Arcoíris Vivo`, `Respiración Violeta`, `Borde Blanco Limpio`, `Solo Recorte (Sin Borde)`

Note: Proprietary third-party binaries such as Canon `EDSDK.dll` and the `obs-spout2-plugin` installer are **not** bundled in this repository.

</details>

<details>
<summary><strong>Project layout</strong></summary>

```text
camara-obs/
├── rust/
│   └── camara_obs_native/     # Rust/PyO3 native compositor crate (_native)
│       ├── Cargo.toml
│       └── src/
│           ├── core.rs        # RGBA/Chroma compositing, glow & animation math
│           └── lib.rs         # PyO3 module bindings
├── src/
│   └── camara_obs/
│       ├── app.py             # Desktop application entrypoint
│       ├── config/            # Typed Pydantic v2 models & atomic JSON store
│       ├── ui/                # PySide6 main window, controls, OBS guide dialog
│       ├── video/             # Capture, Canon EDSDK, pipeline, Spout2 & virtual cam
│       └── vision/            # MediaPipe segmenter, mask processor, compositor
├── tests/                     # Headless PySide6, pipeline, compositor & benchmark tests
├── tasks/                     # Internal PRDs and planning notes
├── pyproject.toml             # Python packaging, maturin, ruff, mypy & pytest config
└── uv.lock                    # Locked Python dependencies
```

</details>

## Development & Quality Checks

Run the full verification suite in PowerShell:

```powershell
cargo fmt --manifest-path rust/camara_obs_native/Cargo.toml -- --check
cargo clippy --manifest-path rust/camara_obs_native/Cargo.toml -- -D warnings
cargo test --manifest-path rust/camara_obs_native/Cargo.toml
uv run ruff check .
uv run mypy src
$env:QT_QPA_PLATFORM = "offscreen"; uv run pytest -v
```

## Contributing, Security & Support

- **Contributing:** See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, style rules, and PR guidelines.
- **Code of Conduct:** Please follow our [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
- **Security:** Report vulnerabilities privately following [SECURITY.md](SECURITY.md).
- **Support:** Check [SUPPORT.md](SUPPORT.md) for usage questions and troubleshooting.
- **Changelog:** Track releases and changes in [CHANGELOG.md](CHANGELOG.md).

## License

Released under the [MIT License](LICENSE).
