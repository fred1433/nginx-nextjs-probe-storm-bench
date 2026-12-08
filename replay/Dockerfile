FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends iproute2 && rm -rf /var/lib/apt/lists/*
WORKDIR /replay
COPY replay.py probes.txt ./
ENTRYPOINT ["python", "-u", "replay.py"]
