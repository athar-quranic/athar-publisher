# athar-publisher

Personal auto-publisher for the Athar YouTube channel (one user, one channel). Run the "Publish to Athar channel" workflow from the Actions tab. Secrets: YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN (Actions secrets, never committed).

Quota facts (Google docs, Nov 2, 2026 revision): videos.insert costs 1 unit from its own bucket of 100 calls/day; unverified API projects are no longer restricted to private uploads. The tool's 6/day cap is a voluntary local limit. Visibility is always set explicitly; the script fails closed if unset, and confirms the real visibility after upload before calling a video published.

## Modes

- `test` — renders a 5-second placeholder clip and uploads it. Used to prove the publish path.
- `render` — renders the video in the channel's current look and stops. No token, no upload, no ledger entry. This is how the renderer is proved on the runner.
- `real` — renders in the current look from `reciter` / `surah` / `from_ayah` / `to_ayah` / `looks` and uploads it. Defaults: maher, 67, 1-3, night,mount,forest.
- `publish` — sets the visibility of an existing `video_id` and confirms what YouTube actually shows.

Nothing publishes without someone running the workflow. There is no scheduler and no trigger on a timer.

## Before any test render or test upload

A test must not collide with the channel's plan, so check two things and pick a range outside both:

- what is already published: `https://www.youtube.com/feeds/videos.xml?channel_id=UCk4WTAPkh4qrQJl-swWunNg` (the 15 newest) or the Shorts tab in Studio;
- what is queued: the schedule line in `/memory/workstreams/active/faceless-content-channel.md`, which lists the ranges reserved for the coming mornings.

The chrome is surah-specific (the gold title on `mulk-chrome-1080x1920.png` says سورة الملك), so a test has to be a Mulk range, and those fill up fast. As of 8 Dec 2026: 1-15 published, 16-23 queued for morning slots, so 24-30 is the only free range. A private test upload made on 8 Dec used 16-18, which was queued; that video stays private and must not be published.

## How a video is made (`scripts/render_athar.py`)

This is a port of the channel's own render kit: the look comes from the kit's code and assets, not from a reimplementation. `scripts/render_real.py` is superseded and imported by nothing.

| Piece | Source |
| --- | --- |
| Ayah text | api.alquran.cloud, edition `quran-uthmani` |
| Recitation | everyayah.com per-ayah mp3, King Fahd Complex recordings |
| Typeface | Amiri Quran at 82 px (Amiri, SIL OFL), vendored in `assets/athar-kit/fonts/` |
| Chrome | `assets/athar-kit/chrome/mulk-chrome-1080x1920.png`: gold surah title, rule, basmala, medallion, heart, credit line |
| Backgrounds | Pexels stock clips by id (`assets/athar-kit/LICENCES.md`), fetched at render time and cropped to 1080x1920 |

Layout: 1080x1920 at 24 fps, one ayah on screen at a time in Amiri Quran, block centred at y 1245, rosette at the left of the last line, backgrounds crossfaded 0.8 s at ayah boundaries. `LOOK_IDS` holds the rotation by look (night, forest, mount, sea, rain, sky, desert); the four ids that do not resolve by URL pattern are left out on purpose, and an id that fails to fetch stops the run with its name.

Requirements: ffmpeg, `python3-gi`, `gir1.2-pango-1.0`, `libpango-1.0-0`, `python3-gi-cairo`, `python3-cairo`, Pillow, fontconfig. The workflow installs whatever is missing and then proves that Pango can build a layout. If Pango or the cairo bridge is unavailable the run fails loudly; it never falls back to an older template.

Render locally without uploading:

```
MODE=render SURAH=67 FROM_AYAH=10 TO_AYAH=12 LOOKS=night,mount,forest \
  RENDER_OUT=/tmp/out.mp4 python3 scripts/publish.py
```

or straight from the renderer:

```
python3 scripts/render_athar.py --surah 67 --ayahs 10,11,12 --looks night,mount,forest --out out.mp4
```

Known limits: text changes once per ayah, not word by word. A 20-second clip takes about a minute on one core and a few minutes on a runner.
