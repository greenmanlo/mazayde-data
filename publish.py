# -*- coding: utf-8 -*-
"""پست‌کننده کانال «مزایده یاب»: آگهی‌های جدید را از data/auctions.json می‌خواند،
قالب زیبا می‌سازد، به کانال می‌فرستد و وضعیت را در data/state.json ثبت می‌کند."""
import json, os, subprocess, time, urllib.request, urllib.error

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN") or json.load(open("config.json", encoding="utf-8"))["bot_token"]
CHAT = os.environ.get("TELEGRAM_CHAT") or json.load(open("config.json", encoding="utf-8"))["chat_id"]
MAX_PER_RUN = 25          # سقف پست در هر اجرا (جلوگیری از فلود تلگرام)
PER_POST_DELAY = 1.2

def api_get(url):
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + os.environ["GH_TOKEN"], "User-Agent": "mazayde-pub"})
    return json.loads(urllib.request.urlopen(req, timeout=30).read())

def gh_file(path):
    url = "https://api.github.com/repos/%s/contents/%s?ref=%s" % (os.environ["REPO"], path, os.environ["BRANCH"])
    try:
        return api_get(url)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise

def gh_commit(path, content_bytes, message, sha=None):
    import base64
    body = {"message": message, "content": base64.b64encode(content_bytes).decode(), "branch": os.environ["BRANCH"]}
    if sha:
        body["sha"] = sha
    req = urllib.request.Request(
        "https://api.github.com/repos/%s/contents/%s" % (os.environ["REPO"], path),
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

def fmt_num(n):
    try:
        return "{:,}".format(int(n)).replace(",", "،")
    except (TypeError, ValueError):
        return str(n)

TAG_NAMES = {"1431": "مزایده املاک", "341": "مزایده قوه قضاییه", "1432": "مزایده خودرو",
             "31": "خرید کالا", "32": "خرید خدمت", "33": "مناقصه", "35": "اجاره",
             "343": "حراج اموال تملیکی", "4120": "مزایده متفرقه", "4121": "فروش اموال منقول",
             "4123": "واگذاری", "4128": "مشارکت", "4130": "ترک تشریفات", "1435": "سایر"}
BOARD_NAMES = {"1": "سامانه خرید", "2": "سامانه مناقصه", "3": "سامانه مزایده"}

def render(a):
    lines = ["🔔 <b>آگهی جدید مزایده</b>", "─" * 20]
    lines.append("📋 <b>%s</b>" % esc(a.get("title") or "—"))
    meta = []
    if a.get("organization"): meta.append("🏢 سازمان: " + esc(a["organization"]))
    prov = esc(a.get("province") or "—")
    meta.append("📍 استان: " + prov)
    if a.get("base_price"): meta.append("💰 قیمت پایه: <b>%s ریال</b>" % fmt_num(a["base_price"]))
    if a.get("deadline_date"): meta.append("⏰ مهلت پیشنهاد: <b>%s</b>" % esc(a["deadline_date"]))
    if a.get("description"): meta.append("🏷 دسته: " + esc(a["description"]))
    if a.get("source_no"): meta.append("🔢 شماره: <code>%s</code>" % esc(a["source_no"]))
    lines += meta
    tags = ["#مزایده"]
    tc = a.get("_tagcode") or ""
    if tc in TAG_NAMES: tags.append("#" + TAG_NAMES[tc].replace(" ", "_"))
    lines.append(" ".join(tags))
    lines.append('🔗 <a href="https://fe.setadiran.ir/centralboard/#/central-board-0">مشاهده در ستاد ایران</a>')
    return "\n".join(lines)

def esc(t):
    return (str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))

def main():
    auctions = json.load(open("data/auctions.json", encoding="utf-8"))
    try:
        state = json.load(open("data/state.json", encoding="utf-8"))
    except Exception:
        state = {"posted": []}
    posted = set(state.get("posted", []))
    new = [a for a in auctions if str(a.get("source_no")) not in posted and a.get("title")]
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

    st_path = gh_file("data/state.json")
    gh_commit("data/state.json",
              json.dumps({"posted": sorted(posted)}, ensure_ascii=False).encode(),
              "state: +%d posted" % sent, sha=st_path["sha"] if st_path else None)
    print("اتمام: %d پست جدید منتشر شد." % sent)

if __name__ == "__main__":
    main()
