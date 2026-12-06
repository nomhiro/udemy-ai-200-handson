"""L5-3 Azure Event Grid で、カスタム イベントを発行し、Service Bus のキューで受け取る。

カスタム トピックに、文書がアップロードされたことを表すイベントを3件発行します（CloudEvents 1.0 の形）。
イベント サブスクリプションは、subject が /docs/ で始まるイベントだけを、Service Bus のキュー doc-events に届けます。

使い方:
  python events.py publish   トピックにイベントを3件発行する
  python events.py receive   キュー doc-events に届いたイベントを受け取る
環境変数: EVENTGRID_ENDPOINT（トピックのエンドポイント）、SERVICEBUS_NAMESPACE（名前空間の名前）。
接続はどちらも Microsoft Entra ID（サインインした資格情報）。
"""
import json
import os
import sys

from azure.core.messaging import CloudEvent
from azure.eventgrid import EventGridPublisherClient
from azure.identity import DefaultAzureCredential
from azure.servicebus import ServiceBusClient

QUEUE = "doc-events"
FILES = ["/docs/manual.pdf", "/images/logo.png", "/docs/faq.txt"]


def publish():
    client = EventGridPublisherClient(os.environ["EVENTGRID_ENDPOINT"], DefaultAzureCredential())
    events = [CloudEvent(source="/ai200/uploader", type="Contoso.Docs.Uploaded",
                         subject=path, data={"name": path.split("/")[-1]})
              for path in FILES]
    client.send(events)
    print(f"{len(events)} 件を発行しました: " + ", ".join(FILES))


def receive():
    host = os.environ["SERVICEBUS_NAMESPACE"] + ".servicebus.windows.net"
    with ServiceBusClient(host, DefaultAzureCredential()) as c:
        with c.get_queue_receiver(QUEUE, max_wait_time=10) as receiver:
            msgs = receiver.receive_messages(max_message_count=10, max_wait_time=10)
            print(f"キュー {QUEUE} に届いたイベント: {len(msgs)} 件")
            for msg in msgs:
                event = json.loads(str(msg))
                print(f"  subject={event['subject']}  type={event['type']}  data={event['data']}")
                receiver.complete_message(msg)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "publish":
        publish()
    elif cmd == "receive":
        receive()
    else:
        print(__doc__)
