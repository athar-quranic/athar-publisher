#!/usr/bin/env python3
"""SUPERSEDED by render_athar.py (the render kit port). publish.py no longer
imports this module; it is kept only for reference and is not a fallback.

Render one real Athar clip: Uthmani ayahs over calm backgrounds with the recitation.

No paid services, no API keys. Text comes from api.alquran.cloud (Uthmani script),
audio from everyayah.com (King Fahd Complex recordings), and the backgrounds are
generated locally unless a stills folder is supplied.

Called from publish.py as render(path, env) -> (title, description), or from the
command line:

    python3 scripts/render_real.py --surah 67 --from-ayah 1 --to-ayah 3 --out out.mp4
"""
import argparse, json, math, os, random, shutil, subprocess, sys, tempfile, time, urllib.parse, urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
FPS = 30
HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent / "assets"
FONTS = ASSETS / "fonts"
STILLS = ASSETS / "stills"

TEXT_API = "https://api.alquran.cloud/v1/surah/{surah}/quran-uthmani"
AUDIO_URL = "https://everyayah.com/data/{dir}/{surah:03d}{ayah:03d}.mp3"

# Only reciters whose recordings may be reused on this channel belong here.
# dir = everyayah folder, ar = Arabic name, en = Latin name.
RECITERS = {
    "maher": {"dir": "MaherAlMuaiqly128kbps", "ar": "ماهر المعيقلي", "en": "Maher Al Muaiqly",
              "tag": "ماهر_المعيقلي"},
}

TASHKEEL = dict.fromkeys(map(ord, "\u0610\u0611\u0612\u0613\u0614\u0615\u0616\u0617\u0618\u0619"
                                  "\u061a\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0653"
                                  "\u0654\u0655\u0656\u0657\u0658\u0659\u065a\u065b\u065c\u065d"
                                  "\u065e\u065f\u0670\u06d6\u06d7\u06d8\u06d9\u06da\u06db\u06dc"
                                  "\u06dd\u06de\u06df\u06e0\u06e1\u06e2\u06e3\u06e4\u06e5\u06e6"
                                  "\u06e7\u06e8\u06e9\u06ea\u06eb\u06ec\u06ed\u0640"), None)
AR_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def ar_digits(n):
    return str(n).translate(AR_DIGITS)


def strip_tashkeel(s):
    return " ".join(s.translate(TASHKEEL).split())


ALEFS = str.maketrans({"\u0671": "\u0627", "\u0623": "\u0627", "\u0625": "\u0627", "\u0622": "\u0627"})


def normalize(s):
    return strip_tashkeel(s).translate(ALEFS)


def strip_basmala(t):
    """Drop the basmala the text API prepends to the first ayah of most surahs."""
    words = t.split()
    if len(words) > 4 and normalize(" ".join(words[:4])) == normalize("بسم الله الرحمن الرحيم"):
        return " ".join(words[4:]).strip()
    return t


def http_get(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "athar-publisher/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fetch_surah(surah):
    """Return (arabic surah name without diacritics, english name, [ayah texts])."""
    data = json.loads(http_get(TEXT_API.format(surah=surah)))["data"]
    name = strip_tashkeel(data["name"])
    if name.startswith("سورة"):
        name = name[4:].strip()
    ayahs = []
    for a in data["ayahs"]:
        t = a["text"].strip()
        if a["numberInSurah"] == 1 and surah not in (1, 9):
            t = strip_basmala(t)
        ayahs.append(t)
    return name, data.get("englishName", ""), ayahs


def fetch_audio(reciter, surah, ayah, dest):
    url = AUDIO_URL.format(dir=RECITERS[reciter]["dir"], surah=surah, ayah=ayah)
    with open(dest, "wb") as f:
        f.write(http_get(url, timeout=120))
    return dest


def run(cmd, **kw):
    subprocess.run(cmd, check=True, **kw)


def probe_duration(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                   "-of", "csv=p=0", str(path)])
    return float(out.strip())


# ---------------------------------------------------------------- backgrounds

PALETTES = [
    # (top, bottom, horizon, glow)
    ((38, 58, 96), (150, 118, 108), (18, 22, 34), (255, 196, 140)),   # dusk
    ((16, 24, 52), (52, 66, 104), (10, 12, 22), (176, 200, 236)),     # night
    ((52, 42, 82), (198, 146, 122), (24, 20, 30), (255, 208, 156)),   # dawn
    ((24, 56, 70), (128, 138, 130), (12, 18, 24), (240, 216, 172)),   # sea mist
]


def make_still(path, seed):
    """A calm sky-and-horizon image, 2160x3840, generated locally (no licensing risk)."""
    rnd = random.Random(seed)
    w, h = 2160, 3840
    top, bottom, horizon, glow = PALETTES[seed % len(PALETTES)]
    img = Image.new("RGB", (w, h))
    gd0 = ImageDraw.Draw(img)
    for y in range(h):
        t = y / (h - 1)
        row = tuple(int(top[i] + (bottom[i] - top[i]) * (t ** 0.85)) for i in range(3))
        gd0.line([(0, y), (w, y)], fill=row)
    # soft glow low in the sky
    glow_layer = Image.new("RGB", (w, h), (0, 0, 0))
    gd = ImageDraw.Draw(glow_layer)
    cx, cy = int(w * rnd.uniform(0.25, 0.75)), int(h * rnd.uniform(0.55, 0.68))
    r = int(w * rnd.uniform(0.30, 0.45))
    for i in range(18, 0, -1):
        rr = int(r * i / 18)
        a = int(30 * (1 - i / 18) + 10)
        gd.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=tuple(int(c * a / 90) for c in glow))
    img = Image.blend(img, Image.blend(img, glow_layer, 0.75), 0.9)
    # horizon silhouette
    sil = Image.new("L", (w, h), 0)
    sd = ImageDraw.Draw(sil)
    base = int(h * rnd.uniform(0.62, 0.74))
    pts = []
    step = w // 12
    for i in range(13):
        x = min(w, i * step)
        pts.append((x, base + int(math.sin(i * rnd.uniform(0.6, 1.4) + rnd.uniform(0, 3)) * h * 0.02)))
    pts += [(w, h), (0, h)]
    sd.polygon(pts, fill=255)
    sil = sil.filter(ImageFilter.GaussianBlur(2))
    img = Image.composite(Image.new("RGB", (w, h), horizon), img, sil)
    # grain + vignette
    noise = Image.effect_noise((w, h), 14).convert("L")
    img = Image.blend(img, Image.merge("RGB", (noise, noise, noise)), 0.045)
    vig = Image.new("L", (w, h), 0)
    vd = ImageDraw.Draw(vig)
    vd.ellipse([-w * 0.45, -h * 0.35, w * 1.45, h * 1.35], fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(300))
    img = Image.composite(img, Image.new("RGB", (w, h), (0, 0, 0)), vig)
    img.save(path, quality=92)
    return path


def build_segments(stills, total, tmp):
    """One slow-zoom clip per still. Returns (segment paths, seconds per segment)."""
    xf = 1.4
    n = len(stills)
    seg = max(2.0, (total + xf * (n - 1)) / n)
    parts = []
    for i, s in enumerate(stills):
        p = Path(tmp) / f"seg{i}.mp4"
        frames = int(round(seg * FPS))
        z = "min(1.0+0.00055*on,1.14)" if i % 2 == 0 else "max(1.14-0.00055*on,1.0)"
        vf = (f"scale=1350:2400:force_original_aspect_ratio=increase,crop=1350:2400,"
              f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS},"
              f"format=yuv420p")
        run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(s),
             "-vf", vf, "-frames:v", str(frames), "-c:v", "libx264", "-preset", "ultrafast",
             "-crf", "18", str(p)])
        parts.append(p)
    return parts, seg, xf


# ---------------------------------------------------------------- text layer

def font(size, bold=False):
    name = "NotoNaskhArabic-Bold.ttf" if bold else "NotoNaskhArabic-Regular.ttf"
    path = FONTS / name
    if path.exists():
        return ImageFont.truetype(str(path), size)
    for fam in ("NotoNaskhArabic", "Amiri", "Noto Naskh Arabic"):
        try:
            return ImageFont.truetype(fam, size)
        except Exception:
            continue
    return ImageFont.load_default()


def text_w(draw, s, f):
    return draw.textlength(s, font=f, direction="rtl", language="ar")


def wrap(draw, s, f, max_w):
    words, lines, cur = s.split(), [], ""
    for word in words:
        trial = (cur + " " + word).strip()
        if text_w(draw, trial, f) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def render_block(path, surah_name, basmala, ayahs, numbers):
    """The static text block: surah title, basmala, then the ayahs with ornate markers."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    max_w = W - 220
    top, bottom = int(H * 0.25), int(H * 0.775)

    size = 62
    while True:
        f_ayah, f_mark = font(size), font(int(size * 0.95))
        f_title, f_basmala = font(int(size * 0.62)), font(int(size * 0.66))
        lh = int(size * 1.62)
        blocks = []
        for text, num in zip(ayahs, numbers):
            lines = wrap(draw, text, f_ayah, max_w)
            blocks.append((lines, ar_digits(num)))
        total_h = sum(len(l) * lh + int(size * 0.20) + int(size * 1.55) for l, _ in blocks)
        if total_h <= (bottom - top) or size <= 30:
            break
        size -= 2

    y = top + max(0, ((bottom - top) - total_h) // 2)
    title_y = int(H * 0.115)
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)

    def put(s, f, cy, fill, alpha=255, track_shadow=True):
        w = text_w(draw, s, f)
        x = (W - w) / 2
        if track_shadow:
            sd.text((x, cy + 4), s, font=f, fill=(0, 0, 0, 200), direction="rtl", language="ar")
        draw.text((x, cy), s, font=f, fill=fill + (alpha,), direction="rtl", language="ar")

    put(surah_name, f_title, title_y, (255, 255, 255), 210)
    if basmala:
        put(basmala, f_basmala, int(H * 0.195), (245, 245, 245), 225)

    for (lines, num) in blocks:
        for line in lines:
            put(line, f_ayah, y, (255, 255, 255), 255)
            y += lh
        y += int(size * 0.20)
        put(f"﴿{num}﴾", f_mark, y, (255, 255, 255), 235)
        y += int(size * 1.55)

    shadow = shadow.filter(ImageFilter.GaussianBlur(5))
    out = Image.alpha_composite(shadow, img)
    out.save(path)
    return path


def ass_time(t):
    hh = int(t // 3600)
    mm = int((t % 3600) // 60)
    ss = t % 60
    return f"{hh}:{mm:02d}:{ss:05.2f}"


def write_ass(path, cues):
    head = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: cap,Noto Naskh Arabic,50,&H00FFFFFF,&H00FFFFFF,&H00101010,&H78000000,0,0,0,0,100,100,0,0,1,3,1,3,80,80,150,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(head)
        for start, end, text in cues:
            f.write(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},cap,,0,0,0,,{text}\n")
    return path


# ---------------------------------------------------------------- render

def render(path, env=None):
    env = env or os.environ
    reciter = (env.get("RECITER") or "maher").strip().lower()
    if reciter not in RECITERS:
        raise SystemExit(f"Unknown reciter '{reciter}'. Known: {', '.join(RECITERS)}")
    surah = int(str(env.get("SURAH") or "67").strip())
    a0 = int(str(env.get("FROM_AYAH") or "1").strip())
    a1 = int(str(env.get("TO_AYAH") or str(a0)).strip())
    if a1 < a0:
        a0, a1 = a1, a0
    gap = float(env.get("AYAH_GAP") or 1.5)
    tail = float(env.get("TAIL") or 1.2)

    name_ar, name_en, ayahs = fetch_surah(surah)
    if a1 > len(ayahs):
        raise SystemExit(f"Surah {surah} has only {len(ayahs)} ayahs")
    picked = ayahs[a0 - 1:a1]
    numbers = list(range(a0, a1 + 1))
    basmala = "بسم الله الرحمن الرحيم" if surah not in (1, 9) else ""

    tmp = tempfile.mkdtemp(prefix="athar-")
    t0 = time.time()
    def mark(what):
        print(f"[render] {what}: {time.time()-t0:.1f}s", file=sys.stderr)
    audio_files = []
    for n in numbers:
        p = Path(tmp) / f"a{n}.mp3"
        fetch_audio(reciter, surah, n, p)
        audio_files.append(p)

    mark("audio downloaded")
    # audio timeline
    durs = [probe_duration(p) for p in audio_files]
    starts, t = [], 0.0
    for d in durs:
        starts.append(t)
        t += d + gap
    total_audio = t + tail

    filt = ""
    for i in range(len(audio_files)):
        filt += f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo,apad=pad_dur={gap}[a{i}];"
    filt += "".join(f"[a{i}]" for i in range(len(audio_files)))
    filt += f"concat=n={len(audio_files)}:v=0:a=1[cat];[cat]apad=pad_dur={tail}[aout]"
    audio_out = Path(tmp) / "audio.m4a"
    run(["ffmpeg", "-y", "-loglevel", "error", *sum([["-i", str(p)] for p in audio_files], []),
         "-filter_complex", filt, "-map", "[aout]", "-c:a", "aac", "-b:a", "160k", str(audio_out)])
    total = min(total_audio, probe_duration(audio_out))

    mark("audio mixed")
    # backgrounds
    still_list = sorted(STILLS.glob("*.jpg")) + sorted(STILLS.glob("*.jpeg")) + sorted(STILLS.glob("*.png")) \
        if STILLS.exists() else []
    if still_list:
        rnd = random.Random(surah * 100 + a0)
        stills = rnd.sample(still_list, min(3, len(still_list)))
    else:
        stills = [make_still(Path(tmp) / f"bg{i}.jpg", seed=surah * 7 + a0 + i) for i in range(3)]
    segs, seg_len, xf = build_segments(stills, total, tmp)
    mark("background segments")

    block = render_block(str(Path(tmp) / "block.png"), f"سورة {name_ar}", basmala, picked, numbers)
    cues = []
    for s0, d, text in zip(starts, durs, picked):
        cues.append((s0, s0 + d + min(gap, 0.9), text))
    ass = write_ass(str(Path(tmp) / "cap.ass"), cues)

    mark("text + captions")
    inputs = []
    for p in segs:
        inputs += ["-i", str(p)]
    block_idx = len(segs)
    inputs += ["-loop", "1", "-i", block, "-i", str(audio_out)]

    filt, prev, off = "", "0:v", 0.0
    if len(segs) > 1:
        for i in range(1, len(segs)):
            off += seg_len - xf
            filt += f"[{prev}][{i}:v]xfade=transition=fade:duration={xf}:offset={off:.3f}[x{i}];"
            prev = f"x{i}"
    fontsdir = str(FONTS) if FONTS.exists() else "."
    filt += (f"[{prev}][{block_idx}:v]overlay=0:0:format=auto[v];"
             f"[v]subtitles={ass}:fontsdir={fontsdir}[out]")
    preset = env.get("ENCODE_PRESET") or "medium"
    run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", filt,
         "-map", "[out]", "-map", f"{block_idx + 1}:a",
         "-t", f"{total:.3f}", "-r", str(FPS), "-c:v", "libx264", "-preset", preset, "-crf", "21",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(path)])
    mark("final encode")
    shutil.rmtree(tmp, ignore_errors=True)

    rec = RECITERS[reciter]
    title = f"سورة {name_ar} | الآيات {ar_digits(a0)}-{ar_digits(a1)} | تلاوة الشيخ {rec['ar']}"
    desc = "\n".join([
        f"تلاوة من سورة {name_ar}، الآيات {ar_digits(a0)} إلى {ar_digits(a1)}، بصوت الشيخ {rec['ar']}.",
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
    print(json.dumps({"rendered": str(path), "seconds": round(probe_duration(path), 1),
                      "ayahs": len(picked), "reciter": reciter}, ensure_ascii=False))
    return title, desc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reciter", default="maher")
    ap.add_argument("--surah", default="67")
    ap.add_argument("--from-ayah", default="1")
    ap.add_argument("--to-ayah", default="3")
    ap.add_argument("--out", default="out.mp4")
    ap.add_argument("--gap", default=None, help="seconds of silence between ayahs")
    a = ap.parse_args()
    env = {"RECITER": a.reciter, "SURAH": a.surah, "FROM_AYAH": a.from_ayah, "TO_AYAH": a.to_ayah}
    if a.gap:
        env["AYAH_GAP"] = a.gap
    title, desc = render(a.out, env)
    print(title)
    print(desc)


if __name__ == "__main__":
    main()
