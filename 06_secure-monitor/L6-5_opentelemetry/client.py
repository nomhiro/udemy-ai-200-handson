"""API を呼ぶクライアント（L6-5）。質問を1つずつ送り、トレース ID を表示する。"""
import time

from microsoft.opentelemetry import use_microsoft_opentelemetry

use_microsoft_opentelemetry(enable_azure_monitor=True)

import requests  # noqa: E402
from opentelemetry import trace  # noqa: E402

tracer = trace.get_tracer(__name__)
QUESTIONS = ["hello", "what is kql", "error", "trace please", "bye"]

for q in QUESTIONS:
    with tracer.start_as_current_span("ask") as span:
        span.set_attribute("chat.question", q)
        resp = requests.get("http://localhost:5000/answer", params={"q": q}, timeout=10)
        trace_id = format(span.get_span_context().trace_id, "032x")
        print(f"{q:<14} -> {resp.status_code}  trace_id={trace_id}")
    time.sleep(1)

# 送り残しを送ってから終わる
trace.get_tracer_provider().force_flush()
