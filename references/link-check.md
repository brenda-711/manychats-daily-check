# Link check (runs inside the daily check, before build.py)

Writes <link_check_dir>/YYYY-MM-DD.md, which build.py reads for the Button links row.


You are checking your ManyChat links. READ-ONLY: never click Edit, Update, Publish, Set Live, Stop, never type into any field, never sign in or enter credentials, never send a message. If ManyChat shows a sign-in page, stop and report "ManyChat signed out in Chrome, the owner needs to sign in" — do not try to sign in.

## Setup
- Use Claude in Chrome. Load tools in ONE ToolSearch call: select:mcp__claude-in-chrome__list_connected_browsers,mcp__claude-in-chrome__select_browser,mcp__claude-in-chrome__tabs_context_mcp,mcp__claude-in-chrome__tabs_create_mcp,mcp__claude-in-chrome__navigate,mcp__claude-in-chrome__computer,mcp__claude-in-chrome__find,mcp__claude-in-chrome__get_page_text,mcp__claude-in-chrome__javascript_tool,mcp__claude-in-chrome__browser_batch,mcp__claude-in-chrome__tabs_close_mcp
- select_browser deviceId <your browser deviceId> (your signed-in Chrome). If that fails, list_connected_browsers and pick the one where app.manychat.com/<account> loads signed in.
- Create your own new tab; close it at the end.

## What to check
1. Open https://app.manychat.com/<account>/automations (Automation list). Collect every automation whose status is LIVE / active (skip Stopped, Draft). Always include NEW FOLLOWER - QUIZ FLOW: https://app.manychat.com/<account>/cms/files/<new_follower_flow_id>
2. Open each live automation in VIEW mode (the URL without /edit). The left panel lists "Attached Steps" (live) and "Unattached Steps" (not sent — skip any step named "OLD ·" and all unattached steps).
3. Click each attached step name. For every button shown in the message preview (including every card of a gallery — use the ‹ › arrows; close any Button Info popup with its X before clicking arrows), click the button to open "Button Info". Read the URL from the popup with javascript (document.body.innerText, slice after 'Button Info', match /https?:\/\/\S+/). Note: the javascript tool blocks returning raw query strings, so return booleans and the utm_content value only, e.g.:
   const t=document.body.innerText; const i=t.indexOf('Button Info'); const u=(t.slice(i,i+500).match(/https?:\/\/\S+/)||[''])[0]; ({found:i>=0, https:u.startsWith('https://'), host:u.split('/')[2], src:u.includes('utm_source='), med:u.includes('utm_medium='), camp:u.includes('utm_campaign='), content:(u.split('utm_content=')[1]||'NONE').split('&')[0], doubleQ:(u.match(/\?/g)||[]).length>1, spaces:/\s|%20$/.test(u)})
   Buttons with no URL that open the next step (arrow ›) are fine — record them as "goes to step <name>" and check that step is attached.
4. A link FAILS if any of: not https:// (e.g. "ttps://" dropped h), missing utm_source / utm_medium / utm_campaign / utm_content, more than one "?", stray spaces, empty URL. For new-follower links expect utm_source=instagram, utm_medium=manychat, utm_campaign=<your new follower campaign> and group <your community group link>. Flag two different buttons sharing the same utm_content inside one test as a WARNING (can't tell them apart).
5. For non-Facebook links (your site, landing pages, share links), also run `curl -s -o /dev/null -w "%{http_code}" -L "<url>"` from Bash (build the url from pieces you read with get_page_text or a screenshot zoom if JS hides it) and flag anything not 200. Facebook returns 200 for any URL, so don't curl-check Facebook links; check the group id instead.

## Output
- Write <link_check_dir>/YYYY-MM-DD.md (mkdir -p first): a table Automation | Step | Button | Destination host | utm_content | Result (OK / FAIL + reason / WARNING), then a one-line total "N buttons checked, X failed, Y warnings".
- Also append one line to <link_check_dir>/log.csv: date,time,automations,buttons,failed,warnings.
- No separate message: the Daily ManyChats check reports failures in its page, summary and Slack TLDR.
- Use plain words, no em dashes.