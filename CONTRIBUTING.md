# Contributing to Camara OBS

Thank you for your interest in contributing to **Camara OBS**! Every bug report, documentation improvement, and pull request helps make the project better.

Please review our [Code of Conduct](CODE_OF_CONDUCT.md) before participating.

## Development Setup

### Prerequisites

- Windows 10 or 11 (x64)
- Python 3.12
- [`uv`](https://docs.astral.sh/uv/)
- Rust toolchain (`rustup`, `cargo`, `rustfmt`, `clippy`) with MSVC build tools

### First-Time Setup

```powershell
git clone https://github.com/gtamayoc/camara-obs.git
Set-Location camara-obs
uv sync --python 3.12
uv run maturin develop --release
```

## Code Style & Quality Tools

Keep changes small, focused, and aligned with the project's existing conventions:

- **Python linting & formatting:** `ruff` (configured in `pyproject.toml`, line length `100`, target `py312`).
- **Python typing:** `mypy` in `strict` mode with the `pydantic.mypy` plugin.
- **Rust formatting & linting:** `cargo fmt` and `cargo clippy -- -D warnings`.
- **Keep Rust core unit-testable:** Place pure pixel/animation math in `rust/camara_obs_native/src/core.rs` with unit tests, and keep `lib.rs` as a thin PyO3 binding layer.
- **Maintain v1 config compatibility:** New fields in `camara_obs.config.models` must have sensible defaults so existing v1 `config.json` files continue to load cleanly.
- **Do not commit third-party binaries:** Never commit `EDSDK.dll`, `EdsImage.dll`, `.exe` installers, `.pyd` binaries, or `.pdb` symbols.

## Running Tests & Checks

Run all checks before opening a pull request:

```powershell
# Rust
cargo fmt --manifest-path rust/camara_obs_native/Cargo.toml -- --check
cargo clippy --manifest-path rust/camara_obs_native/Cargo.toml -- -D warnings
cargo test --manifest-path rust/camara_obs_native/Cargo.toml

# Python
uv run ruff check .
uv run mypy src
$env:QT_QPA_PLATFORM = "offscreen"; uv run pytest -v
```

If you modify Rust code in `rust/camara_obs_native/`, rebuild the extension with `uv run maturin develop --release` before running `pytest` so the performance benchmark and parity tests run against your latest changes.

## Pull Request Process

1. Fork the repository and create a branch from `main` (for example, `feat/outline-preset` or `fix/spout-reconnect`).
2. Use [Conventional Commits](https://www.conventionalcommits.org/) for commit messages (`feat:`, `fix:`, `docs:`, `refactor:`, `perf:`, `test:`, `chore:`).
3. Update relevant tests and documentation (including `CHANGELOG.md` under `[Unreleased]` for user-visible changes).
4. Ensure all CI checks pass and complete the pull request checklist.
5. Link related issues in the PR description using `Closes #123`.

## Issue Labels

- `bug` — Confirmed defect or unexpected behavior
- `enhancement` — Feature request or improvement
- `triage` — New issue awaiting initial review
- `documentation` — README, guides, or inline docs
- `performance` — Latency, FPS, CPU, or memory improvements
