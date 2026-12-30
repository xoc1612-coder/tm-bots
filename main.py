"""Запуск ботов на Amvera: код tmm_bot1.py и сайт noxbox_site.html берутся с GitHub (по последнему коммиту) и кешируются в /data."""
import json
import os
import time
import urllib.request

REPO = "xoc1612-coder/tm-bots"
CACHE = "/data/tmm_bot1_cached.py"
SITE_CACHE = "/data/noxbox_site_cached.html"


def _get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "tm-bots-launcher"})
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read().decode("utf-8")


def _save(path: str, text: str):
    try:
        os.makedirs("/data", exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except Exception as e:
        print("Кеш не сохранён:", e, flush=True)


def _cache_save(code: str):
    _save(CACHE, code)


def fetch_source():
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
            return code, sha
    if os.path.exists(CACHE):
        print("Запуск из кеша /data", flush=True)
        with open(CACHE, encoding="utf-8") as f:
            return f.read(), sha
    raise SystemExit("Нет кода: GitHub недоступен и кеша нет")


def fetch_site(sha: str) -> bool:
    """Скачивает сайт NOX BOXING TM в /data; при сбое оставляет прошлый кеш."""
    urls = []
    if sha:
        urls.append(f"https://raw.githubusercontent.com/{REPO}/{sha}/noxbox_site.html")
    urls.append(f"https://raw.githubusercontent.com/{REPO}/main/noxbox_site.html?nocache={int(time.time())}")
    for url in urls:
        try:
            page = _get(url)
        except Exception as e:
            print("Сайт не скачался:", url, e, flush=True)
            continue
        if len(page) > 1000 and "<html" in page.lower():
            _save(SITE_CACHE, page)
            print("Сайт скачан с GitHub:", url, flush=True)
            return True
    if os.path.exists(SITE_CACHE):
        print("Сайт из кеша /data", flush=True)
        return True
    print("Сайт NOXBOX не найден", flush=True)
    return False


if __name__ == "__main__":
    source, sha = fetch_source()
    if fetch_site(sha):
        os.environ["NOXBOX_SITE_FILE"] = SITE_CACHE
    exec(compile(source, "tmm_bot1.py", "exec"), {"__name__": "__main__", "__file__": "tmm_bot1.py"})
