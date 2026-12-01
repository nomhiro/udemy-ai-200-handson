"""L1-5: Service Bus のキューに、メッセージをまとめて送る。

    python send.py 50

接続文字列は環境変数 SERVICEBUS_CONNECTION、キューの名前は QUEUE_NAME（既定 orders）から読む。
送ったメッセージは、Container Apps の worker（../app/worker.py）が1件ずつ受け取って処理する。
"""
import os
import sys

from azure.servicebus import ServiceBusClient, ServiceBusMessage

count = int(sys.argv[1]) if len(sys.argv) > 1 else 50
conn = os.environ["SERVICEBUS_CONNECTION"]
queue = os.environ.get("QUEUE_NAME", "orders")

with ServiceBusClient.from_connection_string(conn) as client:
    with client.get_queue_sender(queue_name=queue) as sender:
        batch = sender.create_message_batch()
        for i in range(1, count + 1):
            batch.add_message(ServiceBusMessage(f"order-{i}"))
        sender.send_messages(batch)

print(f"sent {count} messages to {queue}")
