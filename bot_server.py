# -*- coding: utf-8 -*-
"""سرور همیشه‌روشن ربات «مزایده یاب» (long polling) برای FadeHost.

- به کلیک و پیام کاربر در کمتر از ~۱ ثانیه جواب می‌دهد (دیگر وابسته به GitHub Actions نیست).
- آرشیو آگهی‌ها را از گیت‌هاب می‌خواند (با ETag؛ هر ۵ دقیقه) و در حافظه نگه می‌دارد.
- ترجیحات کاربران (شهر/اطلاع‌رسانی) را در یک شاخهٔ جدا (bot-data) ذخیره می‌کند تا با ری‌استارت پاک نشود.
- از توابع جستجو/منو/قالب‌بندی همان searchbot.py استفاده می‌کند (آن فایل را دست نزنید).

متغیرهای محیطی (در پنل FadeHost):
  TELEGRAM_BOT_TOKEN   توکن ربات (الزامی)
  GH_TOKEN             توکن Fine-grained گیت‌هاب با Contents: Read and write (الزامی)
  GH_REPO              پیش‌فرض: greenmanlo/mazayde-data
  GH_BRANCH            پیش‌فرض: main
  PREFS_REPO           پیش‌فرض: همان GH_REPO (بهتر است یک ریپوی خصوصی جدا باشد)
  PREFS_BRANCH         پیش‌فرض: bot-data
"""
import os, sys, json, time, base64, threading, traceback, urllib.request, urllib.error
from urllib.parse import quote
from http.server import BaseHTTPRequestHandler, HTTPServer

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
GH_TOKEN = os.environ.get("GH_TOKEN", "").strip()
GH_REPO = os.environ.get("GH_REPO", "greenmanlo/mazayde-data").strip()
BRANCH = os.environ.get("GH_BRANCH", "main").strip()
PREFS_REPO = os.environ.get("PREFS_REPO", GH_REPO).strip()
PREFS_BRANCH = os.environ.get("PREFS_BRANCH", "bot-data").strip()
PREFS_PATH = "data/user_prefs.json"

REFRESH_EVERY = 300      # ثانیه: بررسی آرشیو جدید
SAVE_EVERY = 60          # ثانیه: ذخیرهٔ ترجیحات (در صورت تغییر)
POLL_TIMEOUT = 25        # ثانیه: long polling
SEP = "\n➖➖➖➖➖➖➖\n\n"

os.environ["TELEGRAM_BOT_TOKEN"] = BOT_TOKEN
import searchbot as sb   # noqa: E402  (از آن فقط توابع کمکی را می‌گیریم)

S = {"auctions": [], "etag": None, "cities": set(), "dirty": False,
     "offset": 0, "notify_due": False}
PREFS = {}
_hits = {}               # ضداسپم: زمان درخواست‌های اخیر هر کاربر


def log(*a):
    print(time.strftime("%H:%M:%S"), "|", *a, flush=True)


# ------------------------------------------------------------ تلگرام
def tg(method, body, timeout=30):
    req = urllib.request.Request(
        "https://api.telegram.org/bot" + BOT_TOKEN + "/" + method,
        data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=timeout).read())
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read())
        except Exception:
            return {"ok": False, "description": "HTTP %s" % e.code}
    except Exception as e:
        return {"ok": False, "description": str(e)}


def send(chat, text, markup=None):
    b = {"chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    if markup:
        b["reply_markup"] = markup
    return tg("sendMessage", b)


def results_text(title, hits, empty):
    return title + "\n\n" + (SEP.join(sb.render_hit(a) for a in hits) if hits else empty)


# ------------------------------------------------------------ گیت‌هاب
def gh(method, path, body=None, accept="application/vnd.github+json", etag=None):
    h = {"Accept": accept, "User-Agent": "mazayde-bot", "X-GitHub-Api-Version": "2022-11-28"}
    if GH_TOKEN:
        h["Authorization"] = "Bearer " + GH_TOKEN
    if etag:
        h["If-None-Match"] = etag
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request("https://api.github.com" + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, r.read(), r.headers.get("ETag")
    except urllib.error.HTTPError as e:      # شامل 304 هم می‌شود
        return e.code, e.read(), None
    except Exception as e:
        log("خطای شبکه گیت‌هاب:", e)
        return 0, b"", None


def contents_path(repo, path, branch):
    return "/repos/%s/contents/%s?ref=%s" % (repo, quote(path), quote(branch))


def ensure_prefs_branch():
    if PREFS_REPO == GH_REPO and PREFS_BRANCH == BRANCH:
        return
    st, _, _ = gh("GET", "/repos/%s/git/ref/heads/%s" % (PREFS_REPO, quote(PREFS_BRANCH)))
    if st == 200:
        return
    st, body, _ = gh("GET", "/repos/%s/git/ref/heads/%s" % (PREFS_REPO, quote(BRANCH)))
    if st != 200:
        log("نتوانستم شاخهٔ پایه را بخوانم:", st)
        return
    sha = json.loads(body)["object"]["sha"]
    st, body, _ = gh("POST", "/repos/%s/git/refs" % PREFS_REPO,
                     {"ref": "refs/heads/" + PREFS_BRANCH, "sha": sha})
    log("ساخت شاخهٔ %s → HTTP %s" % (PREFS_BRANCH, st))


def nk(a):
    try:
        return int(a.get("source_no") or 0)
    except (TypeError, ValueError):
        return 0


def refresh_auctions():
    """True اگر آرشیو تغییر کرده باشد."""
    st, body, etag = gh("GET", contents_path(GH_REPO, "data/auctions.json", BRANCH),
                        accept="application/vnd.github.raw", etag=S["etag"])
    if st == 304:
        return False
    if st != 200:
        log("خواندن آرشیو ناموفق، HTTP", st)
        return False
    data = json.loads(body.decode("utf-8"))
    S["auctions"] = data
    S["etag"] = etag
    cities = {sb.norm(a.get("city")) for a in data if a.get("city")}
    cities.discard("")
    S["cities"] = cities
    log("آرشیو بارگذاری شد: %d آگهی" % len(data))
    return True


def load_prefs():
    st, body, _ = gh("GET", contents_path(PREFS_REPO, PREFS_PATH, PREFS_BRANCH),
                     accept="application/vnd.github.raw")
    if st == 200:
        PREFS.update(json.loads(body.decode("utf-8") or "{}"))
        log("ترجیحات کاربران: %d نفر" % len(PREFS))
        return
    # مهاجرت از فایل قدیمی روی شاخهٔ main
    st, body, _ = gh("GET", contents_path(GH_REPO, PREFS_PATH, BRANCH),
                     accept="application/vnd.github.raw")
    if st == 200:
        PREFS.update(json.loads(body.decode("utf-8") or "{}"))
        S["dirty"] = True
        log("ترجیحات از فایل قدیمی منتقل شد: %d نفر" % len(PREFS))


def save_prefs():
    data = {k: v for k, v in PREFS.items() if v}
    content = base64.b64encode(json.dumps(data, ensure_ascii=False).encode()).decode()
    path = contents_path(PREFS_REPO, PREFS_PATH, PREFS_BRANCH)
    for _ in range(3):
        st, body, _ = gh("GET", path)
        sha = json.loads(body).get("sha") if st == 200 else None
        b = {"message": "prefs [skip ci]", "content": content, "branch": PREFS_BRANCH}
        if sha:
            b["sha"] = sha
        st, _, _ = gh("PUT", "/repos/%s/contents/%s" % (PREFS_REPO, quote(PREFS_PATH)), b)
        if st in (200, 201):
            S["dirty"] = False
            return
        time.sleep(1)
    log("ذخیرهٔ ترجیحات ناموفق بود؛ بعداً دوباره تلاش می‌شود.")


# ------------------------------------------------------------ منطق ربات
def newest_no(A):
    return max((nk(a) for a in A), default=0)


def mark_city(p, city, A):
    p["city"] = city
    p["notif"] = True
    if not p.get("last_seen"):
        p["last_seen"] = str(newest_no(A))
    S["dirty"] = True


def on_callback(cb):
    data = cb.get("data") or ""
    msg = cb.get("message") or {}
    chat = (msg.get("chat") or {}).get("id")
    mid = msg.get("message_id")
    uid = str((cb.get("from") or {}).get("id") or chat)
    p = PREFS.setdefault(uid, {})
    A = S["auctions"]

    def ack(text=None):                       # همیشه اولین کار: چرخش دکمه فوراً قطع شود
        b = {"callback_query_id": cb["id"]}
        if text:
            b["text"] = text
        tg("answerCallbackQuery", b)

    def swap(markup):
        tg("editMessageReplyMarkup", {"chat_id": chat, "message_id": mid, "reply_markup": markup})

    back = lambda to: sb.kb([[{"text": "🔙 بازگشت", "callback_data": to}]])

    if data == "menu":
        ack(); swap(sb.main_menu())
    elif data == "prov":
        ack(); swap(sb.province_menu())
    elif data == "type":
        ack(); swap(sb.type_menu())
    elif data == "price":
        ack(); swap(sb.price_menu())
    elif data == "help":
        ack(); send(chat, sb.HELP)
    elif data == "prefs":
        ack()
        city = p.get("city") or "—ثبت نشده—"
        state = "🔔 روشن" if p.get("notif") else "🔕 خاموش"
        send(chat, "👤 شهر شما: <b>%s</b>\nاطلاع‌رسانی آگهی‌های جدید: %s" % (sb.esc(city), state),
             sb.prefs_menu(p))
    elif data == "toggle":
        p["notif"] = not p.get("notif")
        if p["notif"] and not p.get("last_seen"):
            p["last_seen"] = str(newest_no(A))
        S["dirty"] = True
        ack("🔔 اطلاع‌رسانی روشن شد" if p["notif"] else "🔕 خاموش شد")
        if p["notif"] and not p.get("city"):
            send(chat, "🔔 روشن شد، اما هنوز شهری ثبت نکرده‌اید. نام شهر یا استان خود را بنویسید؛ مثلا: <b>مشهد</b>")
        else:
            send(chat, "🔔 اطلاع‌رسانی روشن شد. آگهی‌های جدید شهرتان را پیام می‌دهم."
                 if p["notif"] else "🔕 اطلاع‌رسانی خاموش شد.")
    elif data == "clearcity":
        p.pop("city", None); p["notif"] = False; S["dirty"] = True
        ack("پاک شد")
        send(chat, "🗑 شهر شما پاک شد.", sb.main_menu())
    elif data.startswith("price:"):
        ack()
        lo, hi = (int(x) for x in data[6:].split(":"))
        hits = sb.search(A, "", price=(lo, hi), limit=5)
        label = next((l for l, a, b in sb.PRICE_RANGES if (a, b) == (lo, hi)), "بازه انتخابی")
        send(chat, results_text("💰 <b>آگهی‌های «%s»</b>" % sb.esc(label), hits,
                                "❌ آگهی فعالی در این بازه یافت نشد. بازه دیگری امتحان کنید."),
             back("price"))
    elif data.startswith("prov:"):
        ack()
        prov = data[5:]
        hits = sb.search(A, "", city=prov, limit=5)
        send(chat, results_text("🏙 <b>آگهی‌های استان %s</b>" % sb.esc(prov), hits, "❌ آگهی فعالی یافت نشد."),
             sb.kb([[{"text": "🔔 آگهی‌های جدید %s را پیام بده" % prov, "callback_data": "city:" + prov}],
                    [{"text": "🔙 بازگشت", "callback_data": "prov"}]]))
    elif data.startswith("type:"):
        ack()
        t = data[5:]
        hits = sb.search(A, t, limit=5)
        send(chat, results_text("🚗 <b>آگهی‌های «%s»</b>" % sb.esc(t), hits, "❌ نتیجه‌ای یافت نشد."),
             back("menu"))
    elif data.startswith("city:"):
        city = data[5:]
        mark_city(p, city, A)
        ack("ثبت شد ✅")
        send(chat, "✅ شهر شما <b>%s</b> ثبت شد و اطلاع‌رسانی روشن است.\n"
                   "از این به بعد آگهی‌های جدید آن شهر را پیام خصوصی می‌دهم." % sb.esc(city))
    else:
        ack()


def on_message(msg):
    chat_obj = msg.get("chat") or {}
    chat = chat_obj.get("id")
    text = (msg.get("text") or "").strip()
    if not chat or not text or chat_obj.get("type") != "private":
        return
    uid = str(chat)
    p = PREFS.setdefault(uid, {})
    A = S["auctions"]
    low = text.lower()

    if low.startswith("/start"):
        payload = text[6:].strip()
        if payload in ("notif", "city", "شهر"):
            send(chat, "🔔 نام شهر یا استان خود را بنویسید تا ثبت شود و آگهی‌های جدیدش را پیام خصوصی بگیرید.\n"
                       "مثال: <b>مشهد</b>")
        else:
            send(chat, sb.HELP, sb.main_menu())
        return
    if low in ("/help", "help", "راهنما"):
        send(chat, sb.HELP)
        return
    if low in ("/menu", "منو"):
        send(chat, "منوی ربات:", sb.main_menu())
        return

    remembered = None
    prov_norm = {sb.norm(x) for x in sb.PROVINCES}
    for tok in text.split():
        tn = sb.norm(tok)
        if tn in prov_norm or tn in S["cities"]:
            remembered = tok
            break
    if remembered:
        mark_city(p, remembered, A)
        send(chat, "✅ <b>%s</b> به‌عنوان شهر/استان شما ثبت شد و اطلاع‌رسانی روشن است." % sb.esc(remembered),
             sb.kb([[{"text": "🔕 خاموش کردن", "callback_data": "toggle"}]]))

    price = sb.parse_price(text)
    hits = sb.search(A, text, price=price, limit=5)
    if not hits:
        if price:
            send(chat, "❌ آگهی فعالی با این فیلترها یافت نشد.\n💡 بازه قیمت را بزرگ‌تر کنید یا کلمه کوتاه‌تری بنویسید.")
        else:
            send(chat, "❌ نتیجه‌ای یافت نشد. عبارت کوتاه‌تری امتحان کنید؛ مثلا: خودرو، زمین، مشهد\n"
                       "💡 برای فیلتر قیمت می‌توانید بنویسید: «خودرو زیر ۵۰۰ میلیون»")
        return
    body = ("🔎 <b>%d نتیجه برای «%s»</b>\n\n" % (len(hits), sb.esc(text))) + \
           SEP.join(sb.render_hit(a) for a in hits)
    if price:
        body += "\n\n💰 فیلتر قیمت اعمال شد."
    send(chat, body)
    if not p.get("city") and len(text.split()) <= 2:
        send(chat, "💡 اگر می‌خواهید آگهی‌های جدید یک شهر را خودکار بگیرید، فقط نام شهر را بنویسید؛ مثلا: مشهد")


def notify_users():
    A = S["auctions"]
    max_no = newest_no(A)
    for uid, p in list(PREFS.items()):
        if not p.get("notif") or not p.get("city"):
            continue
        try:
            last = int(p.get("last_seen") or 0)
        except ValueError:
            last = 0
        if max_no <= last:
            continue
        newer = [a for a in A if nk(a) > last]
        hits = sb.search(newer, "", city=p["city"], limit=5)
        if hits:
            r = send(uid, results_text("🔔 <b>آگهی‌های جدید «%s»</b>" % sb.esc(p["city"]), hits, ""))
            if not r.get("ok") and "blocked" in str(r.get("description", "")).lower():
                p["notif"] = False
        p["last_seen"] = str(max_no)
        S["dirty"] = True


def allowed(uid):
    now = time.time()
    q = [t for t in _hits.get(uid, []) if now - t < 60]
    if len(q) >= 25:
        _hits[uid] = q
        return False
    q.append(now)
    _hits[uid] = q
    return True


def handle(up):
    cb = up.get("callback_query")
    if cb:
        if allowed(str((cb.get("from") or {}).get("id"))):
            on_callback(cb)
        else:
            tg("answerCallbackQuery", {"callback_query_id": cb["id"], "text": "کمی آهسته‌تر 🙂"})
        return
    msg = up.get("message")
    if msg and allowed(str((msg.get("chat") or {}).get("id"))):
        on_message(msg)


# ------------------------------------------------------------ اجرا
def start_health():
    port = os.environ.get("PORT")
    if not port:
        return

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.end_headers(); self.wfile.write(b"ok")

        def log_message(self, *a):
            pass

    threading.Thread(target=HTTPServer(("0.0.0.0", int(port)), H).serve_forever, daemon=True).start()


def main():
    if not BOT_TOKEN:
        sys.exit("TELEGRAM_BOT_TOKEN تنظیم نشده است.")
    start_health()
    log("شروع…", tg("deleteWebhook", {"drop_pending_updates": False}).get("ok"))
    me = tg("getMe", {})
    log("ربات:", (me.get("result") or {}).get("username"))
    if GH_TOKEN:
        ensure_prefs_branch()
    while not S["auctions"]:
        try:
            refresh_auctions()
        except Exception:
            traceback.print_exc()
        if not S["auctions"]:
            time.sleep(10)
    load_prefs()

    last_refresh = last_save = time.time()
    while True:
        res = tg("getUpdates", {"offset": S["offset"], "timeout": POLL_TIMEOUT,
                                "allowed_updates": ["message", "callback_query"]},
                 timeout=POLL_TIMEOUT + 15)
        if not res.get("ok"):
            desc = str(res.get("description"))
            log("getUpdates:", desc)
            time.sleep(10 if "Conflict" in desc else 3)
        for up in res.get("result") or []:
            S["offset"] = int(up["update_id"]) + 1      # اول جلو می‌بریم تا خطا باعث حلقه نشود
            try:
                handle(up)
            except Exception:
                traceback.print_exc()

        now = time.time()
        if now - last_refresh > REFRESH_EVERY:
            last_refresh = now
            try:
                if refresh_auctions():
                    notify_users()
            except Exception:
                traceback.print_exc()
        if S["dirty"] and now - last_save > SAVE_EVERY:
            last_save = now
            try:
                save_prefs()
            except Exception:
                traceback.print_exc()


if __name__ == "__main__":
    main()
