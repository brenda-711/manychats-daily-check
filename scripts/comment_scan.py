#!/usr/bin/env python3
"""comment_scan.py: are ManyChat keyword auto-replies firing on Instagram?

Signal 1 (Graph API): exact keyword comments should get a public reply from the account within GRACE_MIN.
Signal 2 (ManyChat API, optional): page/getInfo with the token in manychat_token_file.
Config: same config.json as build.py (ig_user_id, ig_username, meta_token_file, manychat_token_file, default_triggers).
Usage: python3 comment_scan.py [WINDOW_HOURS]   (default 26). JSON report to stdout.
"""
import json, os, re, sys, csv, urllib.request, urllib.parse
from datetime import datetime, timedelta, timezone

API = "v21.0"
_CFG = json.load(open(os.environ.get("MC_DAILY_CONFIG") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config.json")))
IG_USER = _CFG["ig_user_id"]
SELF = _CFG["ig_username"].lower().lstrip("@")
TRIGGERS = re.compile(os.environ.get("MC_TRIGGERS") or (r"\b(" + "|".join(_CFG.get("default_triggers", ["design"])) + r")\b"), re.I)  # build.py sets MC_TRIGGERS from the live flows
GRACE_MIN = 60          # ManyChat normally replies in seconds; 60 min is generous
WINDOW_H = int(sys.argv[1]) if len(sys.argv) > 1 else 26
HOME = os.path.expanduser("~")
BASE = os.path.expanduser(_CFG.get("data_dir", "~/manychat-daily"))

def read_tok(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return ""

def graph(node, **params):
    params["access_token"] = TOK
    url = f"https://graph.facebook.com/{API}/{node}?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read())
        except Exception:
            return {"error": {"message": f"HTTP {e.code}"}}
    except Exception as e:
        return {"error": {"message": str(e)}}

TOK = os.environ.get("META_SYSTEM_USER_TOKEN", "") \
    or read_tok(os.path.expanduser(_CFG.get("meta_token_file", "~/.meta_token"))) \
    or read_tok(os.path.join(BASE, ".tok"))

now = datetime.now(timezone.utc)
report = {
    "generated_at": now.isoformat(timespec="seconds"),
    "window_hours": WINDOW_H,
    "checks": {},
}

if not TOK:
    report["status"] = "NO_TOKEN"
    report["note"] = "No Meta token. Set META_SYSTEM_USER_TOKEN or save it to meta_token_file"
    print(json.dumps(report, indent=2)); sys.exit(0)

# --- check 1: token / IG API alive
acct = graph(IG_USER, fields="username,followers_count")
if acct.get("username") != SELF:
    report["status"] = "TOKEN_INVALID"
    report["checks"]["ig_api"] = acct.get("error", {}).get("message", "unexpected response")
    report["note"] = "Meta token expired or wrong account. Ask Eimri/Aviad for a fresh key."
    print(json.dumps(report, indent=2)); sys.exit(0)
report["checks"]["ig_api"] = "ok"

# --- check 2: trigger-comment reply coverage
since = now - timedelta(hours=WINDOW_H)
grace_cutoff = now - timedelta(minutes=GRACE_MIN)
# comments in the window can land on older posts, so look back 30 days of media
media_since = int((now - timedelta(days=30)).timestamp())
media, after = [], None
while True:
    p = {"fields": "id,permalink,timestamp,comments_count", "limit": 50, "since": media_since}
    if after: p["after"] = after
    page = graph(f"{IG_USER}/media", **p)
    media += page.get("data", [])
    after = page.get("paging", {}).get("cursors", {}).get("after")
    if not after or not page.get("data"): break

triggers, longform = [], []
for m in media:
    if not m.get("comments_count"): continue
    c_after = None
    while True:
        p = {"fields": "id,text,username,timestamp,"
                       "replies{id,text,username,timestamp}", "limit": 100}
        if c_after: p["after"] = c_after
        page = graph(f"{m['id']}/comments", **p)
        for c in page.get("data", []):
            ts = c.get("timestamp", "")
            u = (c.get("username") or "").lower()
            txt = c.get("text") or ""
            try:
                cdt = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S%z")
            except ValueError:
                continue
            if cdt < since or u == SELF or not TRIGGERS.search(txt):
                continue
            replies = (c.get("replies") or {}).get("data", [])
            replied = any((r.get("username") or "").lower() == SELF for r in replies)
            # real trigger comments are the keyword alone (or nearly); a trigger word
            # buried in a longer sentence is usually promo spam — track, don't count
            if len(txt.split()) > 5:
                longform.append({
                    "text": txt[:120], "username": c.get("username", ""),
                    "timestamp": ts, "post": m.get("permalink", ""),
                    "replied": replied,
                })
                continue
            # exact = the comment IS the keyword (± punctuation/emoji); only exact
            # unreplied comments count as misses — ManyChat may legitimately skip
            # incidental mentions like "Great color palette!"
            stripped = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", txt)).strip()
            triggers.append({
                "text": txt[:120], "username": c.get("username", ""),
                "timestamp": ts, "post": m.get("permalink", ""),
                "cid": c.get("id", ""),
                "replied": replied, "past_grace": cdt < grace_cutoff,
                "exact": bool(TRIGGERS.fullmatch(stripped)),
            })
        c_after = page.get("paging", {}).get("cursors", {}).get("after")
        if not c_after or not page.get("data"): break

total = len(triggers)
replied_n = sum(t["replied"] for t in triggers)
missed = [t for t in triggers if not t["replied"] and t["past_grace"] and t["exact"]]
incidental = [t for t in triggers if not t["replied"] and t["past_grace"] and not t["exact"]]
report["trigger_comments"] = {
    "total": total, "replied": replied_n,
    "unreplied_past_grace": len(missed),
    "reply_rate": round(replied_n / total, 2) if total else None,
}
report["missed_samples"] = missed[:10]
report["incidental_mentions_not_counted"] = incidental[:10]
report["longform_mentions_not_counted"] = longform[:10]

# which keywords actually fired this window (bullet 1 of the report format)
seen = {}
for t in triggers:
    m_kw = TRIGGERS.search(t["text"])
    if m_kw:
        kw = re.sub(r"\s+", " ", m_kw.group(0)).strip().upper()
        seen[kw] = seen.get(kw, 0) + 1
report["triggers_seen"] = dict(sorted(seen.items(), key=lambda kv: -kv[1]))

# --- check 3 (optional): direct ManyChat API connection check
mctok = read_tok(os.path.expanduser(_CFG.get("manychat_token_file", "~/.manychat_token")))
if mctok:
    try:
        req = urllib.request.Request("https://api.manychat.com/fb/page/getInfo",
                                     headers={"Authorization": f"Bearer {mctok}"})
        with urllib.request.urlopen(req, timeout=30) as r:
            info = json.load(r)
        ok = info.get("status") == "success"
        report["checks"]["manychat_api"] = "ok" if ok else f"error: {info}"
    except urllib.error.HTTPError as e:
        report["checks"]["manychat_api"] = f"auth/http error {e.code} — token bad or page disconnected"
    except Exception as e:
        report["checks"]["manychat_api"] = f"unreachable: {e}"
else:
    report["checks"]["manychat_api"] = "skipped (no manychat_token_file)"

# --- verdict
mc = report["checks"]["manychat_api"]
mc_bad = mctok and mc != "ok"
if mc_bad or (total >= 2 and replied_n == 0 and len(missed) >= 2):
    status = "CRITICAL"   # nothing replied / ManyChat itself says disconnected
elif missed:
    status = "WARN"       # some trigger comments slipped through
elif total == 0:
    status = "NO_DATA"    # no trigger comments this window; nothing to verify
else:
    status = "OK"
report["status"] = status

# --- append log row (idempotent per date: overwrite today's row)
logp = os.path.join(BASE, "health-log.csv")
today = now.strftime("%Y-%m-%d")
rows = []
if os.path.exists(logp):
    with open(logp) as f:
        rows = [r for r in csv.reader(f) if r and r[0] not in ("date", today)]
with open(logp, "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["date", "status", "triggers", "replied", "missed_past_grace", "manychat_api"])
    w.writerows(rows)
    w.writerow([today, status, total, replied_n, len(missed),
                "ok" if mc == "ok" else ("skipped" if not mctok else "bad")])

print(json.dumps(report, indent=2))
