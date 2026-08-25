# ─────────────────────────────────────────────────────────────────────────────
# SDR Passive Recon — Backend (FastAPI + radio stack)
#
# Base Ubuntu 20.04 = GNU Radio 3.8 (combinaison la plus fiable pour compiler
# gr-gsm depuis les sources). Le backend n'importe PAS gr-gsm en process : il
# invoque les binaires `rtl_test` et `grgsm_scanner` via subprocess. On garde
# donc /usr/bin/python3 (3.8 + bindings GNU Radio) comme python système pour
# grgsm_scanner, et un venv Python 3.11 dédié (deadsnakes) pour FastAPI.
# ─────────────────────────────────────────────────────────────────────────────
FROM ubuntu:20.04

ENV DEBIAN_FRONTEND=noninteractive \
    TZ=Etc/UTC \
    PIP_NO_CACHE_DIR=1

# 1) Radio stack (GNU Radio 3.8, rtl-sdr) + toolchain + Python 3.11 (deadsnakes)
RUN apt-get update && apt-get install -y --no-install-recommends \
      software-properties-common gnupg ca-certificates curl git \
    && add-apt-repository -y ppa:deadsnakes/ppa \
    && apt-get update && apt-get install -y --no-install-recommends \
      cmake build-essential pkg-config \
      gnuradio gnuradio-dev gr-osmosdr \
      libosmocore-dev libcppunit-dev swig doxygen liblog4cpp5-dev \
      python3-scipy python3-numpy \
      rtl-sdr librtlsdr-dev \
      python3.11 python3.11-venv python3.11-dev \
    && rm -rf /var/lib/apt/lists/*

# 2) Compiler gr-gsm depuis les sources (fournit le binaire grgsm_scanner)
RUN git clone --depth 1 https://gitea.osmocom.org/sdr/gr-gsm /tmp/gr-gsm \
    && cd /tmp/gr-gsm && mkdir build && cd build \
    && cmake .. -DCMAKE_INSTALL_PREFIX=/usr \
    && make -j"$(nproc)" \
    && make install \
    && ldconfig \
    && rm -rf /tmp/gr-gsm

# 3) Dépendances backend dans un venv Python 3.11 ISOLÉ
#    (ne PAS mettre ce venv sur le PATH global, sinon grgsm_scanner prendrait
#     python3.11 au lieu du python3.8 qui porte les bindings GNU Radio)
WORKDIR /app/backend
COPY requirements.txt .
RUN python3.11 -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install -r requirements.txt \
       --extra-index-url https://d33sy5i8bnduwe.cloudfront.net/simple/

COPY . .

EXPOSE 8001

# uvicorn est appelé via le chemin absolu du venv → python3 système reste 3.8
CMD ["/opt/venv/bin/uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8001"]
