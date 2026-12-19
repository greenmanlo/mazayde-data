"""ربات همیشه‌روشن برای اجرا روی FadeHost (یا هر سرور) — نسخه ۲.

دو رشته‌ی موازی:
  • رشته پاسخگویی: long-polling تلگرام → جواب تقریباً فوری به پیام‌ها + اطلاع‌رسانی شهر
  • رشته انتشار: هر ~۶۰ ثانیه دانلود تازه‌ی آرشیو/وضعیت از گیت‌هاب + حداکثر ۲۵ پست

نکات ضدتکرار:
  • bot_state.json و user_prefs.json فقط در استارت از گیت‌هاب خوانده می‌شوند
    (API گیت‌هاب گاهی نسخه کش قدیمی می‌دهد که باعث جواب تکراری می‌شد).
  • آپلود هر فایل فقط وقتی محتوایش واقعاً تغییر کرده باشد انجام می‌شود.

متغیرهای محیطی لازم:
  TELEGRAM_BOT_TOKEN  — توکن ربات (FadeHost خودش می‌گذارد)
  GH_TOKEN            — PAT گیت‌هاب با دسترسی Contents Read/Write
"""
import json, os, base64, time, threading, traceback, urllib.request, urllib.error

import searchbot as sb
import publish as pub

REPO = "greenmanlo/mazayde-data"
PUBLISH_EVERY = 60
STARTUP_FILES = ["data/auctions.json", "data/state.json", "data/bot_state.json", "data/user_prefs.json"]
REFRESH_FILES = ["data/auctions.json", "data/state.json"]      # فقط در رشته انتشار
UPLOAD_FILES = {"data/bot_state.json": "bot offset", "data/user_prefs.json": "user prefs"}

_last_uploaded = {}      # path -> bytes
_file_lock = threading.Lock()


def gh_raw(path):
    h = {"Accept": "application/vnd.github.raw", "User-Agent": "mz-server"}
    if os.environ.get("GH_TOKEN"):
        h["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    req = urllib.request.Request(
        "https://api.github.com/repos/%s/contents/%s?ref=main" % (REPO, path), headers=h)
    return urllib.request.urlopen(req, timeout=30).read()


def gh_put(path, data, message):
    if not os.environ.get("GH_TOKEN"):
        print("[server] GH_TOKEN نیست — %s فقط محلی." % path)
        return
    if _last_uploaded.get(path) == data:
        return                      # بدون تغییر؛ کامیت اضافه نزن
    h = {"User-Agent": "mz-server", "Content-Type": "application/json"}
    h["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    body = {"message": message, "content": base64.b64encode(data).decode(), "branch": "main"}
    try:
        req = urllib.request.Request(
            "https://api.github.com/repos/%s/contents/%s?ref=main" % (REPO, path),
            headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"], "User-Agent": "mz-server"})
        body["sha"] = json.loads(urllib.request.urlopen(req, timeout=30).read())["sha"]
    except urllib.error.HTTPError as e:
        if e.code != 404:
            traceback.print_exc(); return
    req = urllib.request.Request(
        "https://api.github.com/repos/%s/contents/%s" % (REPO, path),
        data=json.dumps(body).encode(), method="PUT", headers=h)
    try:
        urllib.request.urlopen(req, timeout=30).read()
        _last_uploaded[path] = data
        print("[server] آپلود شد:", path)
    except urllib.error.HTTPError as e:
        print("[server] خطای آپلود %s: %s" % (path, e.code))


def startup_sync():
    os.makedirs("data", exist_ok=True)
    for name in STARTUP_FILES:
        try:
            open(name, "wb").write(gh_raw(name))
            _last_uploaded[name] = open(name, "rb").read()
            print("[server] بارگیری:", name)
        except Exception as ex:
            print("[server] دانلود %s ناموفق (%s) — از نسخه محلی" % (name, ex))


def refresh_auctions():
    for name in REFRESH_FILES:
        try:
            data = gh_raw(name)
            tmp = name + ".tmp"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, name)          # نوشتن اتمیک؛ خواننده موازی نمی‌بیند ناقص
        except Exception as ex:
            print("[server] به‌روزرسانی %s ناموفق: %s" % (name, ex))


def upload_states():
    with _file_lock:
        for name, msg in UPLOAD_FILES.items():
            if os.path.exists(name):
                try:
                    gh_put(name, open(name, "rb").read(), msg)
                except Exception:
                    traceback.print_exc()


def reply_loop():
    print("[server] رشته پاسخگویی شروع شد (long-poll)")
    while True:
        try:
            sb.main(poll_timeout=25)      # تا رسیدن پیام منتظر می‌ماند → جواب فوری
            upload_states()
        except Exception:
            traceback.print_exc()
            time.sleep(5)


def publish_loop():
    print("[server] رشته انتشار شروع شد (هر %d ثانیه)" % PUBLISH_EVERY)
    while True:
        try:
            refresh_auctions()
            pub.main()                    # حداکثر ۲۵ پست؛ اگر جدید نبود فقط پیام می‌دهد
        except Exception:
            traceback.print_exc()
        time.sleep(PUBLISH_EVERY)


def main():
    print("[server] ربات همیشه‌روشن نسخه ۲ شروع شد")
    startup_sync()
    t1 = threading.Thread(target=reply_loop, daemon=True)
    t2 = threading.Thread(target=publish_loop, daemon=True)
    t1.start(); t2.start()
    while True:
        time.sleep(60)


if __name__ == "__main__":
    main()
