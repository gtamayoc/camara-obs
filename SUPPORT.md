# Support

Need help with **Camara OBS**? Please use the right channel so we can respond quickly.

## Bugs & Feature Requests

- **Found a reproducible bug?** Open an issue using the [Bug Report template](.github/ISSUE_TEMPLATE/01-bug-report.yml).
- **Have an idea for a feature or improvement?** Open an issue using the [Feature Request template](.github/ISSUE_TEMPLATE/02-feature-request.yml).
- **Found a security vulnerability?** Do **not** open a public issue. Follow [SECURITY.md](SECURITY.md).

## Usage, OBS & Canon Setup Questions

Before asking a question:

1. Review the [README quick start and OBS Studio setup](README.md#obs-studio-setup-transparent-spout2-rgba).
2. Confirm that `obs-spout2-plugin` is installed and that **Composite Mode** is set to **`Premultiplied Alpha`** on the **Spout2 Capture** source in OBS Studio.
3. If using a Canon camera via EDSDK, verify that `EOS Webcam Utility Pro` is installed and not locking the camera while Camara OBS starts.

For general questions, troubleshooting, and setup help, use [GitHub Discussions](https://github.com/gtamayoc/camara-obs/discussions) (if enabled) or contact the maintainer listed in `pyproject.toml`.

## Helpful Information to Include

When asking for help or reporting a problem, please include:

- Windows version (e.g., Windows 10 22H2 / Windows 11 24H2)
- Output mode (`Spout2 RGBA` or `Virtual Camera Chroma Key`)
- Camera model and source mode (`UVC / EOS Webcam Utility` or `Canon EDSDK`)
- Resolution, FPS, and internal work scale settings
- Relevant console logs from running `uv run camara-obs`
