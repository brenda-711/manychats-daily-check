---
name: manychat-daily-check
description: Daily ManyChat health check for an Instagram account. Catches broken or silent funnels (keyword comments that got no DM, dead links, flows that stopped running, a new follower welcome that sent nothing), ranks the comment funnels that performed best, shows the new follower welcome A/B test and any community invite A/B/C test, then builds one calm iOS-style page plus a plain TLDR and a Slack-ready TLDR. Use for "manychat daily check", "are my funnels working", "which comment funnel is doing best", "new follower automation stats", "community A/B/C test results", or to set up the same check as a daily scheduled task.
---

# ManyChat daily check

One page, read in 30 seconds: what is broken first, then what is working.

## What it checks

| Check | Red when | Yellow when |
|---|---|---|
| ManyChat connection | API does not answer | |
| Keyword comments answered | reply rate under 80% | any keyword comment got no DM |
| Button links (optional link check) | a link is broken | link check has not run in a day |
| Comment flows | a live "any post" flow got 0 new runs while its keyword got 3+ comments | a flow is no longer live |
| New follower welcome | 0 new sends since the last read | the split changed |
| Message steps | 100+ sends and 0 clicks | |

Then it ranks live comment flows by new DMs since the last read, shows each new follower welcome version's tap rate (Best = highest), and, if you run one, a community invite A/B/C test (Too early to call under 300 sent per version).

## Files

- `scripts/build.py`: reads the latest and previous read JSON, runs the comment scan, writes `index.html`, `summary.txt`, `slack.txt` into `data_dir`. `--no-scan` reuses the last scan.
- `scripts/comment_scan.py`: Instagram Graph API scan for keyword comments with no reply from the account, plus a ManyChat API ping. Trigger keywords come from your live flows automatically.
- `references/runbook.md`: how to read ManyChat in the browser (read only) and the JSON shape.
- `references/link-check.md`: the read-only check of every button link (https, full UTMs, page loads).
- `references/style.md`: the page design (frosted glass on sky blue, mint for good, burgundy for alerts).
- `examples/read.example.json`: a sample read.
- `config.example.json`: copy to `config.json` and fill in.

## Setup

1. `cp config.example.json config.json` and fill in `ig_user_id`, `ig_username`, `manychat_account` (the `fbXXXX` part of app.manychat.com URLs), `new_follower_flow_id`, and token file paths.
2. Save a Meta token with `instagram_basic` and `instagram_manage_comments` to `meta_token_file` (or set `META_SYSTEM_USER_TOKEN`). Optional: a ManyChat API token in `manychat_token_file`.
3. Optional: `link_check_dir` pointing at daily `<YYYY-MM-DD>.md` link check reports (table rows with PASS/FAIL), `page_url` for the published page, `not_triggers` for keywords to ignore, `slack_channel_id` for the daily post.

## Daily run

1. Read ManyChat in the browser, READ ONLY (never click Edit, Publish or Stop, never type into ManyChat). Follow `references/runbook.md` and save `<data_dir>/reads/read_<YYYY-MM-DD>_<HHMM>.json`.
2. Link check: follow `references/link-check.md` in the same tab and write `<link_check_dir>/<YYYY-MM-DD>.md`.
3. `python3 scripts/build.py` (runs the comment scan).
4. Draft fixes for missed DMs (see below), then `python3 scripts/build.py --no-scan` to add them.
5. Publish `<data_dir>/index.html` wherever the team looks (a Claude artifact works well).
6. Post `<data_dir>/slack.txt` to `slack_channel_id` if set. Post once per run, only after steps 3 to 5 succeed.
7. Tell the user: red items first with what to do, then the TLDR and the page link.

## Fix ready drafts (approve to send)

For every comment in `<data_dir>/state/last_health.json` `missed_samples`, write `<data_dir>/state/fixes.json`:

```json
{"date": "YYYY-MM-DD", "fixes": [
  {"cid": "<comment id from missed_samples>", "username": "...", "keyword": "design",
   "comment_reply": "just sent it, check your DMs",
   "dm": "hi! here's your link to ...",
   "dm_link": "https://..."}
]}
```

- `comment_reply`: one short line in the brand's voice saying the DM is on its way. Vary it between people. Follow the brand voice file named in config `brand_voice_file`, if set.
- `dm`: what that keyword's live ManyChat flow would have sent (read its first message), in one or two short lines. `dm_link`: that flow's button link; check it loads.
- The build adds a **Fix ready (approve to send)** block to the page and the Slack post, with the comment link, the reply and the DM for each person. A person or a Slack-reading agent (for example Claude Duet) sends exactly that text after approval. This skill never sends anything itself.
- Sent from a browser, the DM is a new message, so it may land in the person's message requests; the public comment reply tells them to look there.

If the browser or ManyChat is unavailable, copy the previous read with `"signed_in": false` and still run the build so the comment scan and link check go out.

## Rules

- ManyChat is read only. Never edit flows. Never reply to comments or send DMs yourself: draft them and wait for a human approval.
- No em or en dashes in the page or TLDRs; keep words plain.
- A missed DM is not always a broken flow: ManyChat skips people it already messaged recently. Check the flow before changing anything.
