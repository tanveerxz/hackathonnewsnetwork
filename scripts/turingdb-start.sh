#!/usr/bin/env bash
# Starts TuringDB (6666) + visualiser (http://localhost:8080) + HNN bridge (6667) in Docker.
# Needs Docker Desktop running. Data persists in the docker volume "hnn-turingdb".
#   bash scripts/turingdb-start.sh           start (builds the image the first time)
#   bash scripts/turingdb-start.sh --reset   wipe the graph data and start clean
#   bash scripts/turingdb-start.sh --stop    stop and remove the container
set -e
cd "$(dirname "$0")"
NAME=hnn-turingdb
if ! docker info >/dev/null 2>&1; then echo "Docker is not running. Start Docker Desktop first."; exit 1; fi
docker rm -f $NAME >/dev/null 2>&1 || true
if [ "$1" = "--stop" ]; then echo "stopped"; exit 0; fi
if [ "$1" = "--reset" ]; then docker volume rm hnn-turingdb >/dev/null 2>&1 || true; fi
docker build -q -t hnn-turingdb -f turingdb.Dockerfile . >/dev/null
MSYS_NO_PATHCONV=1 docker run -d --name $NAME --restart unless-stopped \
  -p 127.0.0.1:6666:6666 -p 127.0.0.1:6667:6667 -p 127.0.0.1:8080:8080 \
  -v hnn-turingdb:/data hnn-turingdb >/dev/null
for i in $(seq 1 60); do
  if curl -s -m 2 http://127.0.0.1:6667/health 2>/dev/null | grep -q '"ok": true'; then
    echo "TuringDB up. Visualiser: http://localhost:8080  (graph: hnn)"; exit 0
  fi
  sleep 1
done
echo "TuringDB did not become healthy. Logs:"; docker logs --tail 30 $NAME; exit 1
