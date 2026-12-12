#!/bin/sh
# Runs inside the container: TuringDB server (6666) + visualiser (8080) + HNN bridge (6667).
turingdb start -i 0.0.0.0 -p 6666 -ui -ui-port 8080 -turing-dir /data -demon &
exec python -u /opt/hnn/turingdb-bridge.py
