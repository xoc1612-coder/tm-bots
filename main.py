"""Запуск ботов на Amvera: код tmm_bot1.py берётся с GitHub (по последнему коммиту) и кешируется в /data."""
import json
import os
import time
import urllib.request

REPO = "xoc1612-coder/tm-bots"
CACHE = "/data/tmm_bot1_cached.py"


def _get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "tm-bots-launcher"})
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read().decode("utf-8")


def _cache_save(code: str):
    try:
        os.makedirs("/data", exist_ok=True)
        tmp = CACHE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(code)
        os.replace(tmp, CACHE)
    except Exception as e:
        print("Кеш не сохранён:", e, flush=True)


def fetch_source() -> str:
    sha = ""
    try:
        info = json.loads(_get(f"https://api.github.com/repos/{REPO}/commits/main"))
        sha = str(info.get("sha") or "")
    except Exception as e:
        print("Не удалось узнать последний коммит:", e, flush=True)
    urls = []
    if sha:
        urls.append(f"https://raw.githubusercontent.com/{REPO}/{sha}/tmm_bot1.py")
    urls.append(f"https://raw.githubusercontent.com/{REPO}/main/tmm_bot1.py?nocache={int(time.time())}")
    for url in urls:
        try:
            code = _get(url)
        except Exception as e:
            print("Не скачалось:", url, e, flush=True)
            continue
        if len(code) > 10000 and "def main" in code:
            _cache_save(code)
            print("Код скачан с GitHub:", url, flush=True)
            return code
    if os.path.exists(CACHE):
        print("Запуск из кеша /data", flush=True)
        with open(CACHE, encoding="utf-8") as f:
            return f.read()
    raise SystemExit("Нет кода: GitHub недоступен и кеша нет")


if __name__ == "__main__":
    source = fetch_source()
    exec(compile(source, "tmm_bot1.py", "exec"), {"__name__": "__main__", "__file__": "tmm_bot1.py"})
