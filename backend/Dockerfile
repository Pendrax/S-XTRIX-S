# ─────────────────────────────────────────────────────────────────────────────
# SDR Passive Recon — Backend (FastAPI + radio stack)
#
# Base Debian Bullseye : GNU Radio 3.8 packagé en `main` (gr-gsm compile de
# façon fiable) ET Python 3.9 système (suffit pour numpy/pandas/pyjwt → PAS de
# deadsnakes ni de dépôt "universe" à activer). Le backend n'importe PAS gr-gsm
# en process : il invoque les binaires `rtl_test` et `grgsm_scanner` via
# subprocess. On garde donc /usr/bin/python3 (3.9 + bindings GNU Radio) pour
# grgsm_scanner, et un venv Python dédié (isolé) pour FastAPI.
# ─────────────────────────────────────────────────────────────────────────────
FROM debian:bullseye-slim

ENV DEBIAN_FRONTEND=noninteractive \
    TZ=Etc/UTC \
    PIP_NO_CACHE_DIR=1

# 1) Radio stack (GNU Radio 3.8, rtl-sdr) + toolchain + Python 3.9 (système)
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl git \
      cmake autoconf libtool pkg-config build-essential \
      gnuradio gnuradio-dev gr-osmosdr \
      libosmocore-dev libcppunit-dev swig liblog4cpp5-dev \
      python3-scipy python3-numpy python3-six python3-mako python3-yaml python3-lxml \
      rtl-sdr librtlsdr-dev usbutils \
      ffmpeg \
      python3 python3-venv python3-dev python3-pip \
    && rm -rf /var/lib/apt/lists/*

# 2) Compiler gr-gsm depuis les sources (fournit le binaire grgsm_scanner).
#    -DENABLE_DOXYGEN=OFF : la génération de doc échoue avec Doxygen récent
#    (FILTER_PATTERNS) et n'est pas nécessaire.
RUN git clone --depth 1 https://gitea.osmocom.org/sdr/gr-gsm /tmp/gr-gsm \
    && mkdir -p /root/.grc_gnuradio /root/.gnuradio \
    && cd /tmp/gr-gsm && mkdir build && cd build \
    && cmake .. -DCMAKE_INSTALL_PREFIX=/usr -DENABLE_DOXYGEN=OFF \
    && make -j"$(nproc)" \
    && make install \
    && ldconfig \
    && rm -rf /tmp/gr-gsm

# 2b) Rendre les bindings python gr-gsm importables par le python3 SYSTÈME.
#     Selon la version de cmake/GNU Radio, gr-gsm s'installe dans
#     /usr/lib/python3/dist-packages OU /usr/lib/python3.9/site-packages (hors
#     sys.path Debian) → grgsm_scanner/grgsm_livemon plantent alors sur
#     "ModuleNotFoundError: grgsm". On ajoute le chemin réel via un .pth.
RUN set -eu; \
    INIT="$(find /usr /usr/local -path '*/grgsm/__init__.py' -print -quit 2>/dev/null || true)"; \
    if [ -n "$INIT" ]; then \
      PARENT="$(dirname "$(dirname "$INIT")")"; \
      echo "$PARENT" > /usr/lib/python3/dist-packages/zz-grgsm.pth; \
      echo "gr-gsm python package: $PARENT"; \
    else \
      echo '!! paquet python grgsm introuvable après make install'; \
    fi; \
    python3 -c "import grgsm; print('grgsm importable:', grgsm.__file__)" \
      || echo '!! bindings python grgsm NON importables (voir Diagnostic radio dans l app)'

# 3) Dépendances backend dans un venv ISOLÉ en Python 3.11 (le venv n'est PAS sur
#    le PATH global → grgsm_scanner continue d'utiliser le python3.9 SYSTÈME +
#    bindings GNU Radio). Le requirements.txt est figé par `pip freeze` dans le
#    pod (Python 3.11) : numpy 2.4 / pandas 3.0 / aiohappyeyeballs… exigent
#    Python >= 3.11 et ne s'installent PAS sous le 3.9 de Bullseye. On provisionne
#    donc un CPython 3.11 dédié via `uv` (wheels binaires identiques au pod, pas de
#    compilation). La pile SDK LLM (emergentintegrations, litellm + aiohttp) n'est
#    PAS utilisée par cette app (l'assistant IA passe par Ollama en httpx) → filtrée.
WORKDIR /app/backend
COPY requirements.txt .
RUN python3 -m pip install --no-cache-dir uv \
    && grep -ivE '^(emergentintegrations|litellm|aiohappyeyeballs|aiohttp|aiosignal|frozenlist|multidict|yarl)([=<>@ ]|$)' requirements.txt > /tmp/req.docker.txt \
    && uv venv --python 3.11 /opt/venv \
    && uv pip install --python /opt/venv/bin/python --no-cache -r /tmp/req.docker.txt

COPY . .

EXPOSE 8001

# uvicorn via le chemin absolu du venv → python3 système reste celui de grgsm_scanner
CMD ["/opt/venv/bin/uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8001"]
