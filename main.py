"""ربات همیشه‌روشن برای اجرا روی FadeHost (یا هر سرور).

حلقه هر ~۵۰ ثانیه:
  1) دانلود تازه‌ی auctions.json و state.json از گیت‌هاب
  2) یک چرخه‌ی searchbot (جواب پیام‌های کاربران + اطلاع‌رسانی شهر)
  3) یک دسته‌ی publish (حداکثر ۲۵ پست در کانال)
  4) آپلود bot_state.json و user_prefs.json به گیت‌هاب

متغیرهای محیطی لازم:
  TELEGRAM_BOT_TOKEN  — توکن ربات (FadeHost خودش می‌گذارد)
  GH_TOKEN            — PAT گیت‌هاب با دسترسی Contents Read/Write روی greenmanlo/mazayde-data
"""
import json, os, base64, time, traceback, urllib.request, urllib.error

import searchbot as sb
import publish as pub

REPO = "greenmanlo/mazayde-data"
CYCLE_SEC = 50
DATA_FILES_DOWN = ["data/auctions.json", "data/state.json", "data/bot_state.json", "data/user_prefs.json"]
DATA_FILES_UP = ["data/bot_state.json", "data/user_prefs.json"]


def gh_raw(path):
    h = {"Accept": "application/vnd.github.raw", "User-Agent": "mz-server"}
    if os.environ.get("GH_TOKEN"):
        h["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    req = urllib.request.Request(
        "https://api.github.com/repos/%s/contents/%s?ref=main" % (REPO, path), headers=h)
    return urllib.request.urlopen(req, timeout=30).read()


def gh_sha(path):
    h = {"User-Agent": "mz-server"}
    if os.environ.get("GH_TOKEN"):
        h["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    req = urllib.request.Request(
        "https://api.github.com/repos/%s/contents/%s?ref=main" % (REPO, path), headers=h)
    try:
        return json.loads(urllib.request.urlopen(req, timeout=30).read())["sha"]
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def gh_put(path, data, message):
    if not os.environ.get("GH_TOKEN"):
        print("[server] GH_TOKEN نیست — %s فقط محلی." % path)
        return
    body = {"message": message, "content": base64.b64encode(data).decode(), "branch": "main"}
    sha = gh_sha(path)
    if sha:
        body["sha"] = sha
    req = urllib.request.Request(
        "https://api.github.com/repos/%s/contents/%s" % (REPO, path),
        data=json.dumps(body).encode(), method="PUT",
        headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"], "User-Agent": "mz-server",
                 "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=30).read()
        print("[server] آپلود شد:", path)
    except urllib.error.HTTPError as e:
        print("[server] خطای آپلود %s: %s" % (path, e.code))


def sync_down():
    os.makedirs("data", exist_ok=True)
    for name in DATA_FILES_DOWN:
        try:
            open(name, "wb").write(gh_raw(name))
        except Exception:
            print("[server] دانلود %s ناموفق (از نسخه محلی استفاده می‌شود)" % name)


def sync_up():
    for name in DATA_FILES_UP:
        if os.path.exists(name):
            try:
                gh_put(name, open(name, "rb").read(), "server sync: " + name)
            except Exception:
                traceback.print_exc()


def once():
    sync_down()
    try:
        sb.main()          # جستجو و اطلاع‌رسانی — یک چرخه
    except Exception:
        traceback.print_exc()
    try:
        pub.main()         # انتشار حداکثر ۲۵ پست
    except Exception:
        traceback.print_exc()
    sync_up()


def main():
    print("[server] ربات همیشه‌روشن شروع شد؛ چرخه: %d ثانیه" % CYCLE_SEC)
    while True:
        try:
            once()
        except Exception:
            traceback.print_exc()
        time.sleep(CYCLE_SEC)


if __name__ == "__main__":
    main()
