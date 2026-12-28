"""Creates the channel playlists in config/playlists.json (if missing) and adds every published long video that matches.
Shorts are never added. Safe to run again: nothing is duplicated. Result saved to checks/playlists.json."""
import json, glob, os, re, datetime, time
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

cfg = json.load(open("config/playlists.json")); out = {"checked_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}
for ch, lists in cfg.items():
    if not lists: continue
    done = []
    for f in sorted(glob.glob(f"done/*-{ch}-*.json")):
        name = os.path.basename(f)[:-5]
        if "-short-" in name: continue
        if ch == "valley" and name < "2026-12": continue   # the five November uploads no longer exist on YouTube
        m = re.search(r"youtu\.be/([\w-]{11})", json.load(open(f)).get("url", ""))
        if m: done.append((name, m.group(1)))
    cr = Credentials(None, refresh_token=os.environ["T_" + ch], token_uri="https://oauth2.googleapis.com/token",
                     client_id=os.environ["CID"], client_secret=os.environ["CSEC"])
    yt = build("youtube", "v3", credentials=cr, cache_discovery=False)
    have = {}
    req = yt.playlists().list(part="snippet", mine=True, maxResults=50)
    while req is not None:
        r = req.execute(); have.update({p["snippet"]["title"]: p["id"] for p in r.get("items", [])})
        req = yt.playlists().list_next(req, r)
    out[ch] = []
    for pl in lists:
        pid = have.get(pl["title"]); new = not pid
        if new:
            pid = yt.playlists().insert(part="snippet,status", body={
                "snippet": {"title": pl["title"], "description": pl["description"], "defaultLanguage": "en"},
                "status": {"privacyStatus": "public"}}).execute()["id"]
            time.sleep(20)   # a brand-new playlist takes a moment to become usable
        inside, req = [], (None if new else yt.playlistItems().list(part="contentDetails", playlistId=pid, maxResults=50))
        while req is not None:
            r = req.execute(); inside += [i["contentDetails"]["videoId"] for i in r.get("items", [])]
            req = yt.playlistItems().list_next(req, r)
        want = [v for n, v in done if "*" in pl["match"] or any(k in n for k in pl["match"])]
        added = []
        for v in want:
            if v in inside: continue
            body = {"snippet": {"playlistId": pid, "resourceId": {"kind": "youtube#video", "videoId": v}}}
            if pl.get("newest_first"): body["snippet"]["position"] = 0
            for k in range(5):
                try: yt.playlistItems().insert(part="snippet", body=body).execute(); break
                except Exception as e:
                    if k == 4 or "404" not in str(e): raise
                    time.sleep(15)
            added.append(v)
        out[ch].append({"title": pl["title"], "id": pid, "url": f"https://www.youtube.com/playlist?list={pid}",
                        "videos": len(set(inside) | set(added)), "added_now": added})
json.dump(out, open("checks/playlists.json", "w"), indent=1); print(json.dumps(out, indent=1))
