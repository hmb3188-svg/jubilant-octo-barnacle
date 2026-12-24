import json
import os
import re
import sqlite3
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import requests
from flask import Flask, jsonify

app = Flask(__name__)

from flask import render_template, send_from_directory

@app.get("/")
def home():
    data, _ = get_cached_or_fetch(force=False)
    return render_template("index.html", initial_data=data)

@app.get("/manifest.json")
def manifest():
    return send_from_directory("static", "manifest.json")

SERVICE_WORKER_JS = 'self.addEventListener("fetch", () => {});\n'


@app.get("/sw.js")
def sw():
    return app.response_class(SERVICE_WORKER_JS, mimetype="application/javascript")


DB_PATH = os.path.join(os.environ.get("DATA_DIR", "."), "trends.db")
CACHE_TTL = 600  # 10 minutes

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ko-KR,ko;q=0.9",
}


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at REAL NOT NULL)"
    )
    conn.commit()
    return conn


def clean_html(text):
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def fetch_signal():
    items = []
    try:
        r = requests.get("https://api.signal.bz/news/realtime", headers=HEADERS, timeout=4)
        if r.ok:
            data = r.json()
            for row in data.get("top10", [])[:10]:
                kw = (row.get("keyword") or "").strip()
                if not kw:
                    continue
                state = row.get("state", "")
                badge = "NEW" if state == "n" else ("상승" if state == "+" else ("하락" if state == "-" else "유지"))
                items.append(
                    {
                        "id": f"sig-{row.get('rank', 0)}-{kw}",
                        "source": "search",
                        "source_label": "실시간 검색",
                        "rank": row.get("rank"),
                        "title": kw,
                        "meta": f"실시간 {row.get('rank')}위 · {badge}",
                        "summary": "",
                        "url": f"https://www.google.com/search?q={quote(kw)}",
                    }
                )
    except Exception:
        pass
    return items


def fetch_google_trends(geo="KR", label="구글 트렌드", id_prefix="gt"):
    items = []
    try:
        r = requests.get(f"https://trends.google.com/trending/rss?geo={geo}", headers=HEADERS, timeout=4)
        if r.ok:
            root = ET.fromstring(r.text)
            ns = {"ht": "https://trends.google.com/trending/rss"}
            for idx, item in enumerate(root.findall("./channel/item")[:12], start=1):
                title = (item.findtext("title") or "").strip()
                if not title:
                    continue
                traffic = (item.findtext("ht:approx_traffic", namespaces=ns) or "").strip()
                news_title = ""
                news_url = ""
                first_news = item.find("ht:news_item", namespaces=ns)
                if first_news is not None:
                    news_title = (first_news.findtext("ht:news_item_title", namespaces=ns) or "").strip()
                    news_url = (first_news.findtext("ht:news_item_url", namespaces=ns) or "").strip()
                meta = f"{label} · 검색 {traffic}" if traffic else label
                items.append(
                    {
                        "id": f"{id_prefix}-{idx}-{title[:24]}",
                        "source": "global" if geo != "KR" else "search",
                        "source_label": label,
                        "rank": idx,
                        "title": title,
                        "meta": meta,
                        "summary": news_title,
                        "url": news_url or f"https://trends.google.com/trends/explore?geo={geo}&q={quote(title)}",
                    }
                )
    except Exception:
        pass
    return items


def fetch_hn_top(limit=5):
    items = []
    try:
        r = requests.get("https://hacker-news.firebaseio.com/v0/topstories.json", headers=HEADERS, timeout=3)
        if r.ok:
            ids = r.json()[:limit]
            for idx, sid in enumerate(ids, start=1):
                ir = requests.get(f"https://hacker-news.firebaseio.com/v0/item/{sid}.json", headers=HEADERS, timeout=2)
                if ir.ok:
                    d = ir.json() or {}
                    title = (d.get("title") or "").strip()
                    if not title:
                        continue
                    score = d.get("score", 0)
                    items.append(
                        {
                            "id": f"hn-{sid}",
                            "source": "global",
                            "source_label": "해외 테크·커뮤니티",
                            "rank": idx,
                            "title": title,
                            "meta": f"Hacker News · 점수 {score}",
                            "summary": "",
                            "url": d.get("url") or f"https://news.ycombinator.com/item?id={sid}",
                        }
                    )
    except Exception:
        pass
    return items


def fetch_gnews_rss(url, source_key, source_label, limit=10):
    items = []
    try:
        r = requests.get(url, headers=HEADERS, timeout=4)
        if r.ok:
            root = ET.fromstring(r.text)
            for idx, item in enumerate(root.findall("./channel/item")[:limit], start=1):
                raw_title = (item.findtext("title") or "").strip()
                if not raw_title:
                    continue
                press = ""
                title = raw_title
                if " - " in raw_title:
                    parts = raw_title.rsplit(" - ", 1)
                    title = parts[0].strip()
                    press = parts[1].strip()
                link = (item.findtext("link") or "").strip()
                pub = (item.findtext("pubDate") or "").strip()
                time_label = ""
                if pub:
                    try:
                        dt = parsedate_to_datetime(pub)
                        time_label = dt.strftime("%m/%d %H:%M")
                    except Exception:
                        pass
                meta_parts = [p for p in [press, time_label] if p]
                items.append(
                    {
                        "id": f"{source_key}-{idx}-{title[:24]}",
                        "source": source_key,
                        "source_label": source_label,
                        "rank": idx,
                        "title": title,
                        "meta": " · ".join(meta_parts) if meta_parts else source_label,
                        "summary": "",
                        "url": link,
                    }
                )
    except Exception:
        pass
    return items


def collect_all():
    search_items = fetch_signal() + fetch_google_trends()
    news_items = fetch_gnews_rss(
        "https://news.google.com/rss?hl=ko&gl=KR&ceid=KR:ko", "news", "주요 뉴스", limit=10
    ) + fetch_gnews_rss(
        "https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=ko&gl=KR&ceid=KR:ko",
        "news",
        "IT·테크",
        limit=6,
    )
    social_items = fetch_gnews_rss(
        "https://news.google.com/rss/search?q=%EC%9C%A0%ED%8A%9C%EB%B8%8C+%EC%9D%B8%EA%B8%B0+OR+%EC%87%BC%EC%B8%A0+%ED%99%94%EC%A0%9C+OR+%EC%9D%B8%EC%8A%A4%ED%83%80+%EC%9C%A0%ED%96%89+when:3d&hl=ko&gl=KR&ceid=KR:ko",
        "social",
        "유튜브·SNS",
        limit=8,
    ) + fetch_gnews_rss(
        "https://news.google.com/rss/headlines/section/topic/ENTERTAINMENT?hl=ko&gl=KR&ceid=KR:ko",
        "social",
        "연예·화제",
        limit=6,
    )

    global_items = (
        fetch_google_trends(geo="US", label="미국 구글 트렌드", id_prefix="gtus")[:10]
        + fetch_gnews_rss("https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en", "global", "글로벌 뉴스", limit=6)
        + fetch_hn_top(limit=5)
    )

    return {
        "search": search_items,
        "news": news_items,
        "social": social_items,
        "global": global_items,
        "counts": {
            "search": len(search_items),
            "news": len(news_items),
            "social": len(social_items),
            "global": len(global_items),
            "total": len(search_items) + len(news_items) + len(social_items) + len(global_items),
        },
    }


def get_cached_or_fetch(force=False):
    conn = get_db()
    row = conn.execute("SELECT payload, updated_at FROM cache WHERE key = 'trends_v2'").fetchone()
    now = time.time()
    if row and not force and (now - row[1]) < CACHE_TTL:
        conn.close()
        return json.loads(row[0]), row[1]

    fresh = collect_all()
    if fresh["counts"]["total"] == 0 and row:
        conn.close()
        return json.loads(row[0]), row[1]

    conn.execute(
        "INSERT OR REPLACE INTO cache (key, payload, updated_at) VALUES ('trends_v2', ?, ?)",
        (json.dumps(fresh, ensure_ascii=False), now),
    )
    conn.commit()
    conn.close()
    return fresh, now


@app.get("/api/load")
def load():
    data, _ = get_cached_or_fetch(force=False)
    return jsonify(data)


@app.get("/api/refresh")
def refresh():
    data, ts = get_cached_or_fetch(force=True)
    data["refreshed_at"] = time.strftime("%m/%d %H:%M", time.localtime(ts))
    return jsonify(data)
