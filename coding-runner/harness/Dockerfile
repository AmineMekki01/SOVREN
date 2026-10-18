FROM node:22-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-pip python3-venv git ca-certificates coreutils && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv /opt/python && /opt/python/bin/pip install --no-cache-dir pytest ruff && npm install -g typescript
ENV PATH="/opt/python/bin:${PATH}" HOME=/tmp GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
COPY operations.py /opt/sovren/operations.py
COPY repository_context.py /opt/sovren/repository_context.py
USER 1000:1000
WORKDIR /workspace
ENTRYPOINT ["python3", "/opt/sovren/operations.py"]
