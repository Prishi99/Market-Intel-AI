from http.server import BaseHTTPRequestHandler
import json
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
import re
import os

NEWS_API_KEY = os.environ.get("NEWS_API_KEY", "c2a20131d4674a498dc85d945e4942e5")
GNEWS_KEY    = os.environ.get("GNEWS_KEY",    "1e8ef318edc4bf804d0b6331af32f8b1")

RSS_FEEDS = [
    ("https://economictimes.indiatimes.com/markets/rss.cms", "ET Markets"),
    ("https://www.moneycontrol.com/rss/buzzingstocks.xml", "Moneycontrol"),
    ("https://www.business-standard.com/rss/markets-106.rss", "Business Standard"),
    ("https://feeds.feedburner.com/ndtvprofit-latest", "NDTV Profit"),
    ("https://news.google.com/rss/search?q=india+stock+market+RBI+SEBI+Nifty&hl=en-IN&gl=IN&ceid=IN:en", "Google News India"),
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/rss+xml, application/xml, text/xml, */*",
}

def fetch_url(url, timeout=10):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")

def fetch_newsapi():
    q = urllib.parse.quote("India stocks OR RBI OR SEBI OR Nifty OR Sensex OR India economy OR crude oil OR Fed rate")
    url = f"https://newsapi.org/v2/everything?q={q}&language=en&sortBy=publishedAt&pageSize=30&apiKey={NEWS_API_KEY}"
    try:
        data = json.loads(fetch_url(url))
        if data.get("status") == "error":
            return [], data.get("message", "error")
        arts = data.get("articles", [])
        return [{"title": a["title"], "url": a["url"], "source": a["source"]["name"],
                 "publishedAt": a["publishedAt"], "description": a.get("description") or ""}
                for a in arts if a.get("title") and "[Removed]" not in a.get("title","")], None
    except Exception as e:
        return [], str(e)

def fetch_gnews():
    q = urllib.parse.quote("india stock market RBI Nifty Sensex economy")
    url = f"https://gnews.io/api/v4/search?q={q}&lang=en&country=in&max=20&token={GNEWS_KEY}"
    try:
        data = json.loads(fetch_url(url))
        if "errors" in data:
            return [], str(data["errors"])
        arts = data.get("articles", [])
        return [{"title": a["title"], "url": a["url"], "source": a["source"]["name"],
                 "publishedAt": a["publishedAt"], "description": a.get("description") or ""}
                for a in arts], None
    except Exception as e:
        return [], str(e)

def fetch_rss(url, source_name):
    try:
        xml = fetch_url(url)
        root = ET.fromstring(xml)
        result = []
        for item in root.findall(".//item")[:15]:
            title = (item.findtext("title") or "").replace("<![CDATA[","").replace("]]>","").strip()
            link  = item.findtext("link") or "#"
            desc  = (item.findtext("description") or "").replace("<![CDATA[","").replace("]]>","")
            desc  = re.sub(r"<[^>]+>", "", desc).strip()[:200]
            pub   = item.findtext("pubDate") or ""
            if title:
                result.append({"title": title, "url": link, "source": source_name,
                                "publishedAt": pub, "description": desc})
        return result, None
    except Exception as e:
        return [], str(e)

def collect_all_news():
    results = {"sources": {}, "articles": []}
    seen = set()

    def add(arts, src_name, err):
        results["sources"][src_name] = {"count": len(arts), "error": err}
        for a in arts:
            key = a["title"][:60].lower().replace(" ","")
            if key not in seen:
                seen.add(key)
                results["articles"].append(a)

    arts, err = fetch_newsapi()
    add(arts, "NewsAPI", err)
    arts, err = fetch_gnews()
    add(arts, "GNews", err)
    for url, name in RSS_FEEDS:
        arts, err = fetch_rss(url, name)
        add(arts, name, err)

    return results


class handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        data = collect_all_news()
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
