"""App Configuration から構成を読む（L6-3）。

  python config_app.py show    … ラベル無しと prod を重ねて読み、表示する
  python config_app.py watch   … 10秒ごとに refresh() を呼び、model を表示する（60秒）
"""
import os
import sys
import time

from azure.appconfiguration.provider import SettingSelector, WatchKey, load
from azure.identity import DefaultAzureCredential

ENDPOINT = os.environ["AZURE_APPCONFIG_ENDPOINT"]
credential = DefaultAzureCredential()

config = load(
    endpoint=ENDPOINT,
    credential=credential,
    selects=[
        SettingSelector(key_filter="chat:*", label_filter="\0"),
        SettingSelector(key_filter="chat:*", label_filter="prod"),
    ],
    trim_prefixes=["chat:"],
    keyvault_credential=credential,
    refresh_on=[WatchKey("sentinel")],
    refresh_interval=10,
)


def show():
    for key in sorted(config.keys()):
        print(f"{key} = {config[key]}")


def watch():
    for _ in range(7):
        config.refresh()
        print(f"{time.strftime('%H:%M:%S')}  model = {config['model']}")
        time.sleep(10)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "show"
    if cmd == "show":
        show()
    elif cmd == "watch":
        watch()
    else:
        sys.exit(__doc__)
