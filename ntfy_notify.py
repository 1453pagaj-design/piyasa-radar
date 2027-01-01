"""
Piyasa Radar - ntfy.sh Ücretsiz Anlık Telefon Bildirim Modülü
Yazar: Mesut Tazım
"""

import requests
from config import NTFY_TOPIC


def send_ntfy(title: str, message: str, priority: str = "default", tags: str = "chart_with_upwards_trend", topic: str = None) -> bool:
    """
    Üyeliksiz ve ücretsiz ntfy.sh üzerinden telefon uygulamasına push bildirim gönderir.
    """
    ch = topic or NTFY_TOPIC
    if not ch:
        return False

    url = f"https://ntfy.sh/{ch}"
    headers = {
        "Title": title.encode("utf-8"),
        "Priority": priority,
        "Tags": tags,
    }
    try:
        resp = requests.post(url, data=message.encode("utf-8"), headers=headers, timeout=15)
        return resp.ok
    except Exception:
        return False
