# Licences and clip manifest — أثر render kit

## Background clips

All 17 clips are Pexels stock footage. Licence: https://www.pexels.com/license/ — free for commercial use, no attribution required, modification allowed.

Every clip was downloaded as MP4 and normalised by `norm.sh` in the original build to **1920x1080, 30 fps, no audio** (scale to fill, crop, `setsar=1`, libx264 crf 12). The originals vary in resolution and frame rate; the normalised copy is what the renderer consumes.

| Look | Kit file | Pexels video id | Normalised | fps | Original download |
|---|---|---|---|---|---|
| `night` | `backgrounds/night-a.mp4` | 4618643 | 1920x1080 | 30 | night-pexels-4618643.mp4 |
| `night` | `backgrounds/night-b.mp4` | 13384219 | 1920x1080 | 30 | night-13384219.mp4 |
| `night` | `backgrounds/night-c.mp4` | 13382270 | 1920x1080 | 30 | night-13382270.mp4 |
| `forest` | `backgrounds/forest-a.mp4` | 14057074 | 1920x1080 | 30 | forest-pexels-14057074.mp4 |
| `forest` | `backgrounds/forest-b.mp4` | 11349556 | 1920x1080 | 30 | forest-11349556.mp4 |
| `forest` | `backgrounds/forest-c.mp4` | 13111163 | 1920x1080 | 30 | forest-13111163.mp4 |
| `sea` | `backgrounds/sea-a.mp4` | 3809698 | 1920x1080 | 30 | sea2-pexels-3809698.mp4 |
| `mount` | `backgrounds/mount-a.mp4` | 31596038 | 1920x1080 | 30 | mountains-31596038.mp4 |
| `mount` | `backgrounds/mount-b.mp4` | 13756033 | 1920x1080 | 30 | mountains-13756033.mp4 |
| `rain` | `backgrounds/rain-a.mp4` | 5367989 | 1920x1080 | 30 | rain-5367989.mp4 |
| `rain` | `backgrounds/rain-b.mp4` | 3974908 | 1920x1080 | 30 | rain-3974908.mp4 |
| `sky` | `backgrounds/sky-a.mp4` | 5261332 | 1920x1080 | 30 | sky-5261332.mp4 |
| `sky` | `backgrounds/sky-b.mp4` | 27329790 | 1920x1080 | 30 | sky-27329790.mp4 |
| `sky` | `backgrounds/sky-c.mp4` | 7181320 | 1920x1080 | 30 | sky-7181320.mp4 |
| `desert` | `backgrounds/desert-a.mp4` | 28104573 | 1920x1080 | 30 | desert-28104573.mp4 |
| `desert` | `backgrounds/desert-b.mp4` | 6573939 | 1920x1080 | 30 | desert-6573939.mp4 |
| `desert` | `backgrounds/desert-c.mp4` | 35296750 | 1920x1080 | 30 | desert-35296750.mp4 |
### How to fetch a clip again

The numeric id is the Pexels video id. On pexels.com, open the video by that id (search the id, or use the Pexels API `GET https://api.pexels.com/videos/videos/<id>` with the account key) and download the highest-resolution MP4, then normalise to 1920x1080 / 30 fps / no audio exactly as above. Look names map to the rotation used by `scripts/pieces.py`: `LOOKS = {night: a,b,c, forest: a,b,c, sea: a, mountains: a,b, rain: a,b, desert: a,b, sky: a,b,c}`.

Note: two clips in the original build were downloaded but not used in the master — `desert-c` (Pexels 35296750) and the coverr clips. The table above lists only the 17 that shipped in the kit.

## Fonts

- `fonts/AmiriQuran-Regular.ttf`, `fonts/Amiri-Regular.ttf` — Amiri by Khaled Hosny, SIL Open Font License 1.1 (https://openfontlicense.org, https://github.com/aliftype/amiri).

## Chrome, panels, scripts

Drawn by me with Pango/PIL from the scripts in `scripts/`. No third-party artwork.

## Recitation audio

Not included. The الكهف master uses the Maher Al-Muaiqly recitation, which is third-party audio and carries a Content ID claim on the channel.
