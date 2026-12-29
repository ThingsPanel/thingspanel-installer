# Tested companion runtime, separate broker/bridge containers via Compose.
FROM python:3.12-slim-bookworm@sha256:139b4d7d7a59d354cc889099e972f4b3e1652b71ee03209024e74c76660d8ac7
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN groupadd -g 10001 tp-home-broker && useradd --no-create-home -u 10001 -g 10001 -s /usr/sbin/nologin tp-home-broker && groupadd -g 10002 tp-home-bridge && useradd --no-create-home -u 10002 -g 10002 -s /usr/sbin/nologin tp-home-bridge
WORKDIR /opt/tp-home-bridge
COPY release-candidate/runtime-amd64-cp312.lock /tmp/w37.lock
RUN pip install --no-cache-dir --require-hashes -r /tmp/w37.lock && pip check && rm /tmp/w37.lock
COPY bridge.py companion_runtime.py review_runtime.py lan_discovery.py async_bridge.py secure_state.py tp_telemetry.py tp_broker.py tls_ipc.py ipc.py srp_compat.py pair_handler.py async_pair_server.py ./
COPY release-candidate/LICENSE /opt/tp-home-bridge/LICENSE
COPY HAP-python-LICENSE.txt /opt/tp-home-bridge/HAP-python-LICENSE.txt
USER 10002:10002
ENTRYPOINT ["python","-I","/opt/tp-home-bridge/companion_runtime.py"]
