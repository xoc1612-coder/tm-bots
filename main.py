"""Запуск ботов на Amvera: код tmm_bot1.py берётся из GitHub и кешируется в /data."""
import os
import time
import urllib.request

SRC_URL = "https://raw.githubusercontent.com/xoc1612-coder/tm-bots/main/tmm_bot1.py"
CACHE = "/data/tmm_bot1_cached.py"


def fetch_source() -> str:
    try:
        url = f"{SRC_URL}?v={int(time.time())}"
        with urllib.request.urlopen(url, timeout=60) as r:
            code = r.read().decode("utf-8")
        if len(code) > 10000 and "def main" in code:
            try:
                os.makedirs("/data", exist_ok=True)
                tmp = CACHE + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    f.write(code)
                os.replace(tmp, CACHE)
                print("Код скачан с GitHub и сохранён в кеш", flush=True)
            except Exception as e:  # кеш не критичен
                print("Не удалось сохранить кеш:", e, flush=True)
            return code
    except Exception as e:
        print("Не удалось скачать код из GitHub:", e, flush=True)
    if os.path.exists(CACHE):
        print("Запуск из кеша /data", flush=True)
        with open(CACHE, encoding="utf-8") as f:
            return f.read()
    raise SystemExit("Нет кода: не скачался с GitHub и нет кеша в /data")


if __name__ == "__main__":
    source = fetch_source()
    exec(compile(source, "tmm_bot1.py", "exec"), {"__name__": "__main__", "__file__": "tmm_bot1.py"})
