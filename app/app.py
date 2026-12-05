import os
import socket
import time

from flask import Flask, jsonify, request

app = Flask(__name__)

VERSION = os.getenv("APP_VERSION", "v1")
POD_NAME = os.getenv("POD_NAME", socket.gethostname())


@app.route("/")
def index():
    return jsonify(
        mensaje="Hola GitOps con Argo CD",
        version=VERSION,
        pod=POD_NAME,
    )


@app.route("/health")
def health():
    return "OK", 200


@app.route("/load")
def load():
    """Consume CPU durante N segundos (por defecto 5) para probar el HPA."""
    try:
        segundos = min(int(request.args.get("seconds", 5)), 30)
    except ValueError:
        segundos = 5
    fin = time.time() + segundos
    while time.time() < fin:
        sum(i * i for i in range(10000))
    return jsonify(mensaje=f"CPU consumida durante {segundos}s", pod=POD_NAME)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
