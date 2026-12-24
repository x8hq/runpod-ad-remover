FROM runpod/pytorch:3.1.1-cu1281-torch2130-ubuntu2404

RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY image/ /tmp/image/
RUN /tmp/image/install.sh && rm -rf /tmp/image
