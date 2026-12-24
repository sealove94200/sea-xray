#!/usr/bin/env python3
"""Python conversion of sealove9420/like (index.js).

Same environment variables and node formats as the Node version:
  UUID, PORT/SERVER_PORT, SUB_PATH, FILE_PATH, ARGO_DOMAIN, ARGO_AUTH,
  ARGO_PORT, REALITY_PORT, HY2_PORT, S5_PORT, CFIP, CFPORT, NAME,
  BOT_TOKEN, CHAT_ID, NEZHA_SERVER, NEZHA_PORT, NEZHA_KEY,
  UPLOAD_URL, PROJECT_URL, AUTO_ACCESS, SHOW_LOG

Aliases for existing ThunderHosting .env files:
  EDGE_HOST -> ARGO_DOMAIN, EDGE_KEY -> ARGO_AUTH, DOMAIN -> link host,
  TUNNEL=0  -> do not start cloudflared

Differences from the Node version, on purpose:
  * No built-in BOT_TOKEN / CHAT_ID defaults. Telegram only pushes when
    you set both yourself.
  * Binaries come from the same mirrors as the Node version
    (oooen primary, ssss backup: /web /bot /agent /v1), not from
    official release repositories. XRAY_URL / CLOUDFLARED_URL /
    NEZHA_URL can still override a single download.
  * No shared fallback TLS key/certificate. HY2 needs openssl to make
    its own certificate; without it HY2 is skipped.
  * Files are not deleted 90 seconds after start, and the Reality key
    pair / certificate survive restarts.
  * Child processes are restarted if they exit.

Standard library only. Run:  python3 main.py
"""
import base64
import hashlib
import json
import os
import platform
import random
import re
import signal
import string
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def load_dotenv():
    for candidate in (Path(".env"), Path(__file__).resolve().parent / ".env"):
        try:
            lines = candidate.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
        break


load_dotenv()
ENV = os.environ


def env(name, default=""):
    return (ENV.get(name) or default).strip()


def env_bool(name, default=False):
    value = env(name)
    if not value:
        return default
    return value.lower() not in ("0", "false", "no", "disable", "off")


UPLOAD_URL = env("UPLOAD_URL").rstrip("/")
PROJECT_URL = env("PROJECT_URL").rstrip("/")
AUTO_ACCESS = env_bool("AUTO_ACCESS", False)
FILE_PATH = Path(env("FILE_PATH", ".npm"))
SUB_PATH = env("SUB_PATH", "sub").strip("/")
PORT = int(env("SERVER_PORT") or env("PORT") or "3000")
UUID = env("UUID", "550e8400-e29b-41d4-a716-446655440000")
NEZHA_SERVER = env("NEZHA_SERVER")
NEZHA_PORT = env("NEZHA_PORT")
NEZHA_KEY = env("NEZHA_KEY")
ARGO_DOMAIN = env("ARGO_DOMAIN") or env("EDGE_HOST")
ARGO_AUTH = env("ARGO_AUTH") or env("EDGE_KEY")
ARGO_PORT = int(env("ARGO_PORT", "8001"))
S5_PORT = env("S5_PORT")
HY2_PORT = env("HY2_PORT")
REALITY_PORT = env("REALITY_PORT")
CFIP = env("CFIP", "saas.sin.fan")
CFPORT = env("CFPORT", "443")
NAME = env("NAME")
CHAT_ID = env("CHAT_ID")
BOT_TOKEN = env("BOT_TOKEN")
SHOW_LOG = env_bool("SHOW_LOG", True)
TUNNEL = env_bool("TUNNEL", True)
DOMAIN = env("DOMAIN")

INDEX_HTML = base64.b64decode(
    "PCFET0NUWVBFIGh0bWw+CjxodG1sIGxhbmc9InBsIj4KPGhlYWQ+CiAgICA8bWV0YSBjaGFyc2V0PSJVVEYtOCI+CiAgICA8bWV0"
    "YSBuYW1lPSJ2aWV3cG9ydCIgY29udGVudD0id2lkdGg9ZGV2aWNlLXdpZHRoLCBpbml0aWFsLXNjYWxlPTEuMCI+CiAgICA8dGl0"
    "bGU+RWtvLcW7eWNpZSAtIEthbGt1bGF0b3IgV3NrYcW6bmlrYSBFa28tSW5kZXg8L3RpdGxlPgogICAgPHN0eWxlPgogICAgICAg"
    "IDpyb290IHsKICAgICAgICAgICAgLS1wcmltYXJ5OiAjMmU3ZDMyOwogICAgICAgICAgICAtLXByaW1hcnktbGlnaHQ6ICNlOGY1"
    "ZTk7CiAgICAgICAgICAgIC0tYmc6ICNmNGY3ZjY7CiAgICAgICAgICAgIC0tY2FyZC1iZzogI2ZmZmZmZjsKICAgICAgICAgICAg"
    "LS10ZXh0OiAjMzMzMzMzOwogICAgICAgICAgICAtLXRleHQtbGlnaHQ6ICM2NjY2NjY7CiAgICAgICAgICAgIC0tYm9yZGVyOiAj"
    "ZTBlMGUwOwogICAgICAgIH0KCiAgICAgICAgKiB7CiAgICAgICAgICAgIGJveC1zaXppbmc6IGJvcmRlci1ib3g7CiAgICAgICAg"
    "ICAgIG1hcmdpbjogMDsKICAgICAgICAgICAgcGFkZGluZzogMDsKICAgICAgICAgICAgZm9udC1mYW1pbHk6IC1hcHBsZS1zeXN0"
    "ZW0sIEJsaW5rTWFjU3lzdGVtRm9udCwgIlNlZ29lIFVJIiwgUm9ib3RvLCAiSGVsdmV0aWNhIE5ldWUiLCBBcmlhbCwgc2Fucy1z"
    "ZXJpZjsKICAgICAgICB9CgogICAgICAgIGJvZHkgewogICAgICAgICAgICBiYWNrZ3JvdW5kLWNvbG9yOiB2YXIoLS1iZyk7CiAg"
    "ICAgICAgICAgIGNvbG9yOiB2YXIoLS10ZXh0KTsKICAgICAgICAgICAgbGluZS1oZWlnaHQ6IDEuNjsKICAgICAgICAgICAgcGFk"
    "ZGluZzogMjBweDsKICAgICAgICB9CgogICAgICAgIC5jb250YWluZXIgewogICAgICAgICAgICBtYXgtd2lkdGg6IDgwMHB4Owog"
    "ICAgICAgICAgICBtYXJnaW46IDAgYXV0bzsKICAgICAgICB9CgogICAgICAgIGhlYWRlciB7CiAgICAgICAgICAgIHRleHQtYWxp"
    "Z246IGNlbnRlcjsKICAgICAgICAgICAgbWFyZ2luLWJvdHRvbTogMzBweDsKICAgICAgICAgICAgcGFkZGluZzogMjBweCAwOwog"
    "ICAgICAgIH0KCiAgICAgICAgaGVhZGVyIGgxIHsKICAgICAgICAgICAgY29sb3I6IHZhcigtLXByaW1hcnkpOwogICAgICAgICAg"
    "ICBmb250LXNpemU6IDIuNXJlbTsKICAgICAgICAgICAgbWFyZ2luLWJvdHRvbTogMTBweDsKICAgICAgICB9CgogICAgICAgIGhl"
    "YWRlciBwIHsKICAgICAgICAgICAgY29sb3I6IHZhcigtLXRleHQtbGlnaHQpOwogICAgICAgICAgICBmb250LXNpemU6IDEuMXJl"
    "bTsKICAgICAgICB9CgogICAgICAgIC5tYWluLWxheW91dCB7CiAgICAgICAgICAgIGRpc3BsYXk6IGdyaWQ7CiAgICAgICAgICAg"
    "IGdyaWQtdGVtcGxhdGUtY29sdW1uczogMWZyOwogICAgICAgICAgICBnYXA6IDIwcHg7CiAgICAgICAgfQoKICAgICAgICBAbWVk"
    "aWEgKG1pbi13aWR0aDogNzY4cHgpIHsKICAgICAgICAgICAgLm1haW4tbGF5b3V0IHsKICAgICAgICAgICAgICAgIGdyaWQtdGVt"
    "cGxhdGUtY29sdW1uczogM2ZyIDJmcjsKICAgICAgICAgICAgfQogICAgICAgIH0KCiAgICAgICAgLmNhcmQgewogICAgICAgICAg"
    "ICBiYWNrZ3JvdW5kOiB2YXIoLS1jYXJkLWJnKTsKICAgICAgICAgICAgYm9yZGVyLXJhZGl1czogMTJweDsKICAgICAgICAgICAg"
    "cGFkZGluZzogMjRweDsKICAgICAgICAgICAgYm94LXNoYWRvdzogMCA0cHggNnB4IHJnYmEoMCwwLDAsMC4wNSk7CiAgICAgICAg"
    "ICAgIGJvcmRlcjogMXB4IHNvbGlkIHZhcigtLWJvcmRlcik7CiAgICAgICAgfQoKICAgICAgICAuZm9ybS1ncm91cCB7CiAgICAg"
    "ICAgICAgIG1hcmdpbi1ib3R0b206IDIwcHg7CiAgICAgICAgfQoKICAgICAgICAuZm9ybS1ncm91cDpsYXN0LWNoaWxkIHsKICAg"
    "ICAgICAgICAgbWFyZ2luLWJvdHRvbTogMDsKICAgICAgICB9CgogICAgICAgIGxhYmVsIHsKICAgICAgICAgICAgZGlzcGxheTog"
    "YmxvY2s7CiAgICAgICAgICAgIGZvbnQtd2VpZ2h0OiA2MDA7CiAgICAgICAgICAgIG1hcmdpbi1ib3R0b206IDhweDsKICAgICAg"
    "ICAgICAgY29sb3I6IHZhcigtLXRleHQpOwogICAgICAgIH0KCiAgICAgICAgc2VsZWN0IHsKICAgICAgICAgICAgd2lkdGg6IDEw"
    "MCU7CiAgICAgICAgICAgIHBhZGRpbmc6IDEycHg7CiAgICAgICAgICAgIGJvcmRlcjogMnB4IHNvbGlkIHZhcigtLWJvcmRlcik7"
    "CiAgICAgICAgICAgIGJvcmRlci1yYWRpdXM6IDhweDsKICAgICAgICAgICAgYmFja2dyb3VuZC1jb2xvcjogI2ZmZjsKICAgICAg"
    "ICAgICAgZm9udC1zaXplOiAxcmVtOwogICAgICAgICAgICBjb2xvcjogdmFyKC0tdGV4dCk7CiAgICAgICAgICAgIG91dGxpbmU6"
    "IG5vbmU7CiAgICAgICAgICAgIHRyYW5zaXRpb246IGJvcmRlci1jb2xvciAwLjNzOwogICAgICAgIH0KCiAgICAgICAgc2VsZWN0"
    "OmZvY3VzIHsKICAgICAgICAgICAgYm9yZGVyLWNvbG9yOiB2YXIoLS1wcmltYXJ5KTsKICAgICAgICB9CgogICAgICAgIC5yZXN1"
    "bHQtcGFuZWwgewogICAgICAgICAgICB0ZXh0LWFsaWduOiBjZW50ZXI7CiAgICAgICAgICAgIGRpc3BsYXk6IGZsZXg7CiAgICAg"
    "ICAgICAgIGZsZXgtZGlyZWN0aW9uOiBjb2x1bW47CiAgICAgICAgICAgIGp1c3RpZnktY29udGVudDogY2VudGVyOwogICAgICAg"
    "ICAgICBhbGlnbi1pdGVtczogY2VudGVyOwogICAgICAgICAgICBwb3NpdGlvbjogc3RpY2t5OwogICAgICAgICAgICB0b3A6IDIw"
    "cHg7CiAgICAgICAgfQoKICAgICAgICAuc2NvcmUtY2lyY2xlIHsKICAgICAgICAgICAgd2lkdGg6IDE0MHB4OwogICAgICAgICAg"
    "ICBoZWlnaHQ6IDE0MHB4OwogICAgICAgICAgICBib3JkZXItcmFkaXVzOiA1MCU7CiAgICAgICAgICAgIGJhY2tncm91bmQ6IHZh"
    "cigtLXByaW1hcnktbGlnaHQpOwogICAgICAgICAgICBib3JkZXI6IDVweCBzb2xpZCB2YXIoLS1wcmltYXJ5KTsKICAgICAgICAg"
    "ICAgZGlzcGxheTogZmxleDsKICAgICAgICAgICAgZmxleC1kaXJlY3Rpb246IGNvbHVtbjsKICAgICAgICAgICAganVzdGlmeS1j"
    "b250ZW50OiBjZW50ZXI7CiAgICAgICAgICAgIGFsaWduLWl0ZW1zOiBjZW50ZXI7CiAgICAgICAgICAgIG1hcmdpbi1ib3R0b206"
    "IDE1cHg7CiAgICAgICAgICAgIHRyYW5zaXRpb246IGFsbCAwLjNzIGVhc2U7CiAgICAgICAgfQoKICAgICAgICAuc2NvcmUtbnVt"
    "IHsKICAgICAgICAgICAgZm9udC1zaXplOiAzcmVtOwogICAgICAgICAgICBmb250LXdlaWdodDogYm9sZDsKICAgICAgICAgICAg"
    "Y29sb3I6IHZhcigtLXByaW1hcnkpOwogICAgICAgICAgICBsaW5lLWhlaWdodDogMTsKICAgICAgICB9CgogICAgICAgIC5zY29y"
    "ZS11bml0IHsKICAgICAgICAgICAgZm9udC1zaXplOiAwLjlyZW07CiAgICAgICAgICAgIGNvbG9yOiB2YXIoLS10ZXh0LWxpZ2h0"
    "KTsKICAgICAgICB9CgogICAgICAgIC5yYXRpbmctYmFkZ2UgewogICAgICAgICAgICBmb250LXNpemU6IDEuMnJlbTsKICAgICAg"
    "ICAgICAgZm9udC13ZWlnaHQ6IGJvbGQ7CiAgICAgICAgICAgIHBhZGRpbmc6IDZweCAxNnB4OwogICAgICAgICAgICBib3JkZXIt"
    "cmFkaXVzOiAyMHB4OwogICAgICAgICAgICBiYWNrZ3JvdW5kOiB2YXIoLS1wcmltYXJ5KTsKICAgICAgICAgICAgY29sb3I6IHdo"
    "aXRlOwogICAgICAgICAgICBtYXJnaW4tYm90dG9tOiAxNXB4OwogICAgICAgIH0KCiAgICAgICAgLmZlZWRiYWNrLWJveCB7CiAg"
    "ICAgICAgICAgIHRleHQtYWxpZ246IGxlZnQ7CiAgICAgICAgICAgIGJhY2tncm91bmQ6ICNmYWZhZmE7CiAgICAgICAgICAgIGJv"
    "cmRlci1sZWZ0OiA0cHggc29saWQgdmFyKC0tcHJpbWFyeSk7CiAgICAgICAgICAgIHBhZGRpbmc6IDE1cHg7CiAgICAgICAgICAg"
    "IGJvcmRlci1yYWRpdXM6IDAgOHB4IDhweCAwOwogICAgICAgICAgICBmb250LXNpemU6IDAuOTVyZW07CiAgICAgICAgICAgIHdp"
    "ZHRoOiAxMDAlOwogICAgICAgIH0KCiAgICAgICAgLmZlZWRiYWNrLXRpdGxlIHsKICAgICAgICAgICAgZm9udC13ZWlnaHQ6IGJv"
    "bGQ7CiAgICAgICAgICAgIG1hcmdpbi1ib3R0b206IDVweDsKICAgICAgICAgICAgY29sb3I6IHZhcigtLXByaW1hcnkpOwogICAg"
    "ICAgIH0KICAgIDwvc3R5bGU+CjwvaGVhZD4KPGJvZHk+Cgo8ZGl2IGNsYXNzPSJjb250YWluZXIiPgogICAgPGhlYWRlcj4KICAg"
    "ICAgICA8aDE+RWtvLUluZGV4IEthbGt1bGF0b3I8L2gxPgogICAgICAgIDxwPld5Ymllcnogc3dvamUgY29kemllbm5lIG5hd3lr"
    "aSBpIHNwcmF3ZMW6IHN3w7NqIHdza2HFum5payBla29sb2dpY3pueTwvcD4KICAgIDwvaGVhZGVyPgoKICAgIDxkaXYgY2xhc3M9"
    "Im1haW4tbGF5b3V0Ij4KICAgICAgICA8IS0tIEthcnRhIGZvcm11bGFyemEgLS0+CiAgICAgICAgPGRpdiBjbGFzcz0iY2FyZCI+"
    "CiAgICAgICAgICAgIDxkaXYgY2xhc3M9ImZvcm0tZ3JvdXAiPgogICAgICAgICAgICAgICAgPGxhYmVsIGZvcj0iZW5lcmd5Ij4x"
    "LiDFuXLDs2TFgm8gaSB6dcW8eWNpZSBlbmVyZ2lpIHcgZG9tdTwvbGFiZWw+CiAgICAgICAgICAgICAgICA8c2VsZWN0IGlkPSJl"
    "bmVyZ3kiIG9uY2hhbmdlPSJjYWxjdWxhdGVTY29yZSgpIj4KICAgICAgICAgICAgICAgICAgICA8b3B0aW9uIHZhbHVlPSIyNSI+"
    "WmllbG9uYSBlbmVyZ2lhIChPWkUpIC8gRm90b3dvbHRhaWthIC8gxZp3aWFkb21lIG9zemN6xJlkemFuaWU8L29wdGlvbj4KICAg"
    "ICAgICAgICAgICAgICAgICA8b3B0aW9uIHZhbHVlPSIxNSIgc2VsZWN0ZWQ+U3RhbmRhcmRvd2Egc2llxIcgLyBQcnplY2nEmXRu"
    "ZSB6dcW8eWNpZTwvb3B0aW9uPgogICAgICAgICAgICAgICAgICAgIDxvcHRpb24gdmFsdWU9IjUiPld5c29raWUgenXFvHljaWUg"
    "LyBDesSZc3RlIGtvcnp5c3RhbmllIHogdXJ6xIVkemXFhCBvIGR1xbxlaiBtb2N5PC9vcHRpb24+CiAgICAgICAgICAgICAgICA8"
    "L3NlbGVjdD4KICAgICAgICAgICAgPC9kaXY+CgogICAgICAgICAgICA8ZGl2IGNsYXNzPSJmb3JtLWdyb3VwIj4KICAgICAgICAg"
    "ICAgICAgIDxsYWJlbCBmb3I9InRyYW5zcG9ydCI+Mi4gR8WCw7N3bnkgxZtyb2RlayB0cmFuc3BvcnR1PC9sYWJlbD4KICAgICAg"
    "ICAgICAgICAgIDxzZWxlY3QgaWQ9InRyYW5zcG9ydCIgb25jaGFuZ2U9ImNhbGN1bGF0ZVNjb3JlKCkiPgogICAgICAgICAgICAg"
    "ICAgICAgIDxvcHRpb24gdmFsdWU9IjI1Ij5Lb211bmlrYWNqYSBtaWVqc2thIC8gUm93ZXIgLyBQaWVzem8gLyBTYW1vY2jDs2Qg"
    "ZWxla3RyeWN6bnk8L29wdGlvbj4KICAgICAgICAgICAgICAgICAgICA8b3B0aW9uIHZhbHVlPSIxNSIgc2VsZWN0ZWQ+U2Ftb2No"
    "w7NkIGh5YnJ5ZG93eSAvIFdzcMOzbG5lIHByemVqYXpkeSAoY2FycG9vbGluZyk8L29wdGlvbj4KICAgICAgICAgICAgICAgICAg"
    "ICA8b3B0aW9uIHZhbHVlPSI1Ij5TYW1vY2jDs2Qgc3BhbGlub3d5IChqYXpkYSB3IHBvamVkeW5rxJkpPC9vcHRpb24+CiAgICAg"
    "ICAgICAgICAgICA8L3NlbGVjdD4KICAgICAgICAgICAgPC9kaXY+CgogICAgICAgICAgICA8ZGl2IGNsYXNzPSJmb3JtLWdyb3Vw"
    "Ij4KICAgICAgICAgICAgICAgIDxsYWJlbCBmb3I9Indhc3RlIj4zLiBTZWdyZWdhY2phIG9kcGFkw7N3IGkgcGxhc3RpazwvbGFi"
    "ZWw+CiAgICAgICAgICAgICAgICA8c2VsZWN0IGlkPSJ3YXN0ZSIgb25jaGFuZ2U9ImNhbGN1bGF0ZVNjb3JlKCkiPgogICAgICAg"
    "ICAgICAgICAgICAgIDxvcHRpb24gdmFsdWU9IjI1Ij5SeWdvcnlzdHljem5hIHNlZ3JlZ2FjamEgLyBXxYJhc25lIHRvcmJ5IC8g"
    "VW5pa2FuaWUgcGxhc3Rpa3UgKFplcm8gV2FzdGUpPC9vcHRpb24+CiAgICAgICAgICAgICAgICAgICAgPG9wdGlvbiB2YWx1ZT0i"
    "MTUiIHNlbGVjdGVkPk9rYXpqb25hbG5hIHNlZ3JlZ2FjamEgLyBDemFzZW0ga3VwdWrEmSBwbGFzdGlrIGplZG5vcmF6b3d5PC9v"
    "cHRpb24+CiAgICAgICAgICAgICAgICAgICAgPG9wdGlvbiB2YWx1ZT0iNSI+QnJhayBzZWdyZWdhY2ppIC8gRHXFvG8gb3Bha293"
    "YcWEIGplZG5vcmF6b3d5Y2ggaSByZWtsYW3Ds3dlazwvb3B0aW9uPgogICAgICAgICAgICAgICAgPC9zZWxlY3Q+CiAgICAgICAg"
    "ICAgIDwvZGl2PgoKICAgICAgICAgICAgPGRpdiBjbGFzcz0iZm9ybS1ncm91cCI+CiAgICAgICAgICAgICAgICA8bGFiZWwgZm9y"
    "PSJkaWV0Ij40LiBEaWV0YSBpIG5hd3lraSBrb25zdW1lbmNraWU8L2xhYmVsPgogICAgICAgICAgICAgICAgPHNlbGVjdCBpZD0i"
    "ZGlldCIgb25jaGFuZ2U9ImNhbGN1bGF0ZVNjb3JlKCkiPgogICAgICAgICAgICAgICAgICAgIDxvcHRpb24gdmFsdWU9IjI1Ij5X"
    "ZWdhbml6bSBsdWIgd2VnZXRhcmlhbml6bSAvIFByb2R1a3R5IGxva2FsbmUgLyBCcmFrIG1hcm5vd2FuaWEgxbx5d25vxZtjaTwv"
    "b3B0aW9uPgogICAgICAgICAgICAgICAgICAgIDxvcHRpb24gdmFsdWU9IjE1IiBzZWxlY3RlZD5aYmlsYW5zb3dhbmEgZGlldGEg"
    "LyBNYcWCbyBtacSZc2EgLyBSemFka2llIG1hcm5vd2FuaWUgamVkemVuaWE8L29wdGlvbj4KICAgICAgICAgICAgICAgICAgICA8"
    "b3B0aW9uIHZhbHVlPSI1Ij5EdcW8byBtacSZc2EgaSBwcnpldHdvcnpvbmVqIMW8eXdub8WbY2kgLyBDesSZc3RvIHphbWF3aWFt"
    "IG5hIHd5bm9zIC8gTWFybnVqxJkgamVkemVuaWU8L29wdGlvbj4KICAgICAgICAgICAgICAgIDwvc2VsZWN0PgogICAgICAgICAg"
    "ICA8L2Rpdj4KICAgICAgICA8L2Rpdj4KCiAgICAgICAgPCEtLSBLYXJ0YSB3eW5pa8OzdyAtLT4KICAgICAgICA8ZGl2IGNsYXNz"
    "PSJjYXJkIHJlc3VsdC1wYW5lbCI+CiAgICAgICAgICAgIDxkaXYgY2xhc3M9InNjb3JlLWNpcmNsZSI+CiAgICAgICAgICAgICAg"
    "ICA8c3BhbiBjbGFzcz0ic2NvcmUtbnVtIiBpZD0ic2NvcmVEaXNwbGF5Ij42MDwvc3Bhbj4KICAgICAgICAgICAgICAgIDxzcGFu"
    "IGNsYXNzPSJzY29yZS11bml0Ij5wa3Q8L3NwYW4+CiAgICAgICAgICAgIDwvZGl2PgogICAgICAgICAgICA8ZGl2IGNsYXNzPSJy"
    "YXRpbmctYmFkZ2UiIGlkPSJyYXRpbmdEaXNwbGF5Ij5Fa28tTm93aWNqdXN6PC9kaXY+CiAgICAgICAgICAgIDxkaXYgY2xhc3M9"
    "ImZlZWRiYWNrLWJveCI+CiAgICAgICAgICAgICAgICA8ZGl2IGNsYXNzPSJmZWVkYmFjay10aXRsZSI+UmVrb21lbmRhY2phOjwv"
    "ZGl2PgogICAgICAgICAgICAgICAgPGRpdiBpZD0iZmVlZGJhY2tEaXNwbGF5Ij7FgWFkbmllISBNYXN6IGp1xbwgcG9kc3Rhd293"
    "xIUgxZt3aWFkb21vxZvEhyBla29sb2dpY3puxIUuIEFieSB1enlza2HEhyBsZXBzenkgd3luaWssIHNwcsOzYnVqIG9ncmFuaWN6"
    "ecSHIHBsYXN0aWsgamVkbm9yYXpvd3kgbHViIGN6xJnFm2NpZWogd3liaWVyYcSHIGtvbXVuaWthY2rEmSBtaWVqc2vEhS48L2Rp"
    "dj4KICAgICAgICAgICAgPC9kaXY+CiAgICAgICAgPC9kaXY+CiAgICA8L2Rpdj4KPC9kaXY+Cgo8c2NyaXB0PgogICAgZnVuY3Rp"
    "b24gY2FsY3VsYXRlU2NvcmUoKSB7CiAgICAgICAgLy8gUG9iaWVyYW5pZSB3YXJ0b8WbY2kgeiBvcGNqaQogICAgICAgIGNvbnN0"
    "IGVuZXJneSA9IHBhcnNlSW50KGRvY3VtZW50LmdldEVsZW1lbnRCeUlkKCdlbmVyZ3knKS52YWx1ZSk7CiAgICAgICAgY29uc3Qg"
    "dHJhbnNwb3J0ID0gcGFyc2VJbnQoZG9jdW1lbnQuZ2V0RWxlbWVudEJ5SWQoJ3RyYW5zcG9ydCcpLnZhbHVlKTsKICAgICAgICBj"
    "b25zdCB3YXN0ZSA9IHBhcnNlSW50KGRvY3VtZW50LmdldEVsZW1lbnRCeUlkKCd3YXN0ZScpLnZhbHVlKTsKICAgICAgICBjb25z"
    "dCBkaWV0ID0gcGFyc2VJbnQoZG9jdW1lbnQuZ2V0RWxlbWVudEJ5SWQoJ2RpZXQnKS52YWx1ZSk7CgogICAgICAgIC8vIFN1bW93"
    "YW5pZSBwdW5rdMOzdwogICAgICAgIGNvbnN0IHRvdGFsU2NvcmUgPSBlbmVyZ3kgKyB0cmFuc3BvcnQgKyB3YXN0ZSArIGRpZXQ7"
    "CgogICAgICAgIC8vIEFrdHVhbGl6YWNqYSB3eW5pa3UgdGVrc3Rvd2VnbwogICAgICAgIGRvY3VtZW50LmdldEVsZW1lbnRCeUlk"
    "KCdzY29yZURpc3BsYXknKS5pbm5lclRleHQgPSB0b3RhbFNjb3JlOwoKICAgICAgICAvLyBQb2JpZXJhbmllIGVsZW1lbnTDs3cg"
    "RE9NIGRvIHptaWFueSBzdHlsw7N3IGkgdGVrc3TDs3cKICAgICAgICBjb25zdCByYXRpbmdCYWRnZSA9IGRvY3VtZW50LmdldEVs"
    "ZW1lbnRCeUlkKCdyYXRpbmdEaXNwbGF5Jyk7CiAgICAgICAgY29uc3QgZmVlZGJhY2tEaXNwbGF5ID0gZG9jdW1lbnQuZ2V0RWxl"
    "bWVudEJ5SWQoJ2ZlZWRiYWNrRGlzcGxheScpOwogICAgICAgIGNvbnN0IHNjb3JlQ2lyY2xlID0gZG9jdW1lbnQucXVlcnlTZWxl"
    "Y3RvcignLnNjb3JlLWNpcmNsZScpOwoKICAgICAgICAvLyBEeW5hbWljem5hIHptaWFuYSBvY2VuIGkga29sb3LDs3cgdyB6YWxl"
    "xbxub8WbY2kgb2Qgd3luaWt1CiAgICAgICAgaWYgKHRvdGFsU2NvcmUgPj0gODUpIHsKICAgICAgICAgICAgcmF0aW5nQmFkZ2Uu"
    "aW5uZXJUZXh0ID0gIk9icm/FhGNhIFppZW1pIjsKICAgICAgICAgICAgcmF0aW5nQmFkZ2Uuc3R5bGUuYmFja2dyb3VuZCA9ICIj"
    "MWI1ZTIwIjsKICAgICAgICAgICAgc2NvcmVDaXJjbGUuc3R5bGUuYm9yZGVyQ29sb3IgPSAiIzFiNWUyMCI7CiAgICAgICAgICAg"
    "IGZlZWRiYWNrRGlzcGxheS5pbm5lclRleHQgPSAiV3NwYW5pYWxlISBUd8OzaiBzdHlsIMW8eWNpYSBqZXN0IHd5asSFdGtvd28g"
    "bmlza29lbWlzeWpueS4gU3dvaW1pIGR6aWHFgmFuaWFtaSByZWFsbmllIG9kY2nEhcW8YXN6IHBsYW5ldMSZLiBPYnkgdGFrIGRh"
    "bGVqIOKAkyBpbnNwaXJ1aiBpbm55Y2ghIjsKICAgICAgICB9IGVsc2UgaWYgKHRvdGFsU2NvcmUgPj0gNjApIHsKICAgICAgICAg"
    "ICAgcmF0aW5nQmFkZ2UuaW5uZXJUZXh0ID0gIkVrby1Ob3dpY2p1c3oiOwogICAgICAgICAgICByYXRpbmdCYWRnZS5zdHlsZS5i"
    "YWNrZ3JvdW5kID0gIiMyZTdkMzIiOwogICAgICAgICAgICBzY29yZUNpcmNsZS5zdHlsZS5ib3JkZXJDb2xvciA9ICIjMmU3ZDMy"
    "IjsKICAgICAgICAgICAgZmVlZGJhY2tEaXNwbGF5LmlubmVyVGV4dCA9ICJEb2JyeSB3eW5payEgTWFzeiBqdcW8IHBvZHN0YXdv"
    "d8SFIMWbd2lhZG9tb8WbxIcgZWtvbG9naWN6bsSFLiBTcHLDs2J1aiBwb2RqxIXEhyB3eXp3YW5pZSDigJ5aZXJvIFdhc3Rl4oCd"
    "IGx1YiB3cHJvd2FkxbogamVkZW4gZHppZcWEIGJleiBtacSZc2EgdyB0eWdvZG5pdSwgYWJ5IHdlasWbxIcgbmEgd3nFvHN6eSBw"
    "b3ppb20uIjsKICAgICAgICB9IGVsc2UgewogICAgICAgICAgICByYXRpbmdCYWRnZS5pbm5lclRleHQgPSAiV3lzb2tpIMWabGFk"
    "IFfEmWdsb3d5IjsKICAgICAgICAgICAgcmF0aW5nQmFkZ2Uuc3R5bGUuYmFja2dyb3VuZCA9ICIjYzYyODI4IjsKICAgICAgICAg"
    "ICAgc2NvcmVDaXJjbGUuc3R5bGUuYm9yZGVyQ29sb3IgPSAiI2M2MjgyOCI7CiAgICAgICAgICAgIGZlZWRiYWNrRGlzcGxheS5p"
    "bm5lclRleHQgPSAiVXdhZ2EhIFR3b2plIGNvZHppZW5uZSBuYXd5a2kgZ2VuZXJ1asSFIHNwb3J5IMWbbGFkIHfEmWdsb3d5LiBX"
    "YXJ0byB6YWN6xIXEhyBvZCBtYcWCeWNoIHptaWFuLCB0YWtpY2ggamFrIGRva8WCYWRuaWVqc3phIHNlZ3JlZ2FjamEgb2RwYWTD"
    "s3cgY3p5IHd5YsOzciByb3dlcnUgbmEga3LDs3RraWNoIGR5c3RhbnNhY2guIjsKICAgICAgICB9CiAgICB9CgogICAgLy8gVXJ1"
    "Y2hvbWllbmllIGthbGt1bGF0b3JhIHByenkgc3RhcmNpZSBzdHJvbnkKICAgIHdpbmRvdy5vbmxvYWQgPSBjYWxjdWxhdGVTY29y"
    "ZTsKPC9zY3JpcHQ+Cgo8L2JvZHk+CjwvaHRtbD4K"
)

sub_content = None
private_key = ""
public_key = ""
state = {"domain": "", "telegram_domain": ""}
children = {}
children_lock = threading.Lock()
links_ready = threading.Event()


def log(*args):
    if SHOW_LOG:
        print(*args, flush=True)


def always_log(message):
    print(message, flush=True)


def valid_port(value):
    try:
        return 1 <= int(str(value).strip()) <= 65535
    except (TypeError, ValueError):
        return False


def random_name():
    return "".join(random.choice(string.ascii_lowercase) for _ in range(6))


FILE_PATH.mkdir(parents=True, exist_ok=True)
npm_name, web_name, bot_name, php_name = (random_name() for _ in range(4))
npm_path = FILE_PATH / npm_name      # nezha agent (v0 style name kept)
php_path = FILE_PATH / php_name      # nezha agent (v1 style name kept)
web_path = FILE_PATH / web_name      # xray
bot_path = FILE_PATH / bot_name      # cloudflared
sub_path = FILE_PATH / "sub.txt"
list_path = FILE_PATH / "list.txt"
boot_log_path = FILE_PATH / "boot.log"
config_path = FILE_PATH / "config.json"
cert_path = FILE_PATH.resolve() / "cert.pem"
key_path = FILE_PATH.resolve() / "private.key"


def http_request(url, data=None, headers=None, timeout=10, method=None):
    req = urllib.request.Request(
        url,
        data=data,
        headers={"User-Agent": "Mozilla/5.0", **(headers or {})},
        method=method or ("POST" if data is not None else "GET"),
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read()


def post_json(url, payload, timeout=15):
    return http_request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        timeout=timeout,
    )


def delete_nodes():
    """Ask UPLOAD_URL to drop the previous run's nodes, like the original."""
    if not UPLOAD_URL or not sub_path.exists():
        return
    try:
        old = base64.b64decode(sub_path.read_text(encoding="utf-8")).decode("utf-8", "ignore")
        nodes = [x for x in old.splitlines()
                 if re.match(r"(vless|vmess|trojan|hysteria2|socks)://", x)]
        if nodes:
            post_json(UPLOAD_URL + "/api/delete-nodes", {"nodes": nodes})
    except Exception:
        pass


def cleanup_old_binaries():
    manifest = FILE_PATH / ".bins"
    try:
        for name in manifest.read_text().splitlines():
            target = FILE_PATH / Path(name).name
            if target.is_file():
                target.unlink()
    except OSError:
        pass
    try:
        manifest.write_text("\n".join([npm_name, web_name, bot_name, php_name]))
    except OSError:
        pass


# --- X25519 (pure Python, once at startup) ---------------------------------
def _x25519(scalar_bytes, u=9):
    p = 2 ** 255 - 19
    k = bytearray(scalar_bytes)
    k[0] &= 248
    k[31] &= 127
    k[31] |= 64
    n = int.from_bytes(k, "little")
    x1, x2, z2, x3, z3, swap = u, 1, 0, u, 1, 0
    a24 = 121665
    for t in range(254, -1, -1):
        bit = (n >> t) & 1
        swap ^= bit
        if swap:
            x2, x3 = x3, x2
            z2, z3 = z3, z2
        swap = bit
        a = (x2 + z2) % p
        aa = a * a % p
        b = (x2 - z2) % p
        bb = b * b % p
        e = (aa - bb) % p
        c = (x3 + z3) % p
        d = (x3 - z3) % p
        da = d * a % p
        cb = c * b % p
        x3 = (da + cb) ** 2 % p
        z3 = x1 * (da - cb) ** 2 % p
        x2 = aa * bb % p
        z2 = e * (aa + a24 * e) % p
    if swap:
        x2, x3 = x3, x2
        z2, z3 = z3, z2
    return (x2 * pow(z2, p - 2, p) % p).to_bytes(32, "little")


def _b64url(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def generate_or_load_key_pair():
    global private_key, public_key
    key_file = FILE_PATH / "key.txt"
    if key_file.exists():
        text = key_file.read_text(encoding="utf-8", errors="ignore")
        priv = re.search(r"PrivateKey:\s*(\S+)", text)
        pub = re.search(r"PublicKey:\s*(\S+)", text)
        if priv and pub:
            private_key, public_key = priv.group(1), pub.group(1)
            log("Private Key:", private_key)
            log("Public Key:", public_key)
            return
    raw_private = os.urandom(32)
    private_key = _b64url(raw_private)
    public_key = _b64url(_x25519(raw_private))
    key_file.write_text(f"PrivateKey: {private_key}\nPublicKey: {public_key}\n", encoding="utf-8")
    log("Private Key:", private_key)
    log("Public Key:", public_key)


def ensure_tls_certificates():
    """Return True when cert/key exist. No shared fallback key."""
    if cert_path.exists() and key_path.exists():
        return True
    cert_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(
            ["openssl", "ecparam", "-genkey", "-name", "prime256v1",
             "-out", str(key_path)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(
            ["openssl", "req", "-new", "-x509", "-days", "3650",
             "-key", str(key_path), "-out", str(cert_path),
             "-subj", "/CN=bing.com"],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception as exc:
        log("HY2 certificate failed (openssl missing?):", exc)
        return False


def certificate_fingerprint():
    try:
        text = cert_path.read_text(encoding="utf-8", errors="ignore")
        match = re.search(r"-----BEGIN CERTIFICATE-----([\s\S]+?)-----END CERTIFICATE-----", text)
        if not match:
            return ""
        der = base64.b64decode(re.sub(r"\s", "", match.group(1)))
        digest = hashlib.sha256(der).hexdigest().upper()
        return ":".join(digest[i:i + 2] for i in range(0, len(digest), 2))
    except Exception:
        return ""


def generate_config():
    sniffing = {"enabled": True, "destOverride": ["http", "tls", "quic"],
                "metadataOnly": False}
    config = {
        "log": {"access": "/dev/null", "error": "/dev/null", "loglevel": "none"},
        "inbounds": [
            {
                "tag": "vless-fallback-in", "port": ARGO_PORT, "listen": "::",
                "protocol": "vless",
                "settings": {
                    "clients": [{"id": UUID, "flow": "xtls-rprx-vision"}],
                    "decryption": "none",
                    "fallbacks": [
                        {"dest": 3001},
                        {"path": "/vless-argo", "dest": 3002},
                        {"path": "/vmess-argo", "dest": 3003},
                        {"path": "/trojan-argo", "dest": 3004},
                    ],
                },
                "streamSettings": {"network": "tcp"},
            },
            {
                "tag": "vless-tcp-in", "port": 3001, "listen": "127.0.0.1",
                "protocol": "vless",
                "settings": {"clients": [{"id": UUID}], "decryption": "none"},
                "streamSettings": {"network": "tcp", "security": "none"},
            },
            {
                "tag": "vless-ws-in", "port": 3002, "listen": "127.0.0.1",
                "protocol": "vless",
                "settings": {"clients": [{"id": UUID, "level": 0}],
                             "decryption": "none"},
                "streamSettings": {"network": "ws", "security": "none",
                                   "wsSettings": {"path": "/vless-argo"}},
                "sniffing": sniffing,
            },
            {
                "tag": "vmess-ws-in", "port": 3003, "listen": "127.0.0.1",
                "protocol": "vmess",
                "settings": {"clients": [{"id": UUID, "alterId": 0}]},
                "streamSettings": {"network": "ws",
                                   "wsSettings": {"path": "/vmess-argo"}},
                "sniffing": sniffing,
            },
            {
                "tag": "trojan-ws-in", "port": 3004, "listen": "127.0.0.1",
                "protocol": "trojan",
                "settings": {"clients": [{"password": UUID}]},
                "streamSettings": {"network": "ws", "security": "none",
                                   "wsSettings": {"path": "/trojan-argo"}},
                "sniffing": sniffing,
            },
        ],
        "dns": {"servers": ["https+local://8.8.8.8/dns-query"]},
        "outbounds": [
            {"protocol": "freedom", "tag": "direct"},
            {"protocol": "blackhole", "tag": "block"},
        ],
    }
    if valid_port(REALITY_PORT):
        config["inbounds"].append({
            "tag": "vless-in", "listen": "::", "port": int(REALITY_PORT),
            "protocol": "vless",
            "settings": {"clients": [{"id": UUID, "flow": "xtls-rprx-vision"}],
                         "decryption": "none"},
            "streamSettings": {
                "network": "raw", "security": "reality",
                "realitySettings": {
                    "show": False, "dest": "www.iij.ad.jp:443", "xver": 0,
                    "serverNames": ["www.iij.ad.jp"],
                    "privateKey": private_key, "shortIds": [""],
                },
            },
        })
    if valid_port(HY2_PORT):
        config["inbounds"].append({
            "tag": "hysteria-in", "listen": "::", "port": int(HY2_PORT),
            "protocol": "hysteria",
            "settings": {"version": 2, "clients": [{"auth": UUID}]},
            "streamSettings": {
                "network": "hysteria",
                "hysteriaSettings": {
                    "version": 2,
                    "masquerade": {"type": "proxy", "url": "https://bing.com"},
                },
                "security": "tls",
                "tlsSettings": {
                    "alpn": ["h3"],
                    "certificates": [{"certificateFile": str(cert_path),
                                      "keyFile": str(key_path)}],
                },
            },
        })
    if valid_port(S5_PORT):
        config["inbounds"].append({
            "tag": "s5-in", "listen": "::", "port": int(S5_PORT),
            "protocol": "socks",
            "settings": {
                "auth": "password",
                "accounts": [{"user": UUID[:8], "pass": UUID[-12:]}],
                "udp": True,
            },
        })
    config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")


def is_arm():
    return platform.machine().lower() in ("arm", "arm64", "aarch64")


def download(url, dest):
    log("Download", Path(dest).name, "from", url)
    tmp = Path(str(dest) + ".download")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=180) as resp, open(tmp, "wb") as out:
        while True:
            chunk = resp.read(262144)
            if not chunk:
                break
            out.write(chunk)
    tmp.replace(dest)
    log("Download", Path(dest).name, "successfully")


def fetch_binaries():
    arm = is_arm()
    primary = "https://arm64.oooen.com" if arm else "https://amd64.oooen.com"
    backup = "https://arm64.ssss.nyc.mn" if arm else "https://amd64.ssss.nyc.mn"

    def fetch(dest, suffix, override_env):
        override = env(override_env)
        urls = [override] if override else [primary + suffix, backup + suffix]
        last_error = None
        for url in urls:
            try:
                download(url, dest)
                return
            except Exception as exc:
                last_error = exc
                log("Download", Path(dest).name, "failed:", exc)
                if url != urls[-1]:
                    log("Retrying", Path(dest).name, "from backup source")
        raise last_error

    fetch(web_path, "/web", "XRAY_URL")
    if TUNNEL:
        fetch(bot_path, "/bot", "CLOUDFLARED_URL")
    if NEZHA_SERVER and NEZHA_KEY:
        if NEZHA_PORT:
            fetch(npm_path, "/agent", "NEZHA_URL")
        else:
            fetch(php_path, "/v1", "NEZHA_URL")

    for path in (npm_path, php_path, web_path, bot_path):
        if path.exists():
            path.chmod(0o755)


def run_child(name, command):
    """Start a child and restart it if it exits."""
    def worker():
        while True:
            try:
                proc = subprocess.Popen(
                    [str(c) for c in command],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                with children_lock:
                    children[name] = proc
                log(name, "is running")
                proc.wait()
                log(name, "exited", proc.returncode, "restarting in 5s")
            except Exception as exc:
                log(name, "running error:", exc)
            time.sleep(5)
    threading.Thread(target=worker, daemon=True, name=name).start()


def start_nezha():
    if not (NEZHA_SERVER and NEZHA_KEY):
        log("NEZHA variable is empty, skip running")
        return
    server = NEZHA_SERVER
    port = NEZHA_PORT
    if not port and ":" in server:
        port = server.rsplit(":", 1)[-1]
    elif port and ":" not in server:
        server = f"{server}:{port}"
    tls = port in ("443", "8443", "2096", "2087", "2083", "2053")
    if NEZHA_PORT:
        # Original /agent binary: v0 style command line.
        command = [npm_path.resolve(), "-s", f"{NEZHA_SERVER}:{NEZHA_PORT}",
                   "-p", NEZHA_KEY]
        if tls:
            command.append("--tls")
        command += ["--disable-auto-update", "--report-delay", "4",
                    "--skip-conn", "--skip-procs"]
        run_child("nezha", command)
        return
    # Original /v1 binary: config.yaml style.
    config = "\n".join([
        f"client_secret: {json.dumps(NEZHA_KEY)}",
        "debug: false",
        "disable_auto_update: true",
        "disable_command_execute: false",
        "disable_force_update: true",
        "disable_nat: false",
        "disable_send_query: false",
        "gpu: false",
        "insecure_tls: true",
        "ip_report_period: 1800",
        "report_delay: 4",
        f"server: {json.dumps(server)}",
        "skip_connection_count: true",
        "skip_procs_count: true",
        "temperature: false",
        f"tls: {'true' if tls else 'false'}",
        "use_gitee_to_upgrade: false",
        "use_ipv6_country_code: false",
        f"uuid: {json.dumps(UUID)}",
        "",
    ])
    yaml_path = FILE_PATH / "config.yaml"
    yaml_path.write_text(config, encoding="utf-8")
    run_child("nezha", [php_path.resolve(), "-c", yaml_path.resolve()])


def argo_type():
    if not ARGO_AUTH or not ARGO_DOMAIN:
        log("ARGO_DOMAIN or ARGO_AUTH is empty, use quick tunnels")
        return
    if "TunnelSecret" in ARGO_AUTH:
        (FILE_PATH / "tunnel.json").write_text(ARGO_AUTH, encoding="utf-8")
        try:
            tunnel_id = json.loads(ARGO_AUTH).get("TunnelID", "")
        except Exception:
            tunnel_id = ""
        yml = (
            f"\n  tunnel: {tunnel_id}\n"
            f"  credentials-file: {FILE_PATH / 'tunnel.json'}\n"
            "  protocol: http2\n  \n  ingress:\n"
            f"    - hostname: {ARGO_DOMAIN}\n"
            f"      service: http://localhost:{ARGO_PORT}\n"
            "      originRequest:\n"
            "        noTLSVerify: true\n"
            "    - service: http_status:404\n  "
        )
        (FILE_PATH / "tunnel.yml").write_text(yml, encoding="utf-8")
    else:
        log(f"Using token connect to tunnel, please set {ARGO_PORT} in cloudflare")


def cloudflared_command():
    base = [str(bot_path.resolve()), "tunnel", "--edge-ip-version", "auto",
            "--no-autoupdate", "--protocol", "http2"]
    if re.fullmatch(r"[A-Za-z0-9=]{120,250}", ARGO_AUTH or ""):
        return base + ["run", "--token", ARGO_AUTH]
    if "TunnelSecret" in (ARGO_AUTH or ""):
        return [str(bot_path.resolve()), "tunnel", "--edge-ip-version", "auto",
                "--config", str((FILE_PATH / "tunnel.yml").resolve()), "run"]
    return base + ["--logfile", str(boot_log_path.resolve()),
                   "--loglevel", "info",
                   "--url", f"http://localhost:{ARGO_PORT}"]


def run_cloudflared():
    fixed = bool(ARGO_AUTH and ARGO_DOMAIN)
    while True:
        proc = None
        try:
            if not fixed:
                boot_log_path.write_text("", encoding="utf-8")
            proc = subprocess.Popen(
                cloudflared_command(),
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            with children_lock:
                children["cloudflared"] = proc
            log("cloudflared is running")
            if fixed:
                if state["domain"] != ARGO_DOMAIN:
                    state["domain"] = ARGO_DOMAIN
                    log("ARGO_DOMAIN:", ARGO_DOMAIN)
                    generate_links(ARGO_DOMAIN)
            else:
                deadline = time.time() + 180
                while time.time() < deadline and proc.poll() is None:
                    try:
                        text = boot_log_path.read_text(encoding="utf-8", errors="ignore")
                    except OSError:
                        text = ""
                    match = re.search(r"https?://([^ ]*trycloudflare\.com)/?", text)
                    if match:
                        domain = match.group(1)
                        if domain != state["domain"]:
                            state["domain"] = domain
                            log("ArgoDomain:", domain)
                            generate_links(domain)
                        break
                    time.sleep(1)
                else:
                    log("ArgoDomain not found, re-running cloudflared")
                    proc.terminate()
            proc.wait()
            log("cloudflared exited", proc.returncode, "restarting in 5s")
        except Exception as exc:
            log("cloudflared running error:", exc)
            if proc and proc.poll() is None:
                proc.terminate()
        time.sleep(5)


def get_meta_info():
    try:
        _, body = http_request("https://api.ip.sb/geoip", timeout=3)
        data = json.loads(body)
        if data.get("country_code") and data.get("isp"):
            return re.sub(r"\s+", "_", f"{data['country_code']}-{data['isp']}")
    except Exception:
        pass
    try:
        _, body = http_request("http://ip-api.com/json", timeout=3)
        data = json.loads(body)
        if data.get("status") == "success" and data.get("countryCode") and data.get("org"):
            return re.sub(r"\s+", "_", f"{data['countryCode']}-{data['org']}")
    except Exception:
        pass
    return "Unknown"


def get_server_ip():
    for url, bracket in (("http://ipv4.ip.sb", False), ("http://ipv6.ip.sb", True)):
        try:
            _, body = http_request(url, timeout=3)
            ip = body.decode().strip()
            if ip:
                return f"[{ip}]" if bracket else ip
        except Exception:
            continue
    return ""


def generate_links(argo_domain):
    global sub_content
    meta = get_meta_info()
    node_name = f"{NAME}-{meta}" if NAME else meta
    server_ip = get_server_ip()
    time.sleep(2)
    vmess = {
        "v": "2", "ps": node_name, "add": CFIP, "port": CFPORT, "id": UUID,
        "aid": "0", "scy": "auto", "net": "ws", "type": "none",
        "host": argo_domain, "path": "/vmess-argo?ed=2560", "tls": "tls",
        "sni": argo_domain, "alpn": "", "fp": "firefox",
    }
    links = (
        f"\nvless://{UUID}@{CFIP}:{CFPORT}?encryption=none&security=tls"
        f"&sni={argo_domain}&fp=firefox&type=ws&host={argo_domain}"
        f"&path=%2Fvless-argo%3Fed%3D2560#{node_name}\n"
        f"\nvmess://{base64.b64encode(json.dumps(vmess).encode()).decode()}\n"
        f"\ntrojan://{UUID}@{CFIP}:{CFPORT}?security=tls&sni={argo_domain}"
        f"&fp=firefox&type=ws&host={argo_domain}"
        f"&path=%2Ftrojan-argo%3Fed%3D2560#{node_name}\n    "
    )
    if valid_port(HY2_PORT):
        fingerprint = certificate_fingerprint()
        pin = ("&pinSHA256=" + urllib.parse.quote(fingerprint, safe="")) if fingerprint else ""
        links += (f"\nhysteria2://{UUID}@{server_ip}:{HY2_PORT}/"
                  f"?sni=www.bing.com&insecure=0&alpn=h3&obfs=none{pin}#{node_name}")
    if valid_port(REALITY_PORT):
        links += (f"\nvless://{UUID}@{server_ip}:{REALITY_PORT}"
                  f"?encryption=none&flow=xtls-rprx-vision&security=reality"
                  f"&sni=www.iij.ad.jp&fp=firefox&pbk={public_key}"
                  f"&type=tcp&headerType=none#{node_name}")
    if valid_port(S5_PORT):
        auth = base64.b64encode(f"{UUID[:8]}:{UUID[-12:]}".encode()).decode()
        links += f"\nsocks://{auth}@{server_ip}:{S5_PORT}#{node_name}"
    sub_content = base64.b64encode(links.encode()).decode()
    log(sub_content)
    sub_path.write_text(sub_content, encoding="utf-8")
    list_path.write_text(links, encoding="utf-8")
    log(f"{FILE_PATH}/sub.txt saved successfully")
    links_ready.set()
    threading.Thread(target=upload_nodes, daemon=True).start()
    threading.Thread(target=send_telegram, daemon=True).start()
    return links


def upload_nodes():
    try:
        if UPLOAD_URL and PROJECT_URL:
            status, _ = post_json(
                UPLOAD_URL + "/api/add-subscriptions",
                {"subscription": [f"{PROJECT_URL}/{SUB_PATH}"]})
            if status == 200:
                log("Subscription uploaded successfully")
            return
        if not UPLOAD_URL or not list_path.exists():
            return
        nodes = [x for x in list_path.read_text(encoding="utf-8").splitlines()
                 if re.match(r"(vless|vmess|trojan|hysteria2|socks)://", x)]
        if not nodes:
            return
        status, _ = post_json(UPLOAD_URL + "/api/add-nodes", {"nodes": nodes})
        if status == 200:
            log("Nodes uploaded successfully")
    except Exception:
        pass


def send_telegram():
    if not BOT_TOKEN or not CHAT_ID:
        log("TG variables is empty, Skipping push nodes to TG")
        return
    domain = state["domain"]
    if domain and state["telegram_domain"] == domain:
        return
    try:
        content = sub_path.read_text(encoding="utf-8")
        escaped_name = re.sub(r"([_*\[\]()~`>#+=|{}.!-])", r"\\\1", NAME)
        post_json(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            {
                "chat_id": CHAT_ID,
                "text": f"**{escaped_name}节点推送**\n```{content}```",
                "parse_mode": "MarkdownV2",
            })
        state["telegram_domain"] = domain
        log("Telegram message sent successfully")
    except Exception as exc:
        log("Failed to send Telegram message:", exc)


def add_visit_task():
    if not AUTO_ACCESS or not PROJECT_URL:
        log("Skipping adding automatic access task")
        return
    try:
        post_json("https://oooo.serv00.net/add-url", {"url": PROJECT_URL})
        log("automatic access task added successfully")
    except Exception as exc:
        log("Add automatic access task faild:", exc)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/" + SUB_PATH:
            content = sub_content
            if not content:
                try:
                    content = sub_path.read_text(encoding="utf-8")
                except OSError:
                    content = None
            if content:
                self.respond(200, content.encode(), "text/plain; charset=utf-8")
            else:
                self.respond(
                    503,
                    b"Subscription content not yet available, please try again later.",
                    "text/plain; charset=utf-8")
            return
        if path == "/":
            page = INDEX_HTML
            local = Path(__file__).resolve().parent / "index.html"
            try:
                if local.exists():
                    page = local.read_bytes()
            except OSError:
                pass
            self.respond(200, page, "text/html; charset=utf-8")
            return
        self.respond(404, b"Not Found", "text/plain; charset=utf-8")

    def respond(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def start_server():
    global HY2_PORT
    try:
        if UUID == "550e8400-e29b-41d4-a716-446655440000":
            log("WARNING: UUID is the public default, set your own UUID")
        argo_type()
        delete_nodes()
        cleanup_old_binaries()
        if valid_port(REALITY_PORT):
            generate_or_load_key_pair()
        if valid_port(HY2_PORT) and not ensure_tls_certificates():
            HY2_PORT = ""
        generate_config()
        fetch_binaries()
        start_nezha()
        run_child("xray", [web_path.resolve(), "-c", config_path.resolve()])
        time.sleep(1)
        if TUNNEL:
            threading.Thread(target=run_cloudflared, daemon=True,
                             name="cloudflared").start()
            links_ready.wait(timeout=60)
        else:
            domain = DOMAIN or ARGO_DOMAIN or "localhost"
            state["domain"] = domain
            generate_links(domain)
        add_visit_task()
        always_log("App is running")
    except Exception as exc:
        log("Error in startserver:", exc)


def main():
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    threading.Thread(target=start_server, daemon=True).start()
    always_log(f"http server is running on {PORT}!")

    def stop(signum, frame):
        with children_lock:
            procs = list(children.values())
        for proc in procs:
            try:
                proc.terminate()
            except Exception:
                pass
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        server.serve_forever()
    finally:
        stop(None, None)


if __name__ == "__main__":
    main()
