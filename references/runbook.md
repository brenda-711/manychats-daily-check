# Runbook

Page: config page_url, republished every run.

ManyChat is READ-ONLY here: never click Edit, Update, Publish, Stop, never type into ManyChat, never sign in.

## 1. Read ManyChat in Chrome (Claude in Chrome)
- select_browser deviceId <your browser deviceId> (if that fails: list_connected_browsers, pick the one signed in to app.manychat.com).
- New tab: https://app.manychat.com/<account>/cms . If it shows a sign-in page: write a read with "signed_in": false and the
  previous read's flows/newfollower copied, then go to step 2 (the page will say ManyChat is signed out).
- Automations list: run in javascript_tool (do not return location.href or long page text, the tool blocks it):
    await new Promise(r=>setTimeout(r,4000));
    for(let i=0;i<6;i++){window.scrollTo(0,document.body.scrollHeight);document.querySelectorAll('*').forEach(e=>{if(e.scrollHeight>e.clientHeight+50)e.scrollTop=e.scrollHeight});await new Promise(r=>setTimeout(r,1200));const b=[...document.querySelectorAll('button')].find(b=>/load more/i.test(b.innerText));if(b){b.click();await new Promise(r=>setTimeout(r,2000))}}
    const t=(document.querySelector('main')||document.body).innerText.replace(/Live status: Currently active or broadcasting in real time\./g,'').replace(/\n+/g,'|');
    const re=/(LIVE|DRAFT|STOPPED|PAUSED)\|([^|]+)\|([\d,]+|n\/a)\|([\d.]+%|n\/a)\|([^|]+ago|[^|]+)\|(?:User\|comments\|on\|(any|specific)\|Post\|or\|Reel\|and\|comment\|contains\|([^|]+)\|([\d,]+|n\/a)\|([\d.]+%|n\/a))?/g;
    const rows=[];let m;while((m=re.exec(t))){if(m[1]==='LIVE')rows.push(JSON.stringify([m[1],m[2].trim(),+m[3].replace(/,/g,'')||0,m[4]==='n/a'?null:parseFloat(m[4]),m[6]||'',(m[7]||'').trim().toLowerCase()]))}
    window.__mc=rows; rows.length
  then read it in pieces so names are never cut: window.__mc.slice(0,12).join('\n') , then .slice(12,24) , .slice(24) ...
  Scope: "NEW FOLLOWER - QUIZ FLOW" -> "follow". Flows with an empty scope but a keyword in the name, e.g. "(lamp)" -> "specific" + that keyword.
- New follower flow: open https://app.manychat.com/<account>/cms/files/<new_follower_flow_id> (view mode). Screenshot.
  The randomizer shows the split; each message step on the right shows its name. Click each attached message step, wait 2.5 s, then:
    const s=document.body.innerText.replace(/\n+/g,' | '); const i=s.indexOf('reached this step'); s.slice(Math.max(0,i-60), i+330).replace(/https?:\S+/g,'[url]')
  Use the UNIQUE column: Sent, Opened, Clicks (strip the thin spaces in "9 622"). Take a fresh screenshot before each click (the side panel moves the canvas).
  As of 2026-12-14: split B2 50 / W50 B 25 / W50 C 25; steps "B2 one step C copy" (SEE THE COMMUNITY), "W50 B show me" (SHOW ME),
  "W50 C before-after card" (REDESIGN MY ROOM). If the steps changed, use the new names/keys (the page then says the test changed).
- Community A/B/C test: open https://app.manychat.com/<account>/cms/files/<ab_test_flow_id> (view mode), screenshot, then click
  each message step's header and read it with the same snippet (UNIQUE column). The step name in the panel tells you which one you hit;
  if a banner pushes the canvas down, take a fresh screenshot first. Steps (as of 2026-12-14):
    A: "Send Message" (welcome, button join the community -> group)
    B: "Send Message #1" (send my invite) -> "Send Message #2" (ACCEPT INVITE -> group) -> "Send Message #3" (23h follow-up -> group)
    C: "Send Message #4" (request an invite) -> "Send Message #5" (ACCEPT INVITE -> group) -> "Send Message #6" (23h follow-up -> group)
  Save as "community": {"since": "Dec 9", "arms": [
    {"key":"A","name":"Welcome only","button":"join the community","sent","opened","first_tap"(=clicks),"invite_sent":null,"accept":null,"followup_sent":0,"followup_tap":0},
    {"key":"B","name":"Send my invite",...,"sent"/"opened"/"first_tap" from #1,"invite_sent"=#2 sent,"accept"=#2 clicks,"followup_sent"/"followup_tap" from #3},
    {"key":"C","name":"Request an invite", same from #4/#5/#6}]}
  If the flow's steps or split (33/33/34) changed, keep the old shape and add a note in your final message instead of guessing.
- Close your tab.
- Save <data_dir>/reads/read_<YYYY-MM-DD>_<HHMM>.json (never overwrite) in the shape of examples/read.example.json:
  {"read_at": ISO with -05:00, "signed_in": true, "flows": [[status,name,runs,ctr,scope,keyword],...],
   "newfollower": {"split": "...", "steps": [{"key","name","button","sent","opened","clicks"}]}}
  Keep a step's "key" the same day to day (B2, W50B, W50C) so the 24h numbers work.

## 2. Build + publish
- python3 scripts/build.py   (runs the Instagram comment scan itself, about 1-3 min; reads the latest report in link_check_dir if set)
- republish the page (e.g. Claude artifact publish_files with your slug, base_version from get_artifact, files [index.html -> <data_dir>/index.html]).

## What counts as broken (build.py)
red: ManyChat API not connected · broken link in the 9am link check · any-post keyword flow with 3+ keyword comments and 0 new DMs ·
new follower sent 0 DMs since the last check · a welcome step with 100+ sends and 0 taps · keyword comments missed with reply rate under 80%.
yellow: some keyword comments missed (listed with links to reply by hand) · flow no longer live · test split changed · Meta token or
link check missing · ManyChat signed out in Chrome. Keywords in config not_triggers are never counted.
