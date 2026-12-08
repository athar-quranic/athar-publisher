#!/usr/bin/env python3
"""Render an Athar short in the channel's current look (the render kit port).

This is the renderer behind publish.py mode=real / mode=render.

This is a port of the channel's own render kit (scripts/mulk_build_short.py): one ayah
on screen at a time in Amiri Quran, the gold surah chrome, the rosette ayah marker,
moving backgrounds crossfaded at ayah boundaries, 1080x1920 at 24 fps.

Needs: python3-gi (Pango/PangoCairo), Pillow, ffmpeg. Fonts and chrome come from
assets/athar-kit/.
"""
import json, math, os, subprocess, sys, tempfile, urllib.request
from pathlib import Path

# PyGObject and pycairo have to come from the same installation: the Pango typelibs
# are built against the system pycairo, and a pip copy of either one shadows it and
# breaks PangoCairo with "could not find foreign type Context". Put the system path first.
_DIST = "/usr/lib/python3/dist-packages"
if os.path.isdir(_DIST) and _DIST not in sys.path:
    sys.path.insert(0, _DIST)

import cairo
import gi

print(f"  cairo {getattr(cairo, 'version', '?')} from {cairo.__file__}", flush=True)
print(f"  gi from {gi.__file__}", flush=True)

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
# Register cairo objects with PyGObject. Without the cairo foreign-type module
# (Debian/Ubuntu package python3-gi-cairo) PangoCairo.create_layout fails with
# "could not find foreign type Context".
try:
    gi.require_foreign("cairo")
except Exception as e:  # pragma: no cover - depends on the host
    raise SystemExit(
        "PyGObject cannot use cairo objects on this machine (" + str(e) + "). "
        "Install the cairo bridge: apt-get install python3-gi-cairo python3-cairo"
    )
from gi.repository import Pango, PangoCairo
from PIL import Image, ImageDraw, ImageFilter

W, H = 1080, 1920
FPS = 24
HERE = Path(__file__).resolve().parent
KIT = HERE.parent / "assets" / "athar-kit"
FONTS = KIT / "fonts"
CHROME_MULK = KIT / "chrome" / "mulk-chrome-1080x1920.png"

TEXT_W = 960
FONT_PX = 82
SPACING = 1.45
BLOCK_CENTER = 1245
TOP_MIN, BOT_MAX = 1000, 1660
AR = "٠١٢٣٤٥٦٧٨٩"
CROSS = 0.8

AUDIO_URL = "https://everyayah.com/data/{dir}/{surah:03d}{ayah:03d}.mp3"
RECITERS = {"maher": {"dir": "MaherAlMuaiqly128kbps", "ar": "ماهر المعيقلي", "en": "Maher Al Muaiqly",
                      "tag": "ماهر_المعيقلي"}}
TEXT_API = "https://api.alquran.cloud/v1/surah/{surah}/quran-uthmani"

TASHKEEL = dict.fromkeys(map(ord, "".join(chr(c) for c in range(0x0610, 0x061B)) +
                                 "".join(chr(c) for c in range(0x064B, 0x0660)) +
                                 "".join(chr(c) for c in range(0x06D6, 0x06EE)) + "\u0640"), None)


def arnum(n):
    return "".join(AR[int(c)] for c in str(n))


def strip_tashkeel(s):
    return " ".join(s.translate(TASHKEEL).split())


def http_get(url, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": "athar-publisher/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def install_fonts():
    """Pango finds fonts through fontconfig, so register the kit's fonts once."""
    dst = Path.home() / ".local" / "share" / "fonts"
    dst.mkdir(parents=True, exist_ok=True)
    changed = False
    for f in FONTS.glob("*.ttf"):
        target = dst / f.name
        if not target.exists() or target.stat().st_size != f.stat().st_size:
            target.write_bytes(f.read_bytes())
            changed = True
    if changed:
        subprocess.run(["fc-cache", "-f", str(dst)], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---------------------------------------------------------------- pango text

def mask_of(text, family, px, width, spacing=1.25, align=Pango.Alignment.CENTER, bold=False):
    hh = int(px * 10)
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, hh)
    ctx = cairo.Context(surf)
    ctx.set_source_rgb(0, 0, 0)
    ctx.paint()
    lay = PangoCairo.create_layout(ctx)
    fd = Pango.FontDescription(family)
    fd.set_absolute_size(px * Pango.SCALE)
    if bold:
        fd.set_weight(Pango.Weight.BOLD)
    lay.set_font_description(fd)
    lay.set_text(text, -1)
    lay.set_width(width * Pango.SCALE)
    lay.set_wrap(Pango.WrapMode.WORD_CHAR)
    lay.set_alignment(align)
    at = Pango.AttrList()
    at.insert(Pango.attr_line_height_new(spacing))
    lay.set_attributes(at)
    ctx.set_source_rgb(1, 1, 1)
    PangoCairo.update_layout(ctx, lay)
    ctx.move_to(0, 0)
    PangoCairo.show_layout(ctx, lay)
    buf = surf.get_data()
    img = Image.frombuffer("RGB", (width, hh), bytes(buf), "raw", "BGRX", surf.get_stride(), 1).copy()
    return img.convert("L"), lay


def colorize(mask, size, color=None, gradient=None, gy0=0, gy1=1):
    out = Image.new("RGBA", size, (0, 0, 0, 0))
    if gradient:
        g = Image.new("RGB", (1, size[1]))
        for yy in range(size[1]):
            t = max(0.0, min(1.0, (yy - gy0) / max(1, gy1 - gy0)))
            g.putpixel((0, yy), tuple(int(gradient[0][i] + (gradient[1][i] - gradient[0][i]) * t) for i in range(3)))
        out.paste(g.resize(size), (0, 0), mask)
    else:
        out.paste(Image.new("RGB", size, color), (0, 0), mask)
    return out


def rosette(img, cx, cy, r, num):
    dr = ImageDraw.Draw(img)
    gold = (214, 175, 96, 255)
    gold2 = (246, 220, 152, 255)
    dr.ellipse([cx - r, cy - r, cx + r, cy + r], outline=gold, width=max(2, int(r * 0.07)))
    dr.ellipse([cx - r * 0.86, cy - r * 0.86, cx + r * 0.86, cy + r * 0.86], outline=gold2, width=max(1, int(r * 0.04)))
    for k in range(8):
        a = 2 * math.pi * k / 8
        px, py = cx + r * 0.93 * math.cos(a), cy + r * 0.93 * math.sin(a)
        dr.ellipse([px - r * 0.07, py - r * 0.07, px + r * 0.07, py + r * 0.07], fill=gold2)
    m, _ = mask_of(num, "Amiri", int(r * 1.35), int(r * 3), spacing=1.0)
    bb = m.getbbox()
    if bb:
        crop = colorize(m, m.size, gold2).crop(bb)
        img.alpha_composite(crop, (int(cx - crop.width / 2), int(cy - crop.height / 2)))


def text_layer(ayah_text, num, out_path):
    """One ayah, centred, with the gold rosette at the end of the last line."""
    px = FONT_PX
    while True:
        m, lay = mask_of(ayah_text, "Amiri Quran", px, TEXT_W, SPACING)
        bb = m.getbbox()
        if bb[3] - bb[1] <= 655 or px <= 58:
            break
        px -= 4
    blk_h = bb[3] - bb[1]
    y0 = BLOCK_CENTER - blk_h // 2 - bb[1]
    if y0 + bb[1] < TOP_MIN:
        y0 = TOP_MIN - bb[1]
    if y0 + bb[3] > BOT_MAX:
        y0 = BOT_MAX - bb[3]
    txt = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    txt.alpha_composite(colorize(m, m.size, (245, 247, 250)), ((W - TEXT_W) // 2, y0))
    a = txt.split()[3]
    bbox = a.getbbox()
    bands = []
    inband = False
    for yy in range(bbox[1], bbox[3]):
        row = a.crop((0, yy, W, yy + 1)).getbbox()
        if row:
            if not inband:
                bands.append([yy, yy, row[0], row[2]])
                inband = True
            else:
                bands[-1][1] = yy
                bands[-1][2] = min(bands[-1][2], row[0])
                bands[-1][3] = max(bands[-1][3], row[2])
        else:
            inband = False
    last = bands[-1]
    rosette(txt, last[2] - 52, (last[0] + last[1]) / 2, 27, num)
    txt.save(out_path)
    return out_path, px


# ---------------------------------------------------------------- sources

def fetch_surah(surah):
    data = json.loads(http_get(TEXT_API.format(surah=surah)))["data"]
    ayahs = {}
    for a in data["ayahs"]:
        t = a["text"].strip()
        if a["numberInSurah"] == 1 and surah not in (1, 9):
            words = t.split()
            if len(words) > 4 and strip_tashkeel(" ".join(words[:4])).replace("ٱ", "ا") == "بسم الله الرحمن الرحيم":
                t = " ".join(words[4:]).strip()
        ayahs[a["numberInSurah"]] = t
    return data.get("englishName", ""), ayahs


def probe_duration(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                   "-of", "csv=p=0", str(path)])
    return float(out.strip())


def build_audio(reciter, surah, ayahs, tmp, gap=0.35, tail=0.8):
    files, durs = [], []
    for n in ayahs:
        p = Path(tmp) / f"a{n}.mp3"
        p.write_bytes(http_get(AUDIO_URL.format(dir=RECITERS[reciter]["dir"], surah=surah, ayah=n)))
        files.append(p)
        durs.append(probe_duration(p))
    starts, t = [], 0.0
    for d in durs:
        starts.append(t)
        t += d + gap
    total = t + tail
    filt = "".join(f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo,apad=pad_dur={gap}[a{i}];"
                   for i in range(len(files)))
    filt += "".join(f"[a{i}]" for i in range(len(files)))
    filt += f"concat=n={len(files)}:v=0:a=1[cat];[cat]apad=pad_dur={tail}[aout]"
    out = Path(tmp) / "audio.m4a"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *sum([["-i", str(f)] for f in files], []),
                    "-filter_complex", filt, "-map", "[aout]", "-c:a", "aac", "-b:a", "160k", str(out)],
                   check=True)
    return out, starts, durs, min(total, probe_duration(out))


# ---------------------------------------------------------------- video

def segment(bg_src, dur, out, ss=0.0, slow=1.0, cross=None, preset=None):
    """Crop a landscape clip to 1080x1920, optionally slow it, render `dur` seconds."""
    vf = (f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,"
          f"setpts=PTS/{slow},fps={FPS}")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{ss:.3f}", "-i", str(bg_src),
                    "-vf", vf, "-t", f"{dur:.3f}", "-an", "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "18", "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


def compose(segs, slots, chrome, layers, audio, out, cross=CROSS):
    """slots[i] = how long ayah i is on screen; each segment carries an extra
    `cross` seconds so the crossfade does not eat into the audio timeline."""
    """Crossfade the background segments at ayah boundaries, then chrome + one ayah at a time."""
    inputs = []
    for s in segs:
        inputs += ["-i", str(s)]
    chrome_idx = len(segs)
    inputs += ["-loop", "1", "-framerate", str(FPS), "-i", str(chrome)]
    layer_start = chrome_idx + 1
    for p, _, _ in layers:
        inputs += ["-loop", "1", "-framerate", str(FPS), "-i", str(p)]
    audio_idx = layer_start + len(layers)
    inputs += ["-i", str(audio)]

    fc, prev, off = "", "0:v", 0.0
    if len(segs) > 1:
        for i in range(1, len(segs)):
            off += slots[i - 1]
            fc += f"[{prev}][{i}:v]xfade=transition=fade:duration={cross}:offset={off:.3f}[x{i}];"
            prev = f"x{i}"
    total = sum(slots)
    fc += f"[{prev}][{chrome_idx}:v]overlay=0:0[b0];"
    prev = "b0"
    for i, (p, t0, t1) in enumerate(layers):
        nxt = f"b{i+1}"
        fc += f"[{prev}][{layer_start + i}:v]overlay=0:0:enable='between(t,{t0:.3f},{t1:.3f})'[{nxt}];"
        prev = nxt
    fc = fc.rstrip(";")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", fc,
                    "-map", f"[{prev}]", "-map", f"{audio_idx}:a", "-t", f"{total:.3f}",
                    "-r", str(FPS), "-c:v", "libx264", "-preset", os.environ.get("ENCODE_PRESET", "veryfast"), "-crf", "21",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
                    str(out)], check=True)
    return out, total


def render(out_path, surah=67, ayahs=(10, 11, 12), reciter="maher", bgs=None, tmp=None):
    install_fonts()
    tmp = tmp or os.environ.get("ATHAR_TMP") or tempfile.mkdtemp(prefix="athar-short-")
    Path(tmp).mkdir(parents=True, exist_ok=True)
    name_en, texts = fetch_surah(surah)
    audio, starts, durs, total = build_audio(reciter, surah, ayahs, tmp)
    chrome = CHROME_MULK if (surah == 67 and CHROME_MULK.exists()) else CHROME_MULK
    layers = []
    for i, n in enumerate(ayahs):
        p, px = text_layer(texts[n], arnum(n), str(Path(tmp) / f"t{n}.png"))
        t0 = max(0.0, starts[i] - 0.05)
        t1 = (starts[i] + durs[i] + 0.10) if i < len(ayahs) - 1 else total
        layers.append((p, t0, t1))
        print(f"  ayah {n}: px {px}, {t0:.2f}-{t1:.2f}s")
    bgs = bgs or []
    slots = [durs[i] + (0.35 if i < len(ayahs) - 1 else 0.8) for i in range(len(ayahs))]
    segs = []
    for i, n in enumerate(ayahs):
        dur = slots[i] + (CROSS if i < len(ayahs) - 1 else 0.0)
        src = bgs[i % len(bgs)]
        seg = str(Path(tmp) / f"seg{i}.mp4")
        if not (Path(seg).exists() and Path(seg).stat().st_size > 10000):
            segment(src, dur, seg, ss=(i * 7.0) % 30, slow=1.0)
        else:
            print(f"  reuse {seg}")
        segs.append(seg)
    compose(segs, slots, chrome, layers, audio, out_path)
    print(json.dumps({"rendered": str(out_path), "seconds": round(probe_duration(out_path), 2),
                      "ayahs": list(ayahs), "surah": surah}, ensure_ascii=False))
    return out_path



# ---------------------------------------------------------------- backgrounds
# Pexels ids from assets/athar-kit/LICENCES.md. The licence allows commercial use,
# modification and needs no attribution; the files are fetched by id at render time
# and cropped to 1080x1920 inside segment(). Ids that do not resolve by URL pattern
# (31596038, 27329790, 28104573, 35296750) are left out of this rotation on purpose.
LOOK_IDS = {
    "night": [4618643, 13384219, 13382270],
    "forest": [14057074, 11349556, 13111163],
    "mount": [13756033],
    "sea": [3809698],
    "rain": [5367989, 3974908],
    "sky": [5261332, 7181320],
    "desert": [6573939],
}
DEFAULT_LOOKS = "night,mount,forest"
BG_CACHE = Path(os.environ.get("ATHAR_BG_CACHE", "/tmp/athar-bg"))
BG_PATTERNS = ["hd_1920_1080_30fps", "hd_1920_1080_25fps", "hd_1920_1080_24fps", "hd_1280_720_30fps"]


def fetch_bg(pexel_id):
    """Download one Pexels clip by id and cache it. Fails loudly; never silently skips."""
    BG_CACHE.mkdir(parents=True, exist_ok=True)
    out = BG_CACHE / f"{pexel_id}.mp4"
    if out.exists() and out.stat().st_size > 200_000:
        return out
    tried = []
    for pat in BG_PATTERNS:
        url = f"https://videos.pexels.com/video-files/{pexel_id}/{pexel_id}-{pat}.mp4"
        tried.append(url)
        try:
            data = http_get(url, timeout=180)
        except Exception as e:
            print(f"  bg {pexel_id}: {pat} -> {e}")
            continue
        if len(data) < 200_000:
            print(f"  bg {pexel_id}: {pat} -> too small ({len(data)} bytes)")
            continue
        out.write_bytes(data)
        print(f"  bg {pexel_id}: {pat} -> {out} ({len(data)//1024} KB)")
        return out
    raise SystemExit(
        f"Could not fetch Pexels clip {pexel_id}. Tried: " + ", ".join(tried) +
        ". Fix the id in LOOK_IDS (see assets/athar-kit/LICENCES.md) or pass another look."
    )


def pick_bgs(looks, count):
    """One clip per ayah, rotating through the requested looks in order."""
    names = [x.strip() for x in looks.split(",") if x.strip()]
    if not names:
        names = DEFAULT_LOOKS.split(",")
    for n in names:
        if n not in LOOK_IDS:
            raise SystemExit(f"Unknown look '{n}'. Known looks: {', '.join(sorted(LOOK_IDS))}")
    picks = []
    for i in range(count):
        ids = LOOK_IDS[names[i % len(names)]]
        picks.append(fetch_bg(ids[(i // len(names)) % len(ids)]))
    return picks


# ---------------------------------------------------------------- entry points

def render_from_env(path, env=None):
    """Called from publish.py: renders the requested ayah range, returns (title, description)."""
    env = env or os.environ
    surah = int(env.get("SURAH") or 67)
    a0 = int(env.get("FROM_AYAH") or 1)
    a1 = int(env.get("TO_AYAH") or a0)
    if a1 < a0:
        raise SystemExit(f"ayah range is backwards: {a0} to {a1}")
    reciter = (env.get("RECITER") or "maher").strip()
    if reciter not in RECITERS:
        raise SystemExit(f"Unknown reciter '{reciter}'. Known: {', '.join(RECITERS)}")
    looks = env.get("LOOKS") or DEFAULT_LOOKS
    ayahs = list(range(a0, a1 + 1))
    bgs = pick_bgs(looks, len(ayahs))
    render(path, surah, ayahs, reciter=reciter, bgs=[str(b) for b in bgs], tmp=env.get("ATHAR_TMP") or None)

    name_en, _ = fetch_surah(surah)
    rec = RECITERS[reciter]
    raw_name = json.loads(http_get(TEXT_API.format(surah=surah)))["data"]["name"]
    name_ar = strip_tashkeel(raw_name).replace("سورة", "").strip()
    span = f"الآية {arnum(a0)}" if a0 == a1 else f"الآيات {arnum(a0)}-{arnum(a1)}"
    title = f"سورة {name_ar} | {span} | تلاوة الشيخ {rec['ar']}"
    desc = "\n".join([
        f"تلاوة من سورة {name_ar}، {span}، بصوت الشيخ {rec['ar']}.",
        "",
        "التسجيل الصوتي من إنتاج مجمع الملك فهد لطباعة المصحف الشريف، ويُستخدم هنا وفق ما أتاحه المجمع من استخدام تسجيلات التلاوة.",
        "",
        f"القارئ: الشيخ {rec['ar']}",
        "المصدر الصوتي: مجمع الملك فهد لطباعة المصحف الشريف",
        "",
        "قناة أثر — تلاوات وخواطر.",
        "",
        f"{rec['en']} · Surat {name_en} · King Fahd Complex",
        "",
        f"#القرآن_الكريم #سورة_{name_ar.replace(' ', '_')} #{rec['tag']} #أثر",
    ])
    return title, desc


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Render an Athar short in the channel's current look.")
    ap.add_argument("--surah", type=int, default=67)
    ap.add_argument("--ayahs", default="10,11,12", help="comma separated ayah numbers, in order")
    ap.add_argument("--from-ayah", type=int, default=None)
    ap.add_argument("--to-ayah", type=int, default=None)
    ap.add_argument("--out", default="out.mp4")
    ap.add_argument("--reciter", default="maher")
    ap.add_argument("--looks", default=DEFAULT_LOOKS, help="comma separated looks, e.g. night,mount,forest")
    ap.add_argument("--bgs", nargs="*", default=[], help="local clip files instead of Pexels ids")
    ap.add_argument("--tmp", default=None)
    a = ap.parse_args()
    if a.from_ayah is not None:
        a.ayahs = ",".join(str(n) for n in range(a.from_ayah, (a.to_ayah or a.from_ayah) + 1))
    nums = [int(x) for x in a.ayahs.split(",") if x.strip()]
    bgs = a.bgs or [str(p) for p in pick_bgs(a.looks, len(nums))]
    render(a.out, a.surah, nums, reciter=a.reciter, bgs=bgs, tmp=a.tmp)


if __name__ == "__main__":
    main()
