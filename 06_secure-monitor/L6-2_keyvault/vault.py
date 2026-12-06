"""Key Vault のシークレットを読む（L6-2）。

  python vault.py get [<バージョン>]   … 値とバージョンを表示する（バージョンを省くと最新）
  python vault.py versions            … バージョンの一覧（値は含まない）
"""
import os
import sys

from azure.identity import DefaultAzureCredential
from azure.keyvault.secrets import SecretClient

VAULT_URL = f"https://{os.environ['KEYVAULT_NAME']}.vault.azure.net"
SECRET_NAME = "partner-api-key"

client = SecretClient(vault_url=VAULT_URL, credential=DefaultAzureCredential())


def get(version=None):
    secret = client.get_secret(SECRET_NAME, version=version)
    print(f"value: {secret.value}")
    print(f"version: {secret.properties.version}")


def versions():
    for p in sorted(client.list_properties_of_secret_versions(SECRET_NAME), key=lambda p: p.created_on):
        print(f"{p.created_on:%H:%M:%S}  enabled={p.enabled}  version={p.version}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "get"
    if cmd == "get":
        get(sys.argv[2] if len(sys.argv) > 2 else None)
    elif cmd == "versions":
        versions()
    else:
        sys.exit(__doc__)
