FROM python:3.11-slim-trixie

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DEBIAN_FRONTEND=noninteractive

# 7zip-rar (RAR extraction) lives in Debian's non-free component
RUN sed -i 's/^Components: main.*/Components: main non-free/' /etc/apt/sources.list.d/debian.sources \
    && apt-get update && apt-get install -y --no-install-recommends \
    aria2 \
    ffmpeg \
    mediainfo \
    libmagic1 \
    7zip \
    7zip-rar \
    megatools \
    unzip \
    curl \
    ca-certificates \
    git \
    qbittorrent-nox \
    && curl -fsSL https://rclone.org/install.sh | bash \
    && mv /usr/bin/qbittorrent-nox /usr/bin/zx_worker \
    && chmod +x /usr/bin/zx_worker \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Writable qBittorrent profile for non-root / arbitrary-UID runtimes
RUN mkdir -p /app/qbt_profile && chmod -R a+rwX /app/qbt_profile
ENV QBT_PROFILE=/app/qbt_profile \
    QBT_BINARY=zx_worker

CMD ["bash", "start.sh"]
