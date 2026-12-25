# Security Policy

## Supported Versions

Security fixes are provided for the latest minor release line only:

| Version | Supported |
| ------- | --------- |
| 0.2.x   | Yes       |
| < 0.2.0 | No        |

## Reporting a Vulnerability

**Please do not report security vulnerabilities through public GitHub issues, discussions, or pull requests.**

Instead, report them privately using one of the following channels:

1. **GitHub Private Vulnerability Reporting** *(preferred)*:
   [Open a private security advisory](https://github.com/gtamayoc/camara-obs/security/advisories/new)
2. **Email:** `gtamayoc@ufpso.edu.co`

When reporting, include:

- A clear description of the vulnerability and its potential impact.
- Steps to reproduce or a minimal proof of concept.
- Your environment details (Windows version, Python version, Camara OBS version).

## Response Timeline

- **Acknowledgment:** Within 72 hours of receiving your report.
- **Initial triage & severity assessment:** Within 7 days.
- **Fix & disclosure coordination:** We will work with you on a timeline for releasing a patch and publishing an advisory once a fix is available.

## Scope Notes

- Proprietary third-party binaries (such as Canon `EDSDK.dll` or the `obs-spout2-plugin` installer) are **not** redistributed in this repository. Please report vulnerabilities in those components directly to their respective vendors or maintainers.
