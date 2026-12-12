# TuringDB has no Windows build (PyPI wheels are Linux/macOS only), so server + visualiser + a small
# HTTP bridge (official Python client inside) run in this container. Built by scripts/turingdb-start.sh.
FROM python:3.12-slim
RUN pip install --no-cache-dir --root-user-action=ignore turingdb==3.1
COPY turingdb-bridge.py /opt/hnn/turingdb-bridge.py
COPY turingdb-entrypoint.sh /opt/hnn/turingdb-entrypoint.sh
EXPOSE 6666 6667 8080
CMD ["sh", "/opt/hnn/turingdb-entrypoint.sh"]
