"""
build_dashboard.py — pull r/Coles, categorise, write a static dashboard.html

Quickest possible version: no database, no server, no frontend build.
Run it, open dashboard.html. Re-run to refresh.

Setup (one time):
  pip install praw openai
  # Reddit creds: https://www.reddit.com/prefs/apps -> create app -> type "script"
  #   copy the client_id (under the app name) and the secret. Read-only, no login needed.
  export REDDIT_CLIENT_ID=...
  export REDDIT_CLIENT_SECRET=...
  export OPENAI_API_KEY=...

Run:
  python build_dashboard.py
"""

import os, json, html
import praw
from openai import OpenAI

SUBREDDIT = "Coles"
LIMIT = 40

CATEGORIES = [
    "Pricing & Specials", "Product Quality", "Stock & Availability",
    "Store Experience", "Staff", "Online & Delivery", "App & Flybuys", "Other",
]
POS, NEU, NEG = "#34d399", "#94a3b8", "#f87171"
SENT_COLOR = {"Positive": POS, "Neutral": NEU, "Negative": NEG}

reddit = praw.Reddit(
    client_id=os.environ["REDDIT_CLIENT_ID"],
    client_secret=os.environ["REDDIT_CLIENT_SECRET"],
    user_agent="coles-feedback-poc/0.1",
)  # read-only
llm = OpenAI()


def fetch_posts():
    out = []
    for s in reddit.subreddit(SUBREDDIT).new(limit=LIMIT):
        out.append({
            "id": s.id,
            "author": str(s.author) if s.author else "[deleted]",
            "title": s.title,
            "body": (s.selftext or "")[:600],
            "score": s.score,
            "comments": s.num_comments,
        })
    return out


def categorise(posts):
    """One LLM call tags every post. Returns {id: {category, sentiment}}."""
    listing = "\n".join(
        f'{i}. {p["title"]} — {p["body"][:200]}' for i, p in enumerate(posts)
    )
    prompt = f"""Categorise each Coles (Australian supermarket) subreddit post.
Categories: {CATEGORIES}
Sentiment: "Positive" | "Neutral" | "Negative"

Return ONLY JSON: {{"results": [{{"i": <index>, "category": "...", "sentiment": "..."}}]}}

Posts:
{listing}"""
    resp = llm.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
        temperature=0,
    )
    rows = json.loads(resp.choices[0].message.content).get("results", [])
    tags = {}
    for r in rows:
        i = r.get("i")
        if isinstance(i, int) and 0 <= i < len(posts):
            tags[posts[i]["id"]] = {
                "category": r.get("category", "Other"),
                "sentiment": r.get("sentiment", "Neutral"),
            }
    for p in posts:  # fill any gaps
        tags.setdefault(p["id"], {"category": "Other", "sentiment": "Neutral"})
    return tags


def donut(pos, neu, neg):
    total = pos + neu + neg
    if total == 0:
        return '<div class="donut"><div class="hole"></div></div>'
    segs, acc = [], 0
    for count, color in [(pos, POS), (neu, NEU), (neg, NEG)]:
        if count == 0:
            continue
        start = acc / total * 360
        acc += count
        end = acc / total * 360
        segs.append(f"{color} {start:.1f}deg {end:.1f}deg")
    return (f'<div class="donut" style="background:conic-gradient({", ".join(segs)})">'
            f'<div class="hole">{round(neg/total*100)}%<small>neg</small></div></div>')


def render(posts, tags):
    cat_counts = {c: 0 for c in CATEGORIES}
    sent_counts = {"Positive": 0, "Neutral": 0, "Negative": 0}
    for p in posts:
        t = tags[p["id"]]
        cat_counts[t["category"]] = cat_counts.get(t["category"], 0) + 1
        sent_counts[t["sentiment"]] = sent_counts.get(t["sentiment"], 0) + 1

    bars_data = sorted([(c, n) for c, n in cat_counts.items() if n], key=lambda x: -x[1])
    maxc = max((n for _, n in bars_data), default=1)
    bars = "".join(
        f'<div class="row"><span class="lbl">{html.escape(c)}</span>'
        f'<div class="track"><div class="bar" style="width:{n/maxc*100:.0f}%"></div></div>'
        f'<span class="cnt">{n}</span></div>'
        for c, n in bars_data
    )

    legend = "".join(
        f'<div class="leg"><span class="dot" style="background:{SENT_COLOR[s]}"></span>{s}'
        f'<b>{sent_counts[s]}</b></div>'
        for s in ["Positive", "Neutral", "Negative"]
    )

    feed = ""
    for p in posts:
        t = tags[p["id"]]
        feed += (
            f'<div class="post"><div class="meta">{html.escape(p["author"])} · '
            f'{p["score"]}&#9650; · {p["comments"]} comments</div>'
            f'<div class="title">{html.escape(p["title"])}</div>'
            + (f'<div class="body">{html.escape(p["body"][:240])}</div>' if p["body"] else "")
            + f'<div class="tags"><span class="tag">{html.escape(t["category"])}</span>'
            f'<span class="tag" style="color:{SENT_COLOR[t["sentiment"]]};'
            f'border-color:{SENT_COLOR[t["sentiment"]]}55">{t["sentiment"]}</span></div></div>'
        )

    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>r/Coles feedback</title><style>{CSS}</style></head>
<body><div class="wrap">
  <h1>r/Coles <span>feedback · {len(posts)} posts</span></h1>
  <div class="grid">
    <div class="card"><h2>Themes by volume</h2>{bars}</div>
    <div class="card"><h2>Sentiment</h2>
      <div class="sent">{donut(sent_counts["Positive"], sent_counts["Neutral"], sent_counts["Negative"])}
      <div class="legend">{legend}</div></div>
    </div>
  </div>
  <div class="card"><h2>Feed</h2>{feed}</div>
</div></body></html>"""


CSS = """
*{box-sizing:border-box} body{margin:0;background:#0f1419;color:#e6edf3;
  font-family:system-ui,sans-serif} .wrap{max-width:960px;margin:0 auto;padding:24px}
h1{font-size:18px;margin:0 0 16px} h1 span{color:#5c6b7a;font-weight:400;font-size:13px}
h2{font-size:12px;color:#8b98a8;text-transform:uppercase;letter-spacing:.05em;margin:0 0 14px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:12px}
@media(max-width:640px){.grid{grid-template-columns:1fr}}
.card{background:#161d27;border:1px solid #2a3645;border-radius:12px;padding:16px}
.row{display:flex;align-items:center;gap:10px;margin-bottom:8px}
.lbl{font-size:12px;width:120px;color:#cdd6e0;flex-shrink:0}
.track{flex:1;height:8px;background:#0f1419;border-radius:4px;overflow:hidden}
.bar{height:100%;background:#2dd4bf;border-radius:4px}
.cnt{font-size:12px;color:#8b98a8;width:20px;text-align:right;font-variant-numeric:tabular-nums}
.sent{display:flex;align-items:center;gap:20px}
.donut{width:140px;height:140px;border-radius:50%;position:relative;flex-shrink:0}
.hole{position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);width:88px;height:88px;
  border-radius:50%;background:#161d27;display:flex;flex-direction:column;align-items:center;
  justify-content:center;font-size:22px;font-weight:600;color:#f87171}
.hole small{font-size:10px;color:#8b98a8;font-weight:400;text-transform:uppercase}
.legend{display:flex;flex-direction:column;gap:8px}
.leg{display:flex;align-items:center;gap:8px;font-size:13px;color:#cdd6e0}
.leg b{margin-left:auto;color:#e6edf3} .dot{width:10px;height:10px;border-radius:3px}
.post{padding:12px 0;border-bottom:1px solid #2a3645}
.meta{font-size:11px;color:#5c6b7a;margin-bottom:3px}
.title{font-size:14px;font-weight:500;margin-bottom:3px}
.body{font-size:12px;color:#8b98a8;line-height:1.5;margin-bottom:8px}
.tags{display:flex;gap:6px;flex-wrap:wrap}
.tag{font-size:11px;padding:2px 8px;border-radius:999px;color:#8b98a8;
  background:#1b2531;border:1px solid #2a3645}
"""


if __name__ == "__main__":
    print(f"Fetching r/{SUBREDDIT}…")
    posts = fetch_posts()
    print(f"Categorising {len(posts)} posts…")
    tags = categorise(posts)
    with open("dashboard.html", "w", encoding="utf-8") as f:
        f.write(render(posts, tags))
    print("Done → open dashboard.html")