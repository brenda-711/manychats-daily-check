#!/usr/bin/env python3
"""ManyChat daily check: broken funnels, top comment funnels, A/B tests, new follower welcome.

Inputs
  reads/read_<date>_<HHMM>.json   today's ManyChat read from Chrome (see DAILY-RUN.md); the one before it is the baseline
  scripts/comment_scan.py          Instagram comment scan (missed keyword replies) + ManyChat API connection
  <link_check_dir>/<date>.md       optional daily link check report (broken links), see config
Output
  index.html (the page), summary.txt (the TLDR), state/last_health.json
Usage: python3 build.py [--no-scan]
"""
import glob, html, json, os, re, subprocess, sys
from datetime import datetime

HOME = os.path.expanduser("~")
HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.environ.get("MC_DAILY_CONFIG") or os.path.join(HERE, "..", "config.json")))
BASE = os.path.expanduser(CFG.get("data_dir", "~/manychat-daily"))
HC = os.path.join(HERE, "comment_scan.py")
UTM = os.path.expanduser(CFG["link_check_dir"]) if CFG.get("link_check_dir") else ""
NOT_TRIGGERS = set(k.lower() for k in CFG.get("not_triggers", []))  # keywords never counted as triggers
PAGE_URL = CFG.get("page_url", "")
MC = CFG.get("manychat_account", "")  # e.g. fb1234567 from app.manychat.com/<this>/...
NF_FLOW = CFG.get("new_follower_flow_id", "")
os.makedirs(os.path.join(BASE, "state"), exist_ok=True)
os.makedirs(os.path.join(BASE, "reads"), exist_ok=True)
E = html.escape


def load_reads():
    files = sorted(glob.glob(os.path.join(BASE, "reads", "read_*.json")))
    if not files:
        sys.exit("no ManyChat read in reads/")
    cur = json.load(open(files[-1]))
    prev = json.load(open(files[-2])) if len(files) > 1 else None
    return cur, prev


def flows_of(read):
    return [dict(status=f[0], name=f[1], runs=f[2] or 0, ctr=f[3], scope=f[4], kw=(f[5] or "").lower()) for f in read.get("flows", [])]


def run_health(cur):
    out = os.path.join(BASE, "state", "last_health.json")
    if "--no-scan" in sys.argv and os.path.exists(out):
        return json.load(open(out))
    kws = sorted({f["kw"] for f in flows_of(cur) if f["status"] == "LIVE" and f["scope"] == "any" and f["kw"] and f["kw"] not in NOT_TRIGGERS})
    env = dict(os.environ)
    if kws:
        env["MC_TRIGGERS"] = r"\b(" + "|".join(re.escape(k).replace(r"\ ", r"\s*") for k in kws) + r")\b"
    try:
        r = subprocess.run([sys.executable, HC, "26"], capture_output=True, text=True, env=env, timeout=600)
        h = json.loads(r.stdout)
    except Exception as e:  # scan failed: say so on the page
        h = {"status": "ERROR", "error": str(e)[:200], "checks": {}}
    json.dump(h, open(out, "w"), indent=1)
    return h


def utm_report():
    if not UTM:
        return None, [], 0
    files = sorted(set(glob.glob(os.path.join(UTM, "20[2-9][0-9]-*.md"))))
    if not files:
        return None, [], 0
    f = files[-1]
    broken, notag = [], 0
    for line in open(f):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 6 or not cells[-1].startswith("FAIL"):
            continue
        if "missing utm_content" in cells[-1]:
            notag += 1
        else:
            broken.append({"flow": cells[0], "button": cells[2], "why": cells[-1][5:].strip()})
    return os.path.basename(f)[:10], broken, notag


def main():
    cur, prev = load_reads()
    h = run_health(cur)
    utm_date, broken_links, notag = utm_report()
    today = datetime.now().strftime("%Y-%m-%d")
    issues = []  # (level, title, detail, link)

    chk = h.get("checks", {})
    if chk.get("manychat_api") not in (None, "ok"):
        issues.append(("red", "ManyChat connection is down", "The ManyChat API did not answer for this account. No DMs may be going out. Open ManyChat > Settings > Instagram and reconnect.", (f"https://app.manychat.com/{MC}/settings" if MC else None)))
    if h.get("status") == "ERROR" or chk.get("ig_api") not in (None, "ok"):
        issues.append(("yellow", "Could not read Instagram comments today", "The comment scan failed (Meta token). Missed replies below may be incomplete.", None))
    if not cur.get("signed_in", True):
        issues.append(("yellow", "ManyChat is signed out in Chrome", "Funnel stats could not be read. Sign in to ManyChat in Chrome and the next check fills them in.", "https://app.manychat.com/"))

    # missed keyword comments
    tc = h.get("trigger_comments", {})
    missed = h.get("missed_samples", [])
    # fixes drafted by the daily run (state/fixes.json, keyed by comment id, today only)
    fixes = {}
    fp = os.path.join(BASE, "state", "fixes.json")
    if os.path.exists(fp):
        fj = json.load(open(fp))
        if fj.get("date") == today:
            fixes = {str(f["cid"]): f for f in fj.get("fixes", [])}
    def fix_html(m):
        f = fixes.get(str(m.get("cid", "")))
        if not f:
            return ""
        return (f'<br><span class="fix"><span class="mono">Fix ready</span> Reply: "{E(f["comment_reply"])}"'
                f'<br>DM: "{E(f["dm"])}"' + (f' <a href="{E(f["dm_link"])}">link</a>' if f.get("dm_link") else "") + '</span>')
    if missed:
        rate = tc.get("reply_rate")
        lvl = "red" if (rate is not None and rate < 0.8) else "yellow"
        n = tc.get("unreplied_past_grace", len(missed))
        rows = "".join(f'<li><a href="{E(m["post"])}c/{E(str(m.get("cid","")))}/">@{E(m["username"])}</a> commented "{E(m["text"][:40])}"{fix_html(m)}</li>' for m in missed[:10])
        lead = "Fixes are drafted below and posted to Slack for approval." if fixes else "Reply to these by hand:"
        issues.append((lvl, f"{n} keyword comment{'s' if n != 1 else ''} got no DM", f"ManyChat answered {tc.get('replied',0)} of {tc.get('total',0)} keyword comments in the last 26 hours. {lead}<ul>{rows}</ul>", None))

    for b in broken_links:
        issues.append(("red", f"Broken link: {b['flow']}", f"Button \"{b['button']}\": {b['why']}", None))

    cf, pf = flows_of(cur), (flows_of(prev) if prev else [])
    pmap = {f["name"]: f for f in pf}
    hours = None
    if prev:
        hours = (datetime.fromisoformat(cur["read_at"]) - datetime.fromisoformat(prev["read_at"])).total_seconds() / 3600
    seen = {k.lower(): v for k, v in (h.get("triggers_seen") or {}).items()}

    # live flow went quiet / stopped
    for f in cf:
        p = pmap.get(f["name"])
        f["new"] = (f["runs"] - p["runs"]) if p else f["runs"]
        comments = seen.get(f["kw"], 0) if f["kw"] else 0
        if p and f["status"] == "LIVE" and f["scope"] == "any" and f["new"] == 0 and comments >= 3:
            issues.append(("red", f"{f['name']} is not firing", f"{comments} people commented \"{f['kw']}\" since yesterday but the flow sent 0 DMs. Open it and check the trigger is on.", None))
    for p in pf:
        if p["status"] == "LIVE" and not any(f["name"] == p["name"] and f["status"] == "LIVE" for f in cf):
            issues.append(("yellow", f"{p['name']} is no longer live", "It was live at the last check. Fine if you turned it off on purpose.", None))

    # new follower
    nf = cur.get("newfollower") or {}
    pnf = {s["key"]: s for s in ((prev or {}).get("newfollower") or {}).get("steps", [])}
    for s in nf.get("steps", []):
        p = pnf.get(s["key"])
        s["d"] = {k: s[k] - p[k] for k in ("sent", "opened", "clicks")} if p and s["sent"] >= p["sent"] else None
    if pnf and nf.get("steps"):
        tot = sum((s["d"] or {}).get("sent", 0) for s in nf["steps"])
        if tot == 0:
            issues.append(("red", "New follower welcome sent 0 DMs", "No welcome DMs since the last check. Open the NEW FOLLOWER flow and check it is live.", (f"https://app.manychat.com/{MC}/cms/files/{NF_FLOW}" if MC and NF_FLOW else None)))
        for s in nf["steps"]:
            if s["d"] and s["d"]["sent"] >= 100 and s["d"]["clicks"] == 0:
                issues.append(("red", f"Nobody tapped {s['button']}", f"{s['d']['sent']} people got \"{s['name']}\" since the last check and 0 tapped. The button may be broken.", None))
    if prev and (prev.get("newfollower") or {}).get("split") and prev["newfollower"]["split"] != nf.get("split"):
        issues.append(("yellow", "New follower test changed", f"Was {prev['newfollower']['split']}, now {nf.get('split')}. Numbers below restart from today.", None))

    from datetime import timedelta
    fresh = bool(utm_date) and utm_date >= (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    if utm_date and not fresh:
        issues.append(("yellow", "Link check has not run since " + utm_date, "The daily link check may be paused.", None))

    issues.sort(key=lambda i: 0 if i[0] == "red" else 1)
    reds = sum(1 for i in issues if i[0] == "red")
    if not issues:
        head, tone = "All funnels are working", "ok"
    else:
        head = f"{len(issues)} thing{'s' if len(issues) != 1 else ''} need{'s' if len(issues) == 1 else ''} a look"
        tone = "red" if reds else "yellow"

    # ---- comment funnel ranking
    live = [f for f in cf if f["status"] == "LIVE" and f["scope"] != "follow"]
    window = (f"last {round(hours)} hours" if hours < 48 else f"since {datetime.fromisoformat(prev['read_at']).strftime('%b %-d')}") if hours else "all time (first check, daily numbers start tomorrow)"
    key = (lambda f: f["new"] or 0) if prev else (lambda f: f["runs"])
    ranked = sorted(live, key=key, reverse=True)
    top = max([key(f) for f in ranked] + [1])

    def frow(f, i):
        n = key(f)
        ctr = "" if f["ctr"] is None else f"{f['ctr']:g}% tap"
        return (f'<li><div class="l"><span>{E(f["name"])}</span><small>"{E(f["kw"] or "?")}" on {"any post" if f["scope"]=="any" else "one post"}</small></div>'
                f'<div class="r"><span>{n:,} DMs</span><small>{ctr}</small></div></li>')
    top5 = "".join(frow(f, i + 1) for i, f in enumerate(ranked[:5]))
    rest = "".join(frow(f, i + 6) for i, f in enumerate(ranked[5:]))

    # ---- new follower rows
    steps = nf.get("steps", [])
    def pct(a, b):
        return f"{100*a/b:.1f}%" if b else "n/a"
    use_d = all(s.get("d") for s in steps) and steps
    best = max(steps, key=lambda s: ((s["d"]["clicks"] / s["d"]["sent"]) if use_d and s["d"]["sent"] else s["clicks"] / max(s["sent"], 1)), default=None)
    def rb(frac):
        return f'<i class="rb"><b style="width:{max(3, min(100, 100*frac)):.0f}%"></b></i>'
    def rate(s):
        d = s["d"] if use_d else s
        return d["clicks"] / max(d["sent"], 1)
    nmax = max([rate(s) for s in steps] + [0.0001])
    cards = ""
    for s in steps:
        d = s["d"] if use_d else s
        cards += (f'<li><div class="l"><span>{E(s["name"])}{" <b class=best>Best</b>" if s is best else ""}</span><small>{E(s["button"].title())}</small>{rb(rate(s)/nmax)}</div>'
                  f'<div class="r"><span>{pct(d["clicks"], d["sent"])} tapped</span><small>{d["sent"]:,} sent, {pct(d["opened"], d["sent"])} opened</small></div></li>')
    nfwin = "since the last check" if use_d else "all time"

    # ---- community A/B/C comment test
    com = cur.get("community") or {}
    arms = com.get("arms", [])
    for a_ in arms:
        a_["group"] = a_["first_tap"] if a_.get("invite_sent") is None else (a_.get("accept") or 0) + (a_.get("followup_tap") or 0)
    cbest = max(arms, key=lambda a_: a_["group"] / max(a_["sent"], 1), default=None)
    cmax = max([a_["group"] / max(a_["sent"], 1) for a_ in arms] + [0.0001])
    crow = ""
    for a_ in arms:
        if a_.get("invite_sent") is None:
            path = f"{pct(a_['first_tap'], a_['sent'])} tapped straight to group"
        else:
            path = f"{pct(a_['first_tap'], a_['sent'])} tapped, {pct(a_['accept'], a_['invite_sent'])} accepted"
        crow += (f'<li><div class="l"><span>{E(a_["key"])} · {E(a_["name"])}{" <b class=best>Best</b>" if a_ is cbest and len(arms) > 1 else ""}</span>'
                 f'<small>{a_["sent"]:,} sent, {pct(a_["opened"], a_["sent"])} opened</small>{rb((a_["group"] / max(a_["sent"], 1)) / cmax)}</div>'
                 f'<div class="r"><span>{pct(a_["group"], a_["sent"])} to group</span><small>{path}</small></div></li>')
    early = arms and min(a_["sent"] for a_ in arms) < 300
    cnote = ("Too early to call: about 300 per version needed. " if early else "") + "Taps on the group link, not joins (the destination usually hides which version people came from)."
    csec = (f'<h2>Community A/B/C test, since {E(com.get("since",""))}</h2><ul>{crow}</ul><p class="foot">{cnote}</p>') if arms else ""

    iss = "".join(f'<li class="i"><div class="l"><span><i class="dot {lv}"></i>{E(t)}</span><small>{d}</small></div>'
                  f'{f"<a class={chr(34)}go{chr(34)} href={chr(34)}{E(l)}{chr(34)}>Open</a>" if l else ""}</li>' for lv, t, d, l in issues)
    ok_rows = []
    ok_rows.append(("Connection", "Connected" if chk.get("manychat_api") == "ok" else "Not connected"))
    if tc.get("total"):
        ok_rows.append(("Keyword comments answered", f"{tc.get('replied',0)} of {tc['total']}"))
    ok_rows.append(("Button links", ("All open" if not broken_links else f"{len(broken_links)} broken") if fresh else "Not checked lately"))
    if notag:
        ok_rows.append(("Buttons without tracking", f"{notag}"))
    okp = "".join(f'<li><div class="l"><span>{E(a)}</span></div><div class="r"><span class="g">{E(b)}</span></div></li>' for a, b in ok_rows)
    tag = ""

    tot, rep_ = tc.get("total") or 0, tc.get("replied") or 0
    hr = rep_ / tot if tot else None
    hero = dict(hval=(f"{100*hr:.0f}%" if hr is not None else "n/a"), hsub=(f"{rep_} of {tot} got their DM, last 26h" if tot else "No keyword comments in the last 26 hours"),
                hpill=("In range" if (hr is None or hr >= 0.9) else "Needs a look"), hcls=("ok" if (hr is None or hr >= 0.9) else "warn"),
                hpos=f"{max(1.5, min(98.5, 100*((hr if hr is not None else 1) - 0.8) / 0.2)):.1f}")
    read_at = datetime.fromisoformat(cur["read_at"]).strftime("%b %-d, %-I:%M%p").replace("AM", "am").replace("PM", "pm")
    page = TEMPLATE.format(date=datetime.now().strftime("%A, %b %-d"), head=E(head), tone=tone, issues=iss or "<li><div class=l><span class=g>Nothing, all good</span></div></li>", ok=okp, tag=tag,
                           window=E(window), top5=top5, rest=rest, nrest=len(ranked) - 5, cards=cards, nfwin=nfwin,
                           split=E(nf.get("split", "")), read_at=read_at, csec=csec, **hero)
    open(os.path.join(BASE, "index.html"), "w").write(page)

    lead = ranked[0] if ranked else None
    tl = [f"ManyChat daily check: {head.lower()}."]
    tl += [f"- {t}" for lv, t, d, l in issues]
    if lead:
        tl.append(f"Top comment funnel ({window.split(' (')[0]}): {lead['name']}, {key(lead):,} DMs.")
    if best:
        bd = best["d"] if use_d else best
        pass
    if cbest:
        tl.append(f"Community A/B/C: {cbest['key']} ({cbest['name']}) leads, {pct(cbest['group'], cbest['sent'])} to group" + (" (too early to call)." if early else "."))
    if best:
        tl.append(f"New follower: {best['name']} leads, {pct(bd['clicks'], bd['sent'])} tapped ({nfwin}).")
    open(os.path.join(BASE, "summary.txt"), "w").write("\n".join(tl) + "\n")

    # ---- Slack TLDR (posted to the team channel by the daily task)
    def strip(h):
        return re.sub(r"<[^>]+>", "", h)
    sl = [f"**Daily ManyChats check** ({datetime.now().strftime('%b %-d')})", ""]
    if issues:
        sl.append(f"**{head}:**")
        for lv, t, d, l in issues:
            if missed and t.endswith("got no DM"):
                sl.append(f"• {t}" + (", fixes ready below" if fixes else ", reply by hand:"))
                if not fixes:
                    sl += [f"    ◦ @{m['username']} (\"{m['text'][:30]}\")" for m in missed[:10]]
            else:
                sl.append(f"• {t}")
        sl.append("")
    fx = [(m, fixes[str(m.get("cid", ""))]) for m in missed[:10] if str(m.get("cid", "")) in fixes]
    if fx:
        sl.append("**Fix ready (approve to send)**")
        for i, (m, f) in enumerate(fx, 1):
            sl.append(f"{i}. @{m['username']} commented \"{m['text'][:40]}\" on {m['post']}c/{m.get('cid','')}/")
            sl.append(f"    ◦ Comment reply: \"{f['comment_reply']}\"")
            sl.append(f"    ◦ DM: \"{f['dm']}\"" + (f" {f['dm_link']}" if f.get("dm_link") else ""))
        sl.append(f"_After the owner approves, send exactly this text from @{CFG.get('ig_username', 'the account')} on Instagram: the comment reply on the comment, the DM as a new message to that person._")
        sl.append("")
    okbits = []
    if chk.get("manychat_api") == "ok":
        okbits.append("ManyChat connected")
    if tot:
        okbits.append(f"{rep_} of {tot} keyword comments answered ({100*rep_/tot:.0f}%)")
    if fresh and not broken_links:
        okbits.append("all button links open")
    if okbits:
        sl += [("**Everything else is working:** " if issues else "**All good:** ") + ", ".join(okbits), ""]
    if ranked:
        sl.append(f"**Top comment funnels ({window.split(' (')[0]})**")
        for i, f in enumerate(ranked[:3]):
            ctr = "" if f["ctr"] is None else f", {f['ctr']:g}% tap"
            sl.append(f"{i+1}. {f['name']}: {key(f):,} DMs{ctr}")
        sl.append("")
    if cbest:
        others = ", ".join(f"{a_['key']} {pct(a_['group'], a_['sent'])}" for a_ in arms if a_ is not cbest)
        sl += [f"**Community A/B/C (since {com.get('since','')}):** {cbest['key']} \"{cbest['name'].lower()}\" leads at {pct(cbest['group'], cbest['sent'])} to group, {others}" + (f". Too early to call (~{min(a_['sent'] for a_ in arms)} per version)" if early else ""), ""]
    if best:
        bd = best["d"] if use_d else best
        others = ", ".join(f"{s_['name']} {pct((s_['d'] if use_d else s_)['clicks'], (s_['d'] if use_d else s_)['sent'])}" for s_ in steps if s_ is not best)
        sl += [f"**New follower welcome ({nfwin}):** {best['name']} leads at {pct(bd['clicks'], bd['sent'])} tapped, {others}", ""]
    if PAGE_URL:
        sl.append(f"Full page: {PAGE_URL}")
    open(os.path.join(BASE, "slack.txt"), "w").write("\n".join(sl) + "\n")
    print("\n".join(tl))


TEMPLATE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Daily ManyChats check</title>
<meta name="claude:search" content="A daily ManyChat health page for an Instagram account. It says whether any DM funnel is broken, ranks the comment keyword funnels by DMs sent and link taps, and compares the new follower and community welcome DM versions. Calm wellness style: blurred warm and blue haze background, frosted glass panels, thin type, mint in range pills.">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500&family=Inter+Tight:wght@400&family=DM+Mono:wght@400&display=swap" rel="stylesheet">
<style>
:root{{color-scheme:light dark;--ink:light-dark(#1d2420,#f4f1ea);--mut:light-dark(rgba(29,36,32,.58),rgba(244,241,234,.6));--glass:light-dark(rgba(255,255,255,.46),rgba(30,32,30,.46));--edge:light-dark(rgba(255,255,255,.75),rgba(255,255,255,.12));--sep:light-dark(rgba(29,36,32,.09),rgba(255,255,255,.08));--mint:#b9f0a4;--butter:#7a1f3d;--track:light-dark(rgba(29,36,32,.1),rgba(255,255,255,.14))}}
:root[data-theme=light]{{color-scheme:light}}:root[data-theme=dark]{{color-scheme:dark}}
*{{box-sizing:border-box;min-width:0}}
html{{background:light-dark(#eef1f5,#0c1520)}}
body{{margin:0;color:var(--ink);font:300 16px/1.45 Inter,-apple-system,"Helvetica Neue",system-ui,sans-serif;-webkit-font-smoothing:antialiased;overflow-x:clip;min-height:100vh;
background:radial-gradient(55% 40% at 0% 48%,light-dark(rgba(120,178,224,.62),rgba(40,90,140,.7)) 0%,transparent 70%),radial-gradient(55% 40% at 100% 52%,light-dark(rgba(120,178,224,.62),rgba(40,90,140,.7)) 0%,transparent 70%),linear-gradient(180deg,light-dark(#f4f6f9,#0c1520) 0%,light-dark(#cfe2f1,#16324b) 45%,light-dark(#ffffff,#0a0f15) 100%);background-attachment:fixed}}
main{{max-width:680px;margin:0 auto;padding:44px 18px 64px}}
.mono,h2,.pill{{font-family:"DM Mono",ui-monospace,Menlo,monospace;font-weight:400;text-transform:uppercase;letter-spacing:.04em}}
.date{{display:inline-block;font-size:13px;margin:0 0 18px;color:var(--mut)}}
h1{{font-family:"Standard CT","Standard","Inter Tight",Inter,"Helvetica Neue",sans-serif;font-size:clamp(40px,7vw,64px);line-height:.92;font-weight:400;letter-spacing:-.05em;margin:0 0 18px}}
.pill{{display:inline-block;white-space:nowrap;flex:none;font-size:12px;padding:5px 12px;border-radius:999px;color:#1d2420;background:var(--mint)}}.pill.warn,.pill.yellow,.pill.red{{background:var(--butter);color:#fbeef1}}.pill.sm{{font-size:10px;padding:3px 9px}}
.hero{{position:relative;margin:18px 0 4px;padding:14px 20px;border-radius:22px;color:#f4f1ea;background:rgba(28,30,28,.58);border:1px solid rgba(255,255,255,.14);backdrop-filter:blur(22px) saturate(1.2);-webkit-backdrop-filter:blur(22px) saturate(1.2)}}
.hero .top{{display:flex;justify-content:space-between;align-items:flex-start;gap:12px}}.hero h3{{margin:0;font-weight:400;font-size:14px;line-height:1.2}}
.hero .v{{font-size:13px;margin:4px 0 2px;color:rgba(244,241,234,.75)}}.hero .v b{{font-weight:300;font-size:26px;color:#f4f1ea;margin-right:6px;vertical-align:-2px}}
.range{{position:relative;display:grid;grid-template-columns:1fr 1fr;gap:5px;margin-top:10px}}.range i{{height:5px;border-radius:3px;background:rgba(255,255,255,.22)}}.range i:nth-child(2){{background:var(--mint)}}.rl{{display:flex;justify-content:space-between;font:400 10px "DM Mono",monospace;color:rgba(244,241,234,.6);margin-top:6px}}
.range em{{position:absolute;top:-9px;width:0;height:0;border:4px solid transparent;border-top:5px solid #f4f1ea;transform:translateX(-4px)}}
h2{{display:inline-block;font-size:12px;color:var(--ink);border:1px solid currentColor;border-radius:999px;padding:5px 12px;margin:36px 0 12px;opacity:.8}}
ul{{list-style:none;margin:0;padding:4px 0;border-radius:22px;background:var(--glass);border:1px solid var(--edge);backdrop-filter:blur(20px) saturate(1.15);-webkit-backdrop-filter:blur(20px) saturate(1.15)}}
ul>li{{display:flex;justify-content:space-between;align-items:center;gap:14px;padding:13px 20px;min-height:48px;position:relative}}
ul>li+li:before{{content:"";position:absolute;top:0;left:20px;right:20px;border-top:1px solid var(--sep)}}
.l{{display:flex;flex-direction:column;flex:1}}.r{{display:flex;flex-direction:column;align-items:flex-end;text-align:right;flex:none}}
.l>span,.r>span{{font-weight:400}}small{{color:var(--mut);font-size:13px;margin-top:2px}}.g{{color:var(--mut)}}
.best{{font:400 11px "DM Mono",monospace;text-transform:uppercase;letter-spacing:.04em;color:#1d2420;background:var(--mint);padding:2px 8px;border-radius:999px;margin-left:8px;vertical-align:2px}}
.rb{{display:block;height:4px;border-radius:2px;background:var(--track);margin-top:9px;max-width:220px}}.rb b{{display:block;height:100%;border-radius:2px;background:var(--mint)}}
.dot{{display:inline-block;width:7px;height:7px;border-radius:50%;background:var(--mint);margin-right:9px;vertical-align:.15em}}.dot.yellow{{background:#8e2445}}.dot.red{{background:#e0745c}}
a{{color:var(--ink);text-decoration:underline;text-decoration-color:var(--mut);text-underline-offset:3px}}.go{{flex:none;font:400 12px "DM Mono",monospace;text-transform:uppercase;text-decoration:none;border:1px solid currentColor;border-radius:999px;padding:4px 10px}}
li.i small ul{{background:none;border:0;border-radius:0;backdrop-filter:none;-webkit-backdrop-filter:none;margin-top:6px;padding:0}}li.i small ul li{{padding:3px 0;min-height:0;display:block}}li.i small ul li:before{{display:none}}
details summary{{list-style:none;cursor:pointer;font:400 12px "DM Mono",monospace;text-transform:uppercase;letter-spacing:.04em;padding:14px 20px;min-height:44px}}details summary::-webkit-details-marker{{display:none}}
.fix{{display:block;margin-top:4px;padding:8px 10px;border-radius:12px;background:light-dark(rgba(255,255,255,.55),rgba(255,255,255,.06));color:var(--ink)}}.fix .mono{{font-size:10px;color:var(--mut);margin-right:6px}}
.foot{{font-size:13px;color:var(--mut);margin:10px 8px 0}}
@media(min-width:760px){{main{{max-width:1240px;padding:48px 32px 64px}}.cols{{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:0 28px;align-items:start}}.head{{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:28px;align-items:end}}.hero{{margin:0;width:100%}}}}
@media(min-width:1200px){{main{{padding:64px 48px 72px}}.cols{{gap:0 40px}}.head{{gap:40px}}}}
@media(prefers-reduced-transparency:reduce){{ul,.hero{{backdrop-filter:none;-webkit-backdrop-filter:none}}}}
</style></head><body><main>
<div class="head"><header><span class="date mono">{date}</span><h1>daily manychats check</h1><span class="pill {tone}">{head}</span></header>
<div class="hero"><div class="top"><h3>Keyword comments answered</h3><span class="pill sm {hcls}">{hpill}</span></div>
<p class="v"><b>{hval}</b>{hsub}</p><div class="range"><i></i><i></i><em style="left:{hpos}%"></em></div><div class="rl"><span>80%</span><span>90%</span><span>100%</span></div></div></div>
<div class="cols"><div>
<h2>Needs a look</h2><ul>{issues}</ul>
<h2>Checks</h2><ul>{ok}</ul>
<h2>New follower welcome, {nfwin}</h2><ul>{cards}</ul>
</div><div>
<h2>Top comment funnels, {window}</h2><ul>{top5}<li style="padding:0"><details style="width:100%"><summary>Show {nrest} more</summary><ul style="background:none;border:0;backdrop-filter:none;-webkit-backdrop-filter:none">{rest}</ul></details></li></ul>
{csec}
</div></div>
<p class="foot">Split {split}. ManyChat read {read_at}. Tap rates for comment funnels are all time.</p>
</main></body></html>"""

if __name__ == "__main__":
    main()
