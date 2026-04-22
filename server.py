import http.server
import json
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
import threading
import os
import sys
from datetime import datetime

PORT = int(os.environ.get("PORT", 7432))
NEWS_API_KEY = os.environ.get("NEWS_API_KEY", "c2a20131d4674a498dc85d945e4942e5")
GNEWS_KEY = os.environ.get("GNEWS_KEY", "1e8ef318edc4bf804d0b6331af32f8b1")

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
            return [], f"NewsAPI error: {data.get('message','')}"
        articles = data.get("articles", [])
        return [{"title": a["title"], "url": a["url"], "source": a["source"]["name"],
                 "publishedAt": a["publishedAt"], "description": a.get("description","") or ""}
                for a in articles if a.get("title") and "[Removed]" not in a.get("title","")], None
    except Exception as e:
        return [], str(e)

def fetch_gnews():
    q = urllib.parse.quote("india stock market RBI Nifty Sensex economy")
    url = f"https://gnews.io/api/v4/search?q={q}&lang=en&country=in&max=20&token={GNEWS_KEY}"
    try:
        data = json.loads(fetch_url(url))
        if "errors" in data:
            return [], str(data["errors"])
        articles = data.get("articles", [])
        return [{"title": a["title"], "url": a["url"], "source": a["source"]["name"],
                 "publishedAt": a["publishedAt"], "description": a.get("description","") or ""}
                for a in articles], None
    except Exception as e:
        return [], str(e)

def fetch_rss(url, source_name):
    try:
        xml = fetch_url(url)
        root = ET.fromstring(xml)
        ns = ""
        items = root.findall(".//item")
        result = []
        for item in items[:15]:
            title = item.findtext("title") or ""
            link = item.findtext("link") or "#"
            desc = item.findtext("description") or ""
            pub = item.findtext("pubDate") or ""
            # strip CDATA and HTML tags from description
            desc = desc.replace("<![CDATA[","").replace("]]>","")
            import re
            desc = re.sub(r"<[^>]+>", "", desc).strip()[:200]
            title = title.replace("<![CDATA[","").replace("]]>","").strip()
            if title:
                result.append({"title": title, "url": link, "source": source_name,
                                "publishedAt": pub, "description": desc})
        return result, None
    except Exception as e:
        return [], str(e)

def collect_all_news():
    results = {"sources": {}, "articles": []}
    seen = set()

    # NewsAPI
    arts, err = fetch_newsapi()
    results["sources"]["NewsAPI"] = {"count": len(arts), "error": err}
    for a in arts:
        key = a["title"][:60].lower().replace(" ","")
        if key not in seen:
            seen.add(key)
            results["articles"].append(a)

    # GNews
    arts, err = fetch_gnews()
    results["sources"]["GNews"] = {"count": len(arts), "error": err}
    for a in arts:
        key = a["title"][:60].lower().replace(" ","")
        if key not in seen:
            seen.add(key)
            results["articles"].append(a)

    # RSS
    for url, name in RSS_FEEDS:
        arts, err = fetch_rss(url, name)
        results["sources"][name] = {"count": len(arts), "error": err}
        for a in arts:
            key = a["title"][:60].lower().replace(" ","")
            if key not in seen:
                seen.add(key)
                results["articles"].append(a)

    return results

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        print(f"  {args[0]} {args[1]}")

    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path, mime):
        with open(path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, x-api-key, anthropic-version")
        self.end_headers()

    def do_GET(self):
        if self.path == "/" or self.path == "/index.html":
            html_path = os.path.join(os.path.dirname(__file__), "india-market-intel.html")
            self.send_file(html_path, "text/html; charset=utf-8")
        elif self.path == "/api/news":
            print("  Fetching news from all sources...")
            data = collect_all_news()
            print(f"  Done: {len(data['articles'])} articles")
            self.send_json(data)
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        if self.path == "/api/anthropic":
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length)
            api_key = self.headers.get("x-api-key","")
            try:
                payload = json.loads(body)
                req = urllib.request.Request(
                    "https://api.anthropic.com/v1/messages",
                    data=json.dumps(payload).encode(),
                    headers={
                        "Content-Type": "application/json",
                        "x-api-key": api_key,
                        "anthropic-version": "2023-06-01",
                    },
                    method="POST"
                )
                with urllib.request.urlopen(req, timeout=60) as r:
                    resp_body = r.read().decode()
                resp_data = json.loads(resp_body)
                self.send_json(resp_data)
            except urllib.error.HTTPError as e:
                err_body = e.read().decode()
                self.send_json(json.loads(err_body), e.code)
            except Exception as e:
                self.send_json({"error": {"message": str(e)}}, 500)
        else:
            self.send_response(404)
            self.end_headers()

if __name__ == "__main__":
    bind = "localhost" if PORT == 7432 else "0.0.0.0"
    server = http.server.ThreadingHTTPServer((bind, PORT), Handler)
    print(f"\n  India Market Intel running at http://{bind}:{PORT}\n")
    if bind == "localhost":
        import webbrowser
        threading.Timer(0.5, lambda: webbrowser.open(f"http://localhost:{PORT}")).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  Server stopped.")
