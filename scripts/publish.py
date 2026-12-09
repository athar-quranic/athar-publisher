#!/usr/bin/env python3
"""Render (test clip or real Quran video) and upload to YouTube via Data API v3.
Stdlib only. Secrets come from environment (GitHub Actions secrets).

Quota facts (Google docs, revision of Nov 2, 2026):
- videos.insert costs 1 unit per call from its own default bucket of 100 calls/day.
- The old 1,600-units-of-10,000 rule no longer applies.
- Unverified API projects are NOT restricted to private uploads (restriction removed
  Nov 2, 2026). A video counts as published only once its URL and its actual
  visibility are confirmed after upload.
- The channel itself has a separate daily upload limit (new channels: roughly 10/day).
"""
import json, os, subprocess, sys, time, urllib.request, urllib.parse, urllib.error
from datetime import datetime, timezone, timedelta

INSERT_DAILY_BUCKET = 100   # videos.insert calls per day per project, 1 unit each
DAILY_UPLOAD_CAP = 6        # our own voluntary local limit, not YouTube's API quota
LEDGER = "state/quota.json"
STATUS = "docs/status.json"

def pacific_now():
    # YouTube quota resets at midnight Pacific. PST/PDT approximation.
    utc = datetime.now(timezone.utc)
    y = utc.year
    def nth_sunday(year, month, n):
        d = datetime(year, month, 1, tzinfo=timezone.utc)
        d += timedelta(days=(6 - d.weekday()) % 7)
        return d + timedelta(weeks=n - 1)
    start = nth_sunday(y, 3, 2).replace(hour=10)   # 2:00 PST = 10:00 UTC
    end = nth_sunday(y, 11, 1).replace(hour=9)     # 2:00 PDT = 09:00 UTC
    off = -7 if start <= utc < end else -8
    return utc + timedelta(hours=off), off

def load_ledger():
    os.makedirs("state", exist_ok=True)
    try:
        return json.load(open(LEDGER))
    except Exception:
        return {"day": "", "uploads": 0}

def write_status(ledger, message, ok=None, url=None, visibility=None):
    st = {
        "updated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "quota_day_pt": ledger["day"],
        "uploads_today": ledger["uploads"],
        "daily_upload_cap": DAILY_UPLOAD_CAP,
        "cap_is_local_voluntary": True,
        "api_insert_bucket_per_day": INSERT_DAILY_BUCKET,
        "uploads_left_today": max(0, DAILY_UPLOAD_CAP - ledger["uploads"]),
        "last_message": message,
        "last_ok": ok,
        "last_video_url": url,
        "last_visibility_confirmed": visibility,
        "note": "The 6/day limit is our own voluntary local limit, not YouTube's API quota. "
                "The API allows 100 uploads/day per project. The channel also has its own daily upload cap. "
                "Counts reset at midnight Pacific time (about 10:00-11:00 Cairo).",
    }
    os.makedirs("docs", exist_ok=True)
    json.dump(st, open(STATUS, "w"), indent=2, ensure_ascii=False)
    json.dump(ledger, open(LEDGER, "w"), indent=2)
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a") as f:
            f.write(f"### Athar publisher\n\n{message}\n\nUploads today: **{ledger['uploads']}/{DAILY_UPLOAD_CAP}** (local limit)"
                    + (f"\n\nVideo: {url}" if url else "")
                    + (f"\n\nConfirmed visibility: {visibility}" if visibility else "") + "\n")

def die(ledger, msg):
    print("ERROR:", msg, file=sys.stderr)
    write_status(ledger, "FAILED: " + msg, ok=False)
    sys.exit(1)

def http(req, data=None, timeout=300):
    try:
        with urllib.request.urlopen(req, data, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()

def access_token(ledger):
    body = urllib.parse.urlencode({
        "client_id": os.environ["YT_CLIENT_ID"],
        "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"],
        "grant_type": "refresh_token"}).encode()
    s, _, b = http(urllib.request.Request("https://oauth2.googleapis.com/token", body), None)
    j = json.loads(b or b"{}")
    if s != 200:
        if j.get("error") == "invalid_grant":
            die(ledger, "Google sign-in expired or was revoked (invalid_grant). Dyaa must redo the one-time sign-in to mint a new refresh token.")
        die(ledger, f"token refresh failed: HTTP {s} {j.get('error')}")
    return j["access_token"]

def render_test(path):
    subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error",
        "-f", "lavfi", "-i", "color=c=0x14532d:s=1080x1920:d=5:r=30",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=5",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", path])

def render_real(path):
    """The channel's current look, ported from the render kit. No fallback: if this
    renderer cannot start, the run fails instead of quietly producing the old template."""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
    import render_athar as ra
    return ra.render_from_env(path, os.environ)

def upload(token, path, title, desc, privacy, ledger):
    meta = {"snippet": {"title": title[:100], "description": desc, "categoryId": "22"},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}
    size = os.path.getsize(path)
    req = urllib.request.Request(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        json.dumps(meta).encode(), method="POST",
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json; charset=UTF-8",
                 "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "video/mp4"})
    s, h, b = http(req)
    if s != 200:
        err = b.decode("utf8", "replace")
        if "quotaExceeded" in err or "dailyLimitExceeded" in err:
            die(ledger, "YouTube's API bucket for uploads is used up (100 uploads/day per project). "
                        "Nothing was uploaded. It resets at midnight Pacific (about 10:00-11:00 Cairo). Try again after that.")
        if "uploadLimitExceeded" in err:
            die(ledger, "The channel's own daily upload limit was hit (this is a per-channel cap, separate from the API). "
                        "Manual uploads count toward it too. Wait for the rolling 24-hour window to free a slot, "
                        "and check the channel's feature eligibility in YouTube Studio.")
        die(ledger, f"upload init failed: HTTP {s} {err[:300]}")
    loc = {k.lower(): v for k, v in h.items()}["location"]
    with open(path, "rb") as f:
        data = f.read()
    req = urllib.request.Request(loc, data, method="PUT",
        headers={"Content-Type": "video/mp4", "Content-Length": str(size)})
    s, _, b = http(req, None, timeout=1200)
    if s not in (200, 201):
        die(ledger, f"upload failed: HTTP {s} {b.decode('utf8','replace')[:300]}")
    return json.loads(b)

def confirm_visibility(token, vid, ledger, tries=6, wait=5):
    # A video counts as published only when its actual post-upload visibility is confirmed.
    # A freshly uploaded video is often not listed yet, so retry instead of assuming the request stuck.
    url = "https://www.googleapis.com/youtube/v3/videos?part=status&id=" + vid
    for attempt in range(tries):
        s, _, b = http(urllib.request.Request(url, headers={"Authorization": "Bearer " + token}))
        if s == 200:
            items = (json.loads(b or b"{}").get("items") or [])
            if items:
                return items[0].get("status", {}).get("privacyStatus")
        if s == 403:
            body = (b or b"").decode("utf8", "replace").lower()
            if "insufficient" in body or "scope" in body:
                print("NOTE: this sign-in cannot read video status (insufficient authentication scopes), "
                      "so the API cannot confirm the visibility. Check it from the public side: "
                      "oEmbed returning 403 means private, or look at the video in Studio.")
                return None
        if attempt < tries - 1:
            time.sleep(wait)
    return None

def publish_existing(token, vid, privacy, ledger):
    """Set the visibility of a video that is already on the channel (no re-upload, no new video)."""
    url = "https://www.googleapis.com/youtube/v3/videos?part=status&id=" + vid
    s, _, b = http(urllib.request.Request(url, headers={"Authorization": "Bearer " + token}))
    if s != 200:
        die(ledger, f"could not read video {vid}: HTTP {s} {b.decode('utf8','replace')[:200]}")
    items = json.loads(b or b"{}").get("items") or []
    if not items:
        die(ledger, f"video {vid} was not found on this channel")
    status = dict(items[0].get("status", {}))
    status["privacyStatus"] = privacy
    keep = {k: status[k] for k in ("privacyStatus", "embeddable", "license", "publicStatsViewable",
                                   "selfDeclaredMadeForKids", "madeForKids") if k in status}
    body = json.dumps({"id": vid, "status": keep}).encode()
    req = urllib.request.Request("https://www.googleapis.com/youtube/v3/videos?part=status", body, method="PUT",
                                 headers={"Authorization": "Bearer " + token,
                                          "Content-Type": "application/json"})
    s2, _, b2 = http(req)
    if s2 not in (200, 204):
        die(ledger, f"could not set visibility: HTTP {s2} {b2.decode('utf8','replace')[:200]}")
    return keep


def main():
    mode = os.environ.get("MODE", "test")
    privacy = os.environ.get("PRIVACY", "").strip().lower()
    ledger = load_ledger()
    pt, _ = pacific_now()
    today = pt.strftime("%Y-%m-%d")
    if ledger.get("day") != today:
        ledger = {"day": today, "uploads": 0}
    # Render only: produce the video in the channel's current look and stop. No token,
    # no upload, no ledger entry. This is how the renderer is proved on the runner.
    if mode == "render":
        out = os.environ.get("RENDER_OUT") or "/tmp/athar-render.mp4"
        title, desc = render_real(out)
        import subprocess as _sp
        secs = _sp.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                 "-of", "csv=p=0", out]).decode().strip()
        print("RENDERED", out, "seconds", secs)
        print(title)
        write_status(ledger, f"Rendered only, nothing uploaded: {title}", ok=True)
        return
    # Fail closed on visibility: never default to public.
    if privacy not in ("unlisted", "private", "public"):
        die(ledger, "Visibility is unset or invalid. Refusing to upload, because an omitted visibility would default to public. "
                    "Set the privacy input explicitly (unlisted or private for tests).")
    if mode == "test" and privacy == "public":
        die(ledger, "Test uploads must be unlisted or private. Refusing a public test upload.")
    if mode == "publish":
        vid = (os.environ.get("VIDEO_ID") or "").strip()
        if not vid:
            die(ledger, "publish mode needs a video id.")
        token = access_token(ledger)
        publish_existing(token, vid, privacy, ledger)
        actual = confirm_visibility(token, vid, ledger)
        url = "https://www.youtube.com/watch?v=" + vid
        print("PUBLISHED", url, "requested:", privacy, "confirmed:", actual)
        if actual is None:
            write_status(ledger, f"Set {vid} to {privacy}; YouTube has not confirmed it yet, check it.",
                         ok=True, url=url, visibility=None)
        elif actual != privacy:
            write_status(ledger, f"Set {vid} to {privacy} but YouTube shows {actual}.", ok=True, url=url, visibility=actual)
        else:
            write_status(ledger, f"Published ({actual}): {vid}", ok=True, url=url, visibility=actual)
        return
    if ledger["uploads"] >= DAILY_UPLOAD_CAP:
        die(ledger, f"Local daily limit reached: {ledger['uploads']}/{DAILY_UPLOAD_CAP} uploads today. "
                    "This 6/day cap is our own voluntary limit, not YouTube's API quota (100 uploads/day). "
                    "Nothing was uploaded. The count resets at midnight Pacific (about 10:00-11:00 Cairo).")
    out = os.environ.get("RENDER_OUT") or "/tmp/out.mp4"
    if mode == "test":
        render_test(out)
        title = os.environ.get("TITLE") or "Test clip (delete me)"
        desc = "Throwaway plumbing test."
    else:
        title, desc = render_real(out)
        title = os.environ.get("TITLE") or title
    token = access_token(ledger)
    res = upload(token, out, title, desc, privacy, ledger)
    ledger["uploads"] += 1
    vid = res["id"]
    # Persist the count straight away: if a later step crashes, the daily cap still has
    # to reflect the upload that really happened.
    json.dump(ledger, open(LEDGER, "w"), indent=2)
    write_status(ledger, f"Uploaded: {title}. Requested {privacy}; confirming the visibility.",
                 ok=True, url="https://www.youtube.com/watch?v=" + vid)
    url = "https://www.youtube.com/watch?v=" + vid
    actual = confirm_visibility(token, vid, ledger)
    print("UPLOADED", url, "requested:", privacy, "confirmed:", actual)
    if actual is None:
        write_status(ledger, f"Uploaded: {title}. Requested {privacy}; YouTube has not confirmed the visibility yet, so check it in Studio.",
                     ok=True, url=url, visibility=None)
    elif actual != privacy:
        write_status(ledger, f"Uploaded: {title}. NOTE: requested {privacy} but YouTube shows {actual}.", ok=True, url=url, visibility=actual)
    else:
        write_status(ledger, f"Uploaded ({actual}): {title}", ok=True, url=url, visibility=actual)

if __name__ == "__main__":
    main()
