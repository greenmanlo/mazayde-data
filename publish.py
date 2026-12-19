# -*- coding: utf-8 -*-
"""پست‌کننده کانال «مزایده یاب»: آگهی‌های جدید را از data/auctions.json می‌خواند،
قالب زیبا می‌سازد، به کانال می‌فرستد و وضعیت را در data/state.json ثبت می‌کند."""
import json, os, subprocess, time, urllib.request, urllib.error

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN") or ""
CHAT = os.environ.get("TELEGRAM_CHAT") or "@mozayedehyab"
MAX_PER_RUN = 25          # سقف پست در هر اجرا (جلوگیری از فلود تلگرام)
PER_POST_DELAY = 1.2

def api_get(url):
    h = {"Accept": "application/vnd.github+json", "User-Agent": "mazayde-pub"}
    if os.environ.get("GH_TOKEN"):
        h["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    req = urllib.request.Request(url, headers=h)
    return json.loads(urllib.request.urlopen(req, timeout=30).read())

REPO_NAME = os.environ.get("REPO") or "greenmanlo/mazayde-data"
BRANCH_NAME = os.environ.get("BRANCH") or "main"

def gh_file(path):
    url = "https://api.github.com/repos/%s/contents/%s?ref=%s" % (REPO_NAME, path, BRANCH_NAME)
    try:
        return api_get(url)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise

def gh_commit(path, content_bytes, message, sha=None):
    import base64
    if not os.environ.get("GH_TOKEN"):
        print("[publish] GH_TOKEN موجود نیست — فقط محلی ذخیره شد.")
        return None
    body = {"message": message, "content": base64.b64encode(content_bytes).decode(), "branch": BRANCH_NAME}
    if sha:
        body["sha"] = sha
    req = urllib.request.Request(
        "https://api.github.com/repos/%s/contents/%s" % (REPO_NAME, path),
        data=json.dumps(body).encode(), method="PUT",
        headers={"Accept": "application/vnd.github+json", "Authorization": "Bearer " + os.environ["GH_TOKEN"],
                 "User-Agent": "mazayde-pub", "Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=30).read())

def tg(method, body):
    req = urllib.request.Request("https://api.telegram.org/bot" + BOT_TOKEN + "/" + method,
        data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=30).read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read())

def fmt_toman(n):
    try:
        return "{:,}".format(int(n) // 10).replace(",", "،") + " تومان"
    except (TypeError, ValueError):
        return str(n)

def jalali_today():
    import datetime
    d = datetime.date.today()
    gy, gm, gd = d.year, d.month, d.day
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = 355666 + 365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100 + (gy2 + 399) // 400 + gd + g_d_m[gm - 1]
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        return jy, 1 + days // 31, 1 + days % 31
    return jy, 7 + (days - 186) // 30, 1 + (days - 186) % 30

def not_expired(a):
    import re
    m = re.match(r"(\d{4})/(\d{1,2})/(\d{1,2})", str(a.get("deadline_date") or ""))
    if not m:
        return True          # مهلت نامشخص → نشان بده
    return tuple(map(int, m.groups())) >= jalali_today()

TAG_NAMES = {"1431": "مزایده املاک", "341": "مزایده قوه قضاییه", "1432": "مزایده خودرو",
             "31": "خرید کالا", "32": "خرید خدمت", "33": "مناقصه", "35": "اجاره",
             "343": "حراج اموال تملیکی", "4120": "مزایده متفرقه", "4121": "فروش اموال منقول",
             "4123": "واگذاری", "4128": "مشارکت", "4130": "ترک تشریفات", "1435": "سایر"}
BOARD_NAMES = {"1": "سامانه خرید", "2": "سامانه مناقصه", "3": "سامانه مزایده"}
SPA_URL = "https://fe.setadiran.ir/centralboard/#/central-board-0"

AUC_STATES = {"0": "در حال انتشار", "1": "پایان‌یافته", "2": "لغو شده", "3": "متوقف"}

def card_url(a):
    if a.get("url"):
        return str(a["url"]) if str(a["url"]).startswith("http") else "https://fe.setadiran.ir" + str(a["url"])
    if a.get("cart_id"):
        return "https://fe.setadiran.ir/centralboard/#/card/" + str(a["cart_id"])
    return SPA_URL

def render(a):
    lines = ["🔔 <b>%s</b>" % esc(BOARD_NAMES.get(a.get("_boardcode") or "", "آگهی مزایده")), "─" * 20]
    lines.append("📋 <b>%s</b>" % esc(a.get("title") or "—"))
    meta = []
    if a.get("organization"): meta.append("🏢 سازمان: " + esc(a["organization"]))
    prov = a.get("province") or ""
    city = a.get("city") or ""
    if prov and city: meta.append("📍 %s — شهر: %s" % (esc(prov), esc(city)))
    elif prov: meta.append("📍 استان: " + esc(prov))
    elif city: meta.append("📍 شهر: " + esc(city))
    if a.get("description"): meta.append("🏷 دسته: " + esc(a["description"]))
    if a.get("base_price"): meta.append("💰 قیمت پایه: <b>%s</b>" % fmt_toman(a["base_price"]))
    if a.get("proposal_date"): meta.append("🗓 تاریخ انتشار/شروع: " + esc(a["proposal_date"]))
    if a.get("deadline_date"): meta.append("⏰ مهلت پیشنهاد: <b>%s</b>" % esc(a["deadline_date"]))
    stt = AUC_STATES.get(str(a.get("auc_state") or ""))
    if stt: meta.append("📊 وضعیت: " + esc(stt))
    if a.get("source_no"): meta.append("🔢 شماره آگهی: <code>%s</code>" % esc(a["source_no"]))
    lines += meta
    tags = ["#مزایده"]
    tc = a.get("_tagcode") or ""
    if tc in TAG_NAMES: tags.append("#" + TAG_NAMES[tc].replace(" ", "_"))
    if prov: tags.append("#" + prov.replace(" ", "_"))
    if city and city != prov: tags.append("#" + city.replace(" ", "_"))
    if a.get("description"): tags.append("#" + str(a["description"]).replace(" ", "_"))
    lines.append(" ".join(tags))
    lines.append("🔎 برای جزئیات کامل: در «جستجو» سایت ستاد، شماره آگهی بالا را وارد کنید.")
    lines.append('🔗 <a href="%s">تابلوی مزایده ستاد ایران</a>' % SPA_URL)
    return "\n".join(lines)

def esc(t):
    return (str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))

MENU_TEXT = """🤖 <b>خدمات ربات مزایده یاب</b>

• 🔎 جستجوی آگهی‌ها به تفکیک شهر، استان و نوع مزایده
• 🔔 اطلاع‌رسانی خودکار آگهی‌های جدید شهر شما در پیام خصوصی

برای شروع روی یکی از دکمه‌های زیر بزنید:"""

def pin_menu(state):
    """پیام منوی سنجاق‌شده کانال با دکمه‌های ورود به ربات."""
    kb = {"inline_keyboard": [
        [{"text": "🔎 جستجوی آگهی‌ها", "url": "https://t.me/mozayedeyabbot?start=search"}],
        [{"text": "🔔 اطلاع‌رسانی شهر من", "url": "https://t.me/mozayedeyabbot?start=notif"}],
    ]}
    body = {"chat_id": CHAT, "text": MENU_TEXT, "parse_mode": "HTML",
            "disable_web_page_preview": True, "reply_markup": kb}
    mid = state.get("menu_msg_id")
    try:
        if mid:
            body["message_id"] = mid
            res = tg("editMessageText", body)
            if not res.get("ok"):
                body.pop("message_id", None)
                res = tg("sendMessage", body)
        else:
            res = tg("sendMessage", body)
        if res.get("ok"):
            state["menu_msg_id"] = res["result"]["message_id"]
            tg("pinChatMessage", {"chat_id": CHAT, "message_id": state["menu_msg_id"],
                                  "disable_notification": True})
            return True
        print("خطای منوی کانال:", res.get("description"))
    except Exception as e:
        print("خطای منوی کانال:", e)
    return False

def main():
    auctions = json.load(open("data/auctions.json", encoding="utf-8"))
    try:
        state = json.load(open("data/state.json", encoding="utf-8"))
    except Exception:
        state = {"posted": []}
    posted = set(state.get("posted", []))
    new = [a for a in auctions if str(a.get("source_no")) not in posted
           and a.get("title") and not_expired(a)]
    expired = [a for a in auctions if str(a.get("source_no")) not in posted and a.get("title")
               and not not_expired(a)]
    posted |= {str(a.get("source_no")) for a in expired}   # مهلت‌گذشته‌ها دیگر پست نمی‌شوند
    # تازه‌ترین‌ها اول (بر اساس مهلت نزدیک‌تر/شماره بزرگ‌تر)
    new.sort(key=lambda a: str(a.get("source_no") or ""), reverse=True)
    batch, new[:MAX_PER_RUN] = new[:MAX_PER_RUN], []
    print("تعداد جدید: %d، ارسال این اجرا: %d" % (len(new) + len(batch), len(batch)))

    sent = 0
    for a in batch:
        res = tg("sendMessage", {"chat_id": CHAT, "text": render(a), "parse_mode": "HTML",
                                 "disable_web_page_preview": True})
        if res.get("ok"):
            posted.add(str(a.get("source_no")))
            sent += 1
            print("پست شد:", a.get("source_no"))
        else:
            print("خطای تلگرام:", res.get("description"))
            if res.get("error_code") == 429:
                time.sleep(res.get("parameters", {}).get("retry_after", 10))
        time.sleep(PER_POST_DELAY)

    pin_menu(state)
    if sent == 0:
        print("اتمام: پست جدیدی نبود؛ کامیت لازم نیست.")
        return
    st_path = gh_file("data/state.json")
    gh_commit("data/state.json",
              json.dumps(state, ensure_ascii=False).encode(),
              "state: +%d posted" % sent, sha=st_path["sha"] if st_path else None)
    print("اتمام: %d پست جدید منتشر شد." % sent)

if __name__ == "__main__":
    main()
