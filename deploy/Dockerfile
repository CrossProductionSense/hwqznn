# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# Two stages: compile the C++20 core once in a builder that has a toolchain, then ship a
# runtime image that contains a built wheel, a Python framework and the frozen tape -- no
# compiler, no CMake cache, no FetchContent source tree.
#
# Build from the repository root:
#   docker build -f deploy/Dockerfile -t quantrisk-risk .
FROM python:3.12-slim AS builder

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential cmake ninja-build git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /src
COPY pyproject.toml CMakeLists.txt CMakePresets.json README.md ./
COPY cmake ./cmake
COPY cpp ./cpp
COPY bindings ./bindings
COPY python ./python
COPY tests/cpp ./tests/cpp

# scikit-build-core drives CMake; CMakeLists turns the C++ test suite off under SKBUILD, so
# the wheel carries the library and the extension and nothing else.
RUN python -m pip wheel --no-deps --wheel-dir /wheels .

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    QUANTRISK_HOST=0.0.0.0 \
    QUANTRISK_PORT=8000 \
    QUANTRISK_DATA_ROOT=/app/data

WORKDIR /app
COPY deploy/requirements.txt ./requirements.txt
COPY --from=builder /wheels /wheels
RUN python -m pip install --no-cache-dir /wheels/*.whl -r requirements.txt \
    && rm -rf /wheels

# The tape and the book are data, not code: they are not packaged into the wheel, and the
# service refuses to start without them rather than inventing a path.
COPY data ./data

RUN adduser --disabled-password --gecos "" risk \
    && chown -R risk:risk /app
USER risk

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=3 \
    CMD python -c "import json,urllib.request; \
print(json.load(urllib.request.urlopen('http://127.0.0.1:8000/health'))['status'])"

CMD ["python", "-m", "quantrisk.service"]
