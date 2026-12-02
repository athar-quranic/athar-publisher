# athar-publisher

Personal auto-publisher for the Athar YouTube channel (one user, one channel). Run the "Publish to Athar channel" workflow from the Actions tab. Secrets: YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN (Actions secrets, never committed).

Quota facts (Google docs, Nov 2, 2026 revision): videos.insert costs 1 unit from its own bucket of 100 calls/day; unverified API projects are no longer restricted to private uploads. The tool's 6/day cap is a voluntary local limit. Visibility is always set explicitly; the script fails closed if unset, and confirms the real visibility after upload before calling a video published.

## Modes

- `test` — renders a 5-second placeholder clip and uploads it. Used to prove the publish path.
- `real` — renders the Quran video from `reciter` / `surah` / `from_ayah` / `to_ayah` and uploads it. Defaults: maher, 67, 1-3.

Nothing publishes without someone running the workflow. There is no scheduler and no trigger on a timer.

## How a real video is made (`scripts/render_real.py`)

Zero cost, no API keys, no accounts beyond the channel's own sign-in.

| Piece | Source |
| --- | --- |
| Ayah text | api.alquran.cloud, edition `quran-uthmani` (Uthmani script) |
| Recitation | everyayah.com per-ayah mp3, King Fahd Complex recordings |
| Font | Noto Naskh Arabic (SIL OFL), vendored in `assets/fonts/` |
| Background | generated locally (`make_still`): sky gradient, glow, horizon, grain, vignette |

Layout matches the channel: 1080x1920, surah name at the top, basmala, the ayahs with ornate ayah markers `﴿١﴾`, and the current ayah as a caption at the bottom right. Backgrounds crossfade every few seconds with a slow zoom.

Reciters live in `RECITERS` in `render_real.py`. Only reciters whose recordings may be reused on this channel belong there.

To use your own photographs instead of the generated backgrounds, drop `.jpg`/`.png` files into `assets/stills/` and they are used automatically.

Run it locally without uploading:

```
python3 scripts/render_real.py --surah 67 --from-ayah 1 --to-ayah 3 --out out.mp4
```

Known limits: the bottom caption is per ayah, not word by word. Rendering takes a couple of minutes per clip on a GitHub runner.
