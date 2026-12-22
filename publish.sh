#!/bin/sh
# Checks every page, rebuilds, publishes to GitHub Pages and tells search engines (IndexNow).
#   ./publish.sh "what changed"
set -e
cd "$(dirname "$0")"
PY=.venv/bin/python
# One publish at a time: several scheduled runs share this folder, and two builds or commits at once would mix their work.
LOCK="$HOME/Products/_work/payroll-switch/publish.lock"; n=0
while ! mkdir "$LOCK" 2>/dev/null; do
  if [ -n "$(find "$LOCK" -maxdepth 0 -mmin +20 2>/dev/null)" ]; then rmdir "$LOCK" 2>/dev/null || true; continue; fi
  n=$((n+1)); if [ $n -gt 80 ]; then echo "Another publish has held the line for 20 minutes; not publishing. Run ./publish.sh again."; exit 1; fi
  [ $n -eq 1 ] && echo "Another run is publishing; waiting my turn."
  /bin/sleep 15
done
trap 'rmdir "$LOCK" 2>/dev/null' EXIT INT TERM
git pull -q --rebase --autostash origin main 2>/dev/null || echo "Could not pull first; continuing."
$PY snapshot.py
$PY check.py
$PY cards.py || echo "cards.py: a card was not drawn; that page keeps the general picture."
$PY build.py
$PY check.py --built
# Boardroom 12-09: lastmod churn guard. If more than 15% of the sitemap's pages got a new lastmod in one publish, stop
# (a template change moving every date tells crawlers nothing true). Re-run with KEEP_LASTMOD=1 for a template-only
# deploy (FRESH=slug,slug names the pages whose own words did change; they alone get today's date), or ALLOW_CHURN=1
# when the words of that many pages really changed.
if [ "${ALLOW_CHURN:-0}" != 1 ]; then
  ch=$(grep -c . changed-urls.txt 2>/dev/null || true); ch=${ch:-0}; tot=$(grep -c '<loc>' docs/sitemap.xml || true); tot=${tot:-0}
  if [ "$tot" -gt 0 ] && [ $((ch * 100 / tot)) -gt 15 ]; then
    echo "STOP: $ch of $tot pages would get a new lastmod (>15%). Use KEEP_LASTMOD=1 (template change) or ALLOW_CHURN=1 (real word changes)."; exit 1
  fi
fi
git add -A
git commit -q -m "${1:-Update site}" || echo "Nothing new to commit."
git push -q origin main
./private-sync.sh "${1:-Update site}" || true
# Wait for GitHub's deploy; ask again if it fails (seen on a sister site).
R=$($PY -c "import json;print(json.load(open('site.json'))['repo'])"); sha=$(git rev-parse HEAD); tries=0; i=0; live=no
while [ $i -lt 40 ]; do
  st=$(gh run list -R $R -w pages-build-deployment -L 1 --json headSha,status,conclusion -q '.[0].headSha+" "+.[0].status+" "+.[0].conclusion' 2>/dev/null || true)
  case "$st" in
    "$sha completed success") live=yes; break;;
    *"completed failure"|*"completed cancelled")
      [ $tries -ge 6 ] && break
      tries=$((tries+1)); gh api -X POST repos/$R/pages/builds >/dev/null 2>&1 || true;;
  esac
  /bin/sleep 15; i=$((i+1))
done
if [ $live = yes ]; then echo "Published and live."; else echo "PUSHED BUT NOT LIVE: GitHub's deploy did not succeed ($st). Run ./publish.sh again later."; exit 0; fi
# Tell search engines only once the pages answer (a ping before the deploy can hand a crawler a 404).
$PY - <<'PY'
import json, os, time, urllib.request
cfg = json.load(open("site.json"))
site = f"https://{cfg['host']}{cfg['base']}"
urls = [l.strip() for l in open("changed-urls.txt")] if os.path.exists("changed-urls.txt") else []
urls = [u for u in urls if u]
# One ping per page per 6 hours (indexnow.org FAQ: "Avoid submitting the same URL many times a day"; on 12-07 the
# site sent about 300 pings for 128 pages, up to 12 for one page). A page changed again inside its 6 hours waits in
# owner/indexnow-sent.json and goes with the first publish after its window, so no change is lost.
STATE, GAP = "owner/indexnow-sent.json", 6 * 3600
try:
    st = json.load(open(STATE))
except (OSError, ValueError):
    st = {}
sent, waiting, now = st.get("sent", {}), set(st.get("waiting", [])) | set(urls), time.time()
urls = sorted(u for u in waiting if now - sent.get(u, 0) >= GAP)
held = sorted(waiting - set(urls))
if held:
    print(f"IndexNow: {len(held)} pages pinged under 6 hours ago wait for the next publish.")
def save(ok):
    if ok:
        sent.update({u: now for u in urls})
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    json.dump({"sent": sent, "waiting": held if ok else sorted(waiting)}, open(STATE, "w"), indent=0, sort_keys=True)
if not urls:
    save(True)
    print("No page due; search engines not notified.")
    raise SystemExit
body = json.dumps({"host": cfg["host"], "key": cfg["indexnow_key"],
                   "keyLocation": f"{site}{cfg['indexnow_key']}.txt", "urlList": urls}).encode()
req = urllib.request.Request("https://api.indexnow.org/indexnow", data=body,
                             headers={"Content-Type": "application/json; charset=utf-8"})
try:
    print("Search engines notified (IndexNow):", urllib.request.urlopen(req, timeout=30).status, f"({len(urls)} pages)")
    save(True)
except Exception as e:
    print("IndexNow ping failed:", e)
    save(False)
PY

# Brave (the search behind Claude) takes pages only by hand, so publishing does it: the new pages and the ones whose
# title or description changed since Brave last got them, 8 at most, in the background, 100 s apart, through the line.
B=$(python3 owner/tools/weak_spots.py brave-pending --max 8 2>/dev/null || true)
# owner/BRAVE_HOLD (its first line says why) keeps every page back and counts none: Brave reads only so many hand-ins a day from one computer.
if [ -f owner/BRAVE_HOLD ]; then echo "Brave: on hold ($(head -1 owner/BRAVE_HOLD))"; B=""; fi
# Boardroom 12-09: Brave gets 20 pages a day at most, and one page at most once in 7 days (owner/brave-cap.json).
B=$(echo "$B" | python3 -c '
import sys, json, time, datetime
p = "owner/brave-cap.json"
try: st = json.load(open(p))
except Exception: st = {}
today = datetime.date.today().isoformat(); now = time.time()
sent = st.get("sent", {}); n = st.get("count", 0) if st.get("day") == today else 0
out = []
for u in (l.strip() for l in sys.stdin if l.strip()):
    if n >= 20: break
    if now - sent.get(u, 0) < 7 * 86400: continue
    out.append(u); sent[u] = now; n += 1
json.dump({"day": today, "count": n, "sent": sent}, open(p, "w"), indent=0, sort_keys=True)
print("\n".join(out))')
if [ -n "$B" ]; then
  nohup sh owner/tools/brave_submit_run.sh $B >> "$HOME/Products/_work/payroll-switch/brave-queue.out" 2>&1 &
  echo "Brave: $(echo "$B" | wc -l | tr -d ' ') pages queued in the background (owner/brave-submit.log)."
fi

# Hugging Face dataset copy: pushes docs/data only when it changed.
# Its result (ok or the error) goes to ~/Products/_work/payroll-switch/hf/status.json; weak_spots.py opens auto-hf-push on a failure.
.venv/bin/python owner/tools/hf_push.py --quiet
