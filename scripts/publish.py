#!/usr/bin/env python3
"""Render (test clip or real Quran video) and upload to YouTube via Data API v3.
Stdlib only. Secrets come from environment (GitHub Actions secrets)."""
import json, os, subprocess, sys, time, urllib.request, urllib.parse, urllib.error
from datetime import datetime, timezone, timedelta

UPLOAD_COST = 1600
DAILY_QUOTA = 10000
DAILY_UPLOAD_CAP = 6          # 6 x 1600 = 9600 of 10000
LEDGER = "state/quota.json"
STATUS = "docs/status.json"

def pacific_now():
    # YouTube quota resets at midnight Pacific. Use a fixed UTC-8 (PST) vs -7 (PDT) approximation.
    utc = datetime.now(timezone.utc)
    y = utc.year
    # DST: second Sunday March 2:00 -> first Sunday Nov 2:00 (local)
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
        return {"day": "", "uploads": 0, "blocked_until_pt_day": ""}

def write_status(ledger, message, ok=None, url=None):
    pt, _ = pacific_now()
    st = {
        "updated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "quota_day_pt": ledger["day"],
        "uploads_today": ledger["uploads"],
        "daily_upload_cap": DAILY_UPLOAD_CAP,
        "uploads_left_today": max(0, DAILY_UPLOAD_CAP - ledger["uploads"]),
        "last_message": message,
        "last_ok": ok,
        "last_video_url": url,
        "note": "Quota resets at midnight Pacific time (about 10:00-11:00 Cairo).",
    }
    os.makedirs("docs", exist_ok=True)
    json.dump(st, open(STATUS, "w"), indent=2, ensure_ascii=False)
    json.dump(ledger, open(LEDGER, "w"), indent=2)
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a") as f:
            f.write(f"### Athar publisher\n\n{message}\n\nUploads today: **{ledger['uploads']}/{DAILY_UPLOAD_CAP}**"
                    + (f"\n\nVideo: {url}" if url else "") + "\n")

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
    sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
    import render_real as rr
    return rr.render(path, os.environ)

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
            pt, _ = pacific_now()
            ledger["uploads"] = DAILY_UPLOAD_CAP
            ledger["blocked_until_pt_day"] = ledger["day"]
            die(ledger, "YouTube says the daily upload quota is used up. Nothing was uploaded. It resets at midnight Pacific (about 10:00-11:00 Cairo). Try again after that.")
        if "uploadLimitExceeded" in err:
            die(ledger, "YouTube's per-channel upload limit was hit. Verify the channel phone number in YouTube Studio or wait 24h.")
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

def main():
    mode = os.environ.get("MODE", "test")
    privacy = os.environ.get("PRIVACY", "unlisted")
    ledger = load_ledger()
    pt, _ = pacific_now()
    today = pt.strftime("%Y-%m-%d")
    if ledger.get("day") != today:
        ledger = {"day": today, "uploads": 0, "blocked_until_pt_day": ""}
    if ledger["uploads"] >= DAILY_UPLOAD_CAP:
        die(ledger, f"Daily cap reached: {ledger['uploads']}/{DAILY_UPLOAD_CAP} uploads today. "
                    "YouTube allows about 6 uploads a day on the free API quota. Nothing was uploaded. "
                    "The count resets at midnight Pacific (about 10:00-11:00 Cairo).")
    out = "/tmp/out.mp4"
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
    url = "https://www.youtube.com/watch?v=" + res["id"]
    stt = res.get("status", {})
    print("UPLOADED", url, "privacy:", stt.get("privacyStatus"))
    write_status(ledger, f"Uploaded ({stt.get('privacyStatus')}): {title}", ok=True, url=url)

if __name__ == "__main__":
    main()
