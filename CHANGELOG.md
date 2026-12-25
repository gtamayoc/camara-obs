# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.0] - 2026-12-25

### Added
- Native **Rust/PyO3** extension (`camara_obs._native`) for RGBA/Chroma compositing, glow, and outline animations (`static`, `rainbow`, `rainbow_wave`, `breathing`) with a Python/NumPy fallback.
- Primary **Spout2 RGBA** transparent output mode (`SpoutGL`) supporting *Premultiplied Alpha* for OBS Studio.
- Automatic `obs-spout2-plugin` detector and in-app OBS setup guide dialog.
- Multi-threaded producer/consumer video pipeline with stale-frame dropping and broken-out performance telemetry.
- Anti-noise mask refinement using connected-components filtering (`keep_largest_only`, `min_area_ratio`), internal hole filling, edge refinement, and configurable internal work scale (`0.5`, `0.75`, `1.0`).
- Optional **Canon EOS R100 EDSDK** capture source with STA threading, service conflict detection/release, and automatic fallback to UVC / EOS Webcam Utility.
- Checkerboard transparency preview in the PySide6 desktop interface.
- Repository foundation: MIT `LICENSE`, English community health files, YAML issue templates, PR template, `CODEOWNERS`, Dependabot configuration, `.gitattributes`, and Windows CI workflow.

### Changed
- Aligned package version to `0.2.0` across `pyproject.toml`, `rust/camara_obs_native/Cargo.toml`, and `src/camara_obs/__init__.py`.
- Updated `README.md` for an international open-source audience with setup guides, badges, and collapsible configuration/architecture sections.
- Expanded `.gitignore` to exclude `*.pdb`, `*.so`, `*.dylib`, and common editor/OS files.

## [0.1.0] - 2026-12-01

### Added
- Initial Python prototype with MediaPipe person segmentation, OpenCV mask processing, PySide6 UI, built-in presets, atomic JSON configuration store, and Virtual Camera Chroma Key output.

[Unreleased]: https://github.com/gtamayoc/camara-obs/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/gtamayoc/camara-obs/releases/tag/v0.2.0
[0.1.0]: https://github.com/gtamayoc/camara-obs/releases/tag/v0.1.0
