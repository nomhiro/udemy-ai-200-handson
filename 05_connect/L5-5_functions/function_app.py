"""L5-5 Azure Functions で、注文を受け付けるサーバーレス API。

POST /api/orders に JSON（{"amount": 金額}）を送ると、注文の ID を付けて、
Service Bus のキュー orders にメッセージを入れ、202 Accepted を返します。
- トリガー: HTTP（認可レベル function。関数キーが要る）
- 出力バインド: Service Bus のキュー。接続はアプリ設定 ServiceBusConnection__fullyQualifiedNamespace（マネージド ID）
"""
import json
import uuid

import azure.functions as func

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)


@app.route(route="orders", methods=["POST"])
@app.service_bus_queue_output(arg_name="msg", queue_name="orders", connection="ServiceBusConnection")
def create_order(req: func.HttpRequest, msg: func.Out[str]) -> func.HttpResponse:
    try:
        amount = req.get_json().get("amount")
    except ValueError:
        amount = None
    if not isinstance(amount, (int, float)) or amount <= 0:
        return func.HttpResponse('{"error": "amount must be a positive number"}',
                                 status_code=400, mimetype="application/json")
    order = {"orderId": "f-" + uuid.uuid4().hex[:6], "amount": amount}
    msg.set(json.dumps(order))
    return func.HttpResponse(json.dumps({"accepted": order["orderId"]}),
                             status_code=202, mimetype="application/json")
