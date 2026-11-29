"""第1章のサンプル Web アプリ（Flask）。同じイメージを ACR・App Service・Container Apps・AKS で使う。

- GET /        : 環境変数 GREETING の文と、イメージのバージョン（APP_VERSION）を返す
- GET /health  : 動いていれば ok を返す（疎通の確かめに使う）
- シークレット（API_KEY）は値を返さず、渡されたかどうかだけを返す
"""
import os
import socket

from flask import Flask, jsonify

app = Flask(__name__)


@app.get("/")
def index():
    return jsonify(
        message=os.environ.get("GREETING", "Hello from a container"),
        version=os.environ.get("APP_VERSION", "unknown"),
        host=socket.gethostname(),
        api_key_set=bool(os.environ.get("API_KEY")),
    )


@app.get("/health")
def health():
    return "ok"
