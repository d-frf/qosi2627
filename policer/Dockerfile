FROM ubuntu:22.04

# Evita perguntas durante a instalação e mostra os logs sem atraso.
ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1

# Os compiladores e cabeçalhos servem para instalar a extensão NetfilterQueue.
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-pip python3-dev build-essential \
    libnetfilter-queue-dev iptables iproute2 util-linux \
    && python3 -m pip install --no-cache-dir NetfilterQueue==1.1.0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY token_bucket.py policer.py /app/

# O contentor normal executa o policiamento. Os testes têm comando próprio.
CMD ["python3", "/app/policer.py"]
