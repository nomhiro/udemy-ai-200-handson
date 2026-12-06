"""L5-2 Azure Service Bus で、注文のメッセージを受け渡す。

キュー orders に注文を送り、受信側で処理します。金額が 0 以下の注文は、配信不能キューに移します。
受け取っても処理を終えられないメッセージは、最大配信数を超えると、Service Bus が配信不能キューに移します。
トピック order-events では、サブスクリプションの規則で、届く注文を分けます。

使い方:
  python orders.py send            キューに注文を4件送る（1件は金額がマイナス）
  python orders.py process         受け取って処理する。正しい注文は完了、金額が不正な注文は配信不能キューへ
  python orders.py send-one        キューに注文を1件送る（処理に失敗し続ける注文）
  python orders.py fail            受け取っても処理を終えずに戻す（abandon）を繰り返す
  python orders.py dlq             配信不能キューのメッセージを、理由と一緒に見る（取り出さない）
  python orders.py topic-send      トピックに注文を3件送る
  python orders.py topic-receive   サブスクリプション all と large から受け取る
環境変数: SERVICEBUS_NAMESPACE（名前空間の名前）。接続は Microsoft Entra ID（サインインした資格情報）。
"""
import json
import os
import sys

from azure.identity import DefaultAzureCredential
from azure.servicebus import ServiceBusClient, ServiceBusMessage, ServiceBusSubQueue

QUEUE = "orders"
TOPIC = "order-events"
ORDERS = [("o1", 3000), ("o2", -500), ("o3", 12000), ("o4", 800)]


def client():
    host = os.environ["SERVICEBUS_NAMESPACE"] + ".servicebus.windows.net"
    return ServiceBusClient(host, DefaultAzureCredential())


def message(order_id, amount):
    # 本文は JSON。金額はユーザー定義プロパティにも入れて、トピックの規則で使えるようにする
    body = json.dumps({"orderId": order_id, "amount": amount})
    return ServiceBusMessage(body, application_properties={"amount": amount})


def send(c, orders):
    with c.get_queue_sender(QUEUE) as sender:
        sender.send_messages([message(o, a) for o, a in orders])
    print(f"キュー {QUEUE} に {len(orders)} 件を送りました")


def process(c):
    with c.get_queue_receiver(QUEUE, max_wait_time=5) as receiver:
        for msg in receiver.receive_messages(max_message_count=10, max_wait_time=5):
            order = json.loads(str(msg))
            if order["amount"] <= 0:
                receiver.dead_letter_message(msg, reason="InvalidAmount",
                                             error_description="amount must be positive")
                print(f"{order['orderId']}: 金額が不正 → 配信不能キューへ")
            else:
                receiver.complete_message(msg)
                print(f"{order['orderId']}: {order['amount']} 円の注文を処理 → 完了")


def fail(c):
    # 処理の途中で失敗したことにして、メッセージをキューに戻す（abandon）
    for _ in range(5):
        with c.get_queue_receiver(QUEUE, max_wait_time=5) as receiver:
            msgs = receiver.receive_messages(max_message_count=1, max_wait_time=5)
            if not msgs:
                print("キューにメッセージがありません")
                return
            msg = msgs[0]
            order = json.loads(str(msg))
            print(f"{order['orderId']}: {msg.delivery_count + 1} 回目の受信 → 処理に失敗して戻す")
            receiver.abandon_message(msg)


def dlq(c):
    with c.get_queue_receiver(QUEUE, sub_queue=ServiceBusSubQueue.DEAD_LETTER) as receiver:
        msgs = receiver.peek_messages(max_message_count=10)
        print(f"配信不能キュー: {len(msgs)} 件")
        for msg in msgs:
            order = json.loads(str(msg))
            print(f"  {order['orderId']}: {msg.dead_letter_reason}（{msg.dead_letter_error_description}）")


def topic_send(c):
    orders = [("t1", 3000), ("t2", 12000), ("t3", 500)]
    with c.get_topic_sender(TOPIC) as sender:
        sender.send_messages([message(o, a) for o, a in orders])
    print(f"トピック {TOPIC} に {len(orders)} 件を送りました: " + ", ".join(f"{o}={a}" for o, a in orders))


def topic_receive(c):
    for sub in ["all", "large"]:
        with c.get_subscription_receiver(TOPIC, sub, max_wait_time=5) as receiver:
            msgs = receiver.receive_messages(max_message_count=10, max_wait_time=5)
            ids = [json.loads(str(m))["orderId"] for m in msgs]
            print(f"サブスクリプション {sub}: {len(msgs)} 件 {ids}")
            for m in msgs:
                receiver.complete_message(m)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    with client() as c:
        if cmd == "send":
            send(c, ORDERS)
        elif cmd == "send-one":
            send(c, [("o5", 2000)])
        elif cmd == "process":
            process(c)
        elif cmd == "fail":
            fail(c)
        elif cmd == "dlq":
            dlq(c)
        elif cmd == "topic-send":
            topic_send(c)
        elif cmd == "topic-receive":
            topic_receive(c)
        else:
            print(__doc__)


if __name__ == "__main__":
    main()
