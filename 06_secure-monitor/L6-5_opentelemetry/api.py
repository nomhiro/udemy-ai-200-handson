"""チャットの API（L6-5）。/answer?q=<質問> に答える。q=error のときは例外を投げる。"""
import time

from microsoft.opentelemetry import use_microsoft_opentelemetry

# Flask を import する前に初期化する（接続文字列は環境変数 APPLICATIONINSIGHTS_CONNECTION_STRING から読む）
use_microsoft_opentelemetry(enable_azure_monitor=True)

from flask import Flask, jsonify, request  # noqa: E402
from opentelemetry import trace  # noqa: E402

tracer = trace.get_tracer(__name__)
app = Flask(__name__)


@app.get("/answer")
def answer():
    question = request.args.get("q", "")
    # 手で作るスパン。会話の履歴を探す処理のつもりで、0.2秒待つ
    with tracer.start_as_current_span("search-history") as span:
        span.set_attribute("chat.question_length", len(question))
        time.sleep(0.2)
    if question == "error":
        raise ValueError("unsupported question")
    return jsonify(answer=f"you asked: {question}")


if __name__ == "__main__":
    app.run(port=5000)
