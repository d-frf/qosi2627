FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-pip python3-dev build-essential \
    libnetfilter-queue-dev iptables iproute2 util-linux \
    && python3 -m pip install --no-cache-dir NetfilterQueue==1.1.0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY token_bucket.py policer.py /app/

CMD ["python3", "/app/policer.py"]
