## Summary

<!-- Briefly describe what this PR changes and why. -->

## Related Issue

Closes #

## Type of Change

- [ ] Bug fix (`fix`)
- [ ] New feature (`feat`)
- [ ] Performance improvement (`perf`)
- [ ] Refactor (`refactor`)
- [ ] Documentation (`docs`)
- [ ] Tests or CI/tooling (`test` / `chore`)
- [ ] Breaking change

## Quality & Testing Checklist

- [ ] `cargo fmt --manifest-path rust/camara_obs_native/Cargo.toml -- --check`
- [ ] `cargo clippy --manifest-path rust/camara_obs_native/Cargo.toml -- -D warnings`
- [ ] `cargo test --manifest-path rust/camara_obs_native/Cargo.toml`
- [ ] `uv run ruff check .`
- [ ] `uv run mypy src`
- [ ] `$env:QT_QPA_PLATFORM = "offscreen"; uv run pytest -v`
- [ ] Updated documentation / `CHANGELOG.md` (if user-visible)

## Screenshots / Recordings

<!-- Add before/after screenshots or short recordings for UI or visual output changes. -->
