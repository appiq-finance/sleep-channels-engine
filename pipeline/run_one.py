"""Makes and publishes ONE video from a queue file: render -> quality check -> video -> upload.
If the quality check fails, nothing is uploaded.   usage: run_one.py queue/<file>.json"""
import json, os, subprocess, sys, datetime, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "engine"))
from recipes import DYNAMIC   # sounds that swell on purpose (waves, gusts) get a wider jump allowance
CHANNELS = {"stormwood": ("UCasC3K1be1EwfBzD7Sg1S6A", "YOUTUBE_REFRESH_TOKEN_STORMWOOD"),
            "valley": ("UC0GYz8SesCGxNZut0_I_BIg", "YOUTUBE_REFRESH_TOKEN_VALLEY")}


def already_uploaded(yt, chan_id, title):
    """True if this channel already has a video (public, private or scheduled) with exactly this title."""
    req = yt.playlistItems().list(part="snippet", playlistId="UU" + chan_id[2:], maxResults=50)
    while req is not None:
        resp = req.execute(num_retries=3)
        if any(i["snippet"]["title"] == title for i in resp.get("items", [])):
            return True
        req = yt.playlistItems().list_next(req, resp)
    return False


def sh(*a):
    print("+", " ".join(map(str, a)), flush=True); subprocess.run(list(map(str, a)), check=True)


def main():
    qf = sys.argv[1]; job = json.load(open(qf)); name = os.path.splitext(os.path.basename(qf))[0]
    work = os.environ.get("WORK", "/tmp/work"); os.makedirs(work, exist_ok=True)
    audio, video, thumb = f"{work}/{name}.flac", f"{work}/{name}.mp4", f"{work}/{name}.jpg"
    short = bool(job.get("short"))          # Shorts: 45 s vertical teaser that opens with the exact sound of its long video
    secs = int(job["seconds"]) if short else int(job["hours"] * 3600)
    dry = os.environ.get("DRY_RUN") == "1"  # test build: everything except signing in and uploading
    if dry and not short: secs = 600
    if dry and job["publish_at"] == "auto": job["publish_at"] = "2099-01-01T18:00:00Z"
    if dry: job["description"] = __import__("re").sub(r"\{\{LINK:[^}]*\}\}", "https://youtu.be/TEST", job["description"])
    # 0 sign in, confirm the channel, and prove YouTube accepts the title/description (5 s private test, deleted)
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    chan_id, tok = CHANNELS[job["channel"]]
    def connect():
        """fresh sign-in + fresh connection (a connection left idle during the 1-hour render goes stale)."""
        creds = Credentials(None, refresh_token=os.environ[tok], token_uri="https://oauth2.googleapis.com/token",
                            client_id=os.environ["YOUTUBE_CLIENT_ID"], client_secret=os.environ["YOUTUBE_CLIENT_SECRET"])
        return build("youtube", "v3", credentials=creds, cache_discovery=False)
    if os.path.exists(f"{ROOT}/PAUSE_UPLOADS") or os.path.exists(f"{ROOT}/PAUSE_UPLOADS_{job['channel']}"):
        print(f"uploads are paused for {job['channel']} - nothing uploaded"); return
    if not dry: yt = connect()
    if not dry: mine = yt.channels().list(part="id", mine=True).execute()["items"][0]["id"]
    if not dry: assert mine == chan_id, f"wrong channel: {mine}"
    if not dry and not os.path.exists(f"{ROOT}/done/{name}.json") and already_uploaded(yt, chan_id, job["title"]):
        sys.exit("this channel already has a video with exactly this title - not uploaded, give it a new title")
    if not dry and os.path.exists(f"{ROOT}/done/{name}.json"):
        print("already published - skipping (no duplicate upload)"); return
    status = {"selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}
    when = datetime.datetime.fromisoformat(job["publish_at"].replace("Z", "+00:00"))
    if when > datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=20):
        status.update(privacyStatus="private", publishAt=when.strftime("%Y-%m-%dT%H:%M:%SZ"))
    else:
        status["privacyStatus"] = "public"
    body = {"snippet": {"title": job["title"], "description": job["description"], "tags": job.get("tags", []),
                        "categoryId": "10", "defaultLanguage": "en"},
            "status": status}
    if job.get("localizations"):     # translated titles/descriptions (es, de, fr, pt, ja) so other countries' searches find the video
        body["localizations"] = job["localizations"]
        for lang, loc in job["localizations"].items():
            assert 0 < len(loc["title"]) <= 100 and not any(c in loc["title"] + loc["description"] for c in "<>"), f"{lang} text not allowed"
    # metadata check done locally (the old 5-second test upload counted against YouTube's daily upload limit)
    sn = body["snippet"]
    assert 0 < len(sn["title"]) <= 100 and not any(c in sn["title"] for c in "<>"), "title not allowed"
    assert len(sn["description"].encode()) <= 5000 and not any(c in sn["description"] for c in "<>"), "description not allowed"
    assert sum(len(t) + (2 if " " in t else 0) for t in sn["tags"]) + len(sn["tags"]) <= 500, "tags too long"
    # a title that an earlier upload already has (even a hidden one) makes the publisher skip the video: stop loudly instead (29 Dec)
    import glob
    clash = [f for f in glob.glob(f"{ROOT}/done/*.json") if os.path.basename(f) != name + ".json" and json.load(open(f)).get("title") == job["title"]]
    assert not clash, f"title already used by {clash}"
    # the picture in the video must be a clean scene: title cards have wording that a vertical Short cuts off (16 Dec)
    footage = job.get("footage")   # real filmed scene (config/footage.json); used instead of a still picture
    if not footage:
      pic = os.path.basename(job["image"]).rsplit(".", 1)[0]
      assert pic.startswith(("scene_", "vt_scene_")) or pic.endswith("_clean"), \
        f"{job['image']} is not a clean scene picture (wording belongs on the thumbnail only)"
    print("metadata ok", flush=True)
    # 1 image (kept in the repo once fetched)
    img = None if footage else os.path.join(ROOT, job["image"])
    if footage:
        clip = f"{work}/{name}_footage.mp4"
        scenes = footage.split("+")          # "snow+fire" = both filmed scenes, dissolving slowly into each other
        if len(scenes) == 2: sh(sys.executable, f"{ROOT}/tools/footage_mix.py", *scenes, *((14, 16, 2) if short else (120, 120, 8)), clip)
        else: sh(sys.executable, f"{ROOT}/tools/footage.py", footage, clip)   # stops here if unlicensed or the repeat is visible
        for sc in scenes: assert json.load(open(f"{ROOT}/config/footage.json"))[sc]["credit"] in job["description"], "film credit missing"
    elif not os.path.exists(img):
        os.makedirs(os.path.dirname(img), exist_ok=True)
        urllib.request.urlretrieve(job["image_url"], img)
    # 2 sound + 3 Audio Quality Engineer (exit code 1 stops everything here)
    if short:   # render 6 min with the long video's recipe and seed, quality-check it, keep a clean middle stretch
        full = f"{work}/{name}_full.flac"
        assert 30 <= int(job.get("clip_from", 90)) <= 330 - secs, "clip_from must be a clean middle stretch"   # another Short of the same video uses another stretch
        sh(sys.executable, f"{ROOT}/engine/render_long.py", job["recipe"], 360, job["seed"], full, job.get("lufs", -17))
        sh(sys.executable, f"{ROOT}/engine/quality_check_long.py", full, job.get("lufs", -17), 360, 6 if job["recipe"] in DYNAMIC else 3)
        sh("ffmpeg", "-y", "-loglevel", "error", "-ss", int(job.get("clip_from", 90)), "-t", secs, "-i", full,
           "-af", f"afade=t=in:d=1,afade=t=out:st={secs - 2}:d=2", "-c:a", "flac", audio)
    else:
        sh(sys.executable, f"{ROOT}/engine/render_long.py", job["recipe"], secs, job["seed"], audio, job.get("lufs", -17))
        sh(sys.executable, f"{ROOT}/engine/quality_check_long.py", audio, job.get("lufs", -17), secs, 6 if job["recipe"] in DYNAMIC else 3)
    # 4 video (still scene, 1080p) + thumbnail
    if short:   # vertical 1080x1920, slow gentle push-in on the scene (no text, no flashing)
        n = secs * 30
        ov = f"{work}/{name}_app.png"   # app line (approved by Lucinda 10 Dec): fades in for the last ~13 seconds (last third of a Short under 40 s)
        sh(sys.executable, f"{ROOT}/tools/app_overlay.py", ov, "Free app: Sleep Properly", "on Google Play (Android)")
        app = bool(job.get("app_text")); app_s = 13 if secs >= 40 else secs // 3
        cx = float(job.get("crop_x", 0.5))   # which part of the wide picture the vertical frame shows (0 left, 1 right)
        assert 0 <= cx <= 1, "crop_x must be between 0 and 1"
        if footage or job.get("animate"):
            loop = clip if footage else f"{work}/{name}_loop.mp4"
            if not footage: sh(sys.executable, f"{ROOT}/tools/animate.py", img, loop, job["animate"], 20)
            vin = ["-stream_loop", "-1", "-i", loop]
            base = f"[0:v]scale=-2:1920,crop=1080:1920:x=(iw-1080)*{cx},fps=30,format=yuv420p[b];"
        else:
            vin = ["-loop", "1", "-i", img]
            base = (f"[0:v]scale=-2:2400,crop=1350:2400:x=(iw-1350)*{cx},zoompan=z='1+0.08*on/{n}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                    f":d={n}:s=1080x1920:fps=30,format=yuv420p[b];")
        sh("ffmpeg", "-y", "-loglevel", "error", *vin, "-loop", "1", "-i", ov, "-i", audio, "-filter_complex",
           base
           + (f"[1:v]format=rgba,fade=t=in:st={secs - app_s}:d=1.5:alpha=1[o];[b][o]overlay=0:0:shortest=1,format=yuv420p[v]"
              if app else "[b]null[v]"), "-map", "[v]", "-map", "2:a",
           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
           "-t", secs, "-movflags", "+faststart", video)
    else:
        if footage or job.get("animate"):   # seamless loop of the scene, repeated for the full length without re-encoding
            loop = clip if footage else f"{work}/{name}_loop.mp4"
            if not footage: sh(sys.executable, f"{ROOT}/tools/animate.py", img, loop, job["animate"], 20)
            sh("ffmpeg", "-y", "-loglevel", "error", "-stream_loop", "-1", "-i", loop, "-i", audio, "-map", "0:v", "-map", "1:a",
               "-c:v", "copy", "-c:a", "aac", "-b:a", "384k", "-ar", "48000", "-t", secs, "-movflags", "+faststart", video)
        else:
          sh("ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", "1", "-i", img, "-i", audio,
           "-vf", "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,format=yuv420p",
           "-c:v", "libx264", "-preset", "ultrafast", "-tune", "stillimage", "-crf", "20", "-g", "10",
           "-c:a", "aac", "-b:a", "384k", "-ar", "48000", "-t", secs, "-movflags", "+faststart", video)
    if footage and not short:   # thumbnail from a real frame of the same film: [layout, line 1, line 2, small line]
        frame = f"{work}/{name}_frame.png"
        sh("ffmpeg", "-y", "-loglevel", "error", "-ss", 5, "-i", clip, "-frames:v", 1, frame)
        sh(sys.executable, f"{ROOT}/tools/thumb_stormwood.py", frame, f"{work}/{name}_thumb.jpg", *job["thumb_text"])
    cover = clip if footage and short else f"{work}/{name}_thumb.jpg" if footage else os.path.join(ROOT, job.get("thumb", job["image"]))
    sh("ffmpeg", "-y", "-loglevel", "error", "-i", cover, "-frames:v", 1, "-vf",
       "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720", "-q:v", "3", thumb)
    # 5 accuracy check: real length of the finished video must match the title's promise
    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                         "-of", "csv=p=0", video]))
    assert abs(dur - secs) < 5, f"video is {dur}s, expected {secs}s"
    if short:
        assert secs <= 60 and "#Shorts" in job["description"] and "youtu.be/" in job["description"], "short needs #Shorts and a link"
    else:
        assert f"{job['hours']:g} Hour" in job["title"], "title length does not match the video"
    assert len(job["title"]) <= 100
    if dry:
        print("DRY RUN ok - nothing uploaded", video, round(os.path.getsize(video) / 1e6), "MB"); return
    # 6 upload (checked again: another run may have uploaded it while this one was rendering)
    for attempt in range(4):
        try:
            yt = connect(); dup = already_uploaded(yt, chan_id, job["title"]); break
        except Exception as e:
            print("sign-in/check retry", attempt + 1, type(e).__name__, flush=True); time.sleep(15 * (attempt + 1))
    else:
        raise SystemExit("could not reach YouTube after the render - not uploading")
    if dup:
        print("already published by another run - skipping (no duplicate upload)"); return
    req = yt.videos().insert(part="snippet,status" + (",localizations" if "localizations" in body else ""), body=body, notifySubscribers=True,
                             media_body=MediaFileUpload(video, chunksize=64 * 1024 * 1024, resumable=True))
    resp = None
    while resp is None:
        st, resp = req.next_chunk(num_retries=8)
        if st: print(f"uploaded {int(st.progress() * 100)}%", flush=True)
    vid = resp["id"]; print("VIDEO", vid, status)
    try:
        if short: raise RuntimeError("Shorts keep YouTube's own frame as the cover")
        yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(thumb)).execute()
    except Exception as e:
        print("thumbnail not set:", e)
    os.makedirs(f"{ROOT}/done", exist_ok=True)
    json.dump({"video_id": vid, "url": f"https://youtu.be/{vid}", "status": status, "title": job["title"],
               "uploaded": datetime.datetime.now(datetime.timezone.utc).isoformat()},
              open(f"{ROOT}/done/{name}.json", "w"), indent=1)


if __name__ == "__main__":
    main()
