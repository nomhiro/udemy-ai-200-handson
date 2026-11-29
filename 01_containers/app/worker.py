"""第1章のサンプル worker。Service Bus のキューからメッセージを受け取り、1件ずつ処理したことをログに出す。

Container Apps の KEDA のスケール（L1-5）で、キューの長さに合わせて数が増えることを確かめるために使う。
接続文字列は環境変数 SERVICEBUS_CONNECTION、キューの名前は QUEUE_NAME から読む。
"""
import os
import socket
import time

from azure.servicebus import ServiceBusClient

conn = os.environ["SERVICEBUS_CONNECTION"]
queue = os.environ.get("QUEUE_NAME", "orders")
host = socket.gethostname()

with ServiceBusClient.from_connection_string(conn) as client:
    with client.get_queue_receiver(queue_name=queue, max_wait_time=30) as receiver:
        print(f"[{host}] waiting for messages on {queue}", flush=True)
        while True:
            for msg in receiver.receive_messages(max_message_count=1, max_wait_time=30):
                print(f"[{host}] processing: {msg}", flush=True)
                time.sleep(2)  # 処理に時間がかかる仕事のつもり
                receiver.complete_message(msg)
