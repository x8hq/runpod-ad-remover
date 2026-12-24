FROM runpod/pytorch:3.1.1-cu1281-torch2130-ubuntu2404

RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY image/ /tmp/ad-remover/image/
COPY web/ /tmp/ad-remover/web/
RUN /tmp/ad-remover/image/install.sh \
    && install -m 755 /tmp/ad-remover/image/post_start.sh /post_start.sh \
    && rm -rf /tmp/ad-remover

EXPOSE 8080
