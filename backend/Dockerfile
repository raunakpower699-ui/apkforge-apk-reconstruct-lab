# syntax=docker/dockerfile:1
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# libmagic is not required; these are the runtime libs the pipeline uses.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl tini \
 && rm -rf /var/lib/apt/lists/*

# Optional external decompilers. They need a JRE; drop this block if you do not
# want them in the image and the pipeline will fall back to the internal decoder.
ARG INSTALL_DECOMPILERS=0
RUN if [ "$INSTALL_DECOMPILERS" = "1" ]; then \
      apt-get update && apt-get install -y --no-install-recommends default-jre-headless unzip wget \
      && wget -q -O /opt/jadx.zip https://github.com/skylot/jadx/releases/download/v1.5.0/jadx-1.5.0.zip \
      && unzip -q /opt/jadx.zip -d /opt/jadx && ln -s /opt/jadx/bin/jadx /usr/local/bin/jadx \
      && wget -q -O /usr/local/bin/apktool https://raw.githubusercontent.com/iBotPeaches/Apktool/master/scripts/linux/apktool \
      && wget -q -O /usr/local/lib/apktool.jar https://github.com/iBotPeaches/Apktool/releases/download/v2.9.3/apktool_2.9.3.jar \
      && chmod +x /usr/local/bin/apktool \
      && rm -rf /var/lib/apt/lists/* /opt/jadx.zip; \
    fi

WORKDIR /srv/arxlab
COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY app ./app

RUN useradd --uid 10001 --create-home arxlab \
 && mkdir -p /var/lib/arxlab \
 && chown -R arxlab:arxlab /var/lib/arxlab /srv/arxlab
USER arxlab

ENV DATA_ROOT=/var/lib/arxlab
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8000/api/v1/health || exit 1

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
