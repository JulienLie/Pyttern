# Installation

Pyttern can be installed in several ways depending on whether you are using it as a library, running CLI scans, or contributing to its development.

---

## 1. Direct Install via Pip

Install the latest release directly from GitHub:

```bash
pip install git+https://github.com/JulienLie/pyttern.git
```

To verify the installation:

```bash
pyttern --help
```

---

## 2. Development Setup

If you want to contribute or modify Pyttern:

```bash
# Clone the repository
git clone https://github.com/JulienLie/pyttern.git
cd pyttern

# Install with Poetry
poetry install --with test,dev,docs
```

To run test suites and type verification:

```bash
poetry run pytest
poetry run mypy pyttern/
```

---

## 3. Docker Container

Pre-built Docker images are published to the GitHub Container Registry (`ghcr.io`):

```bash
# Pull the latest image
docker pull ghcr.io/julienlie/pyttern:latest

# Run CLI inside the container
docker run --rm -v $(pwd):/workspace ghcr.io/julienlie/pyttern:latest pyttern --help

# Start the interactive web debugger
docker run --rm -p 5000:5000 -v $(pwd):/workspace ghcr.io/julienlie/pyttern:latest pytternweb
```

---

## System Requirements

- **Python**: Version 3.11, 3.12, or 3.13.
- **Graphviz** (optional, for `pytterngraph` PDF rendering):
  - On Ubuntu/Debian: `sudo apt-get install graphviz`
  - On macOS (Homebrew): `brew install graphviz`
  - On Windows (Chocolatey): `choco install graphviz`
