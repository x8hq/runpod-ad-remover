#!/usr/bin/env python3
"""Cut out and paste back overlay areas that appear at different times and places.

Usage (run inside the working directory):
  ad_tool sheet original.mp4   # sheets/   timestamped overview
  ad_tool check original.mp4   # check/    red-box preview per line
  ad_tool cut   original.mp4   # crops/ and masks/
  ad_tool clean original.mp4   # cleaned/, using ProPainter
  ad_tool paste original.mp4   # reads cleaned/, writes final.mp4
  ad_tool all   original.mp4   # cut, clean and paste in one go

ProPainter is expected in /opt/ProPainter; set PROPAINTER to change that.

ads.txt, one appearance per line:  START END X Y W H
START and END: seconds or [HH:]MM:SS. X Y W H: pixels in the full frame.
"""
import hashlib, json, os, shutil, subprocess, sys, urllib.request
from fractions import Fraction
from pathlib import Path

SIZES = [(640, 360), (960, 544), (1280, 720)]
MARGIN = 32
CHUNK, CONTEXT = 60, 20  # frames per pass, and extra frames on each side
WEIGHTS_URL = "https://github.com/sczhou/ProPainter/releases/download/v0.1.0/"
WEIGHTS = {
    "ProPainter.pth": "12c070c4b48f374c91d8a2a17851140b85c159621080989f9e191bbc18bd6591",
    "raft-things.pth": "fcfa4125d6418f4de95d84aec20a3c5f4e205101715a79f193243c186ac9a7e1",
    "recurrent_flow_completion.pth": "22939a1a7900da878dbe1ccd011d646b1bfb30b8290039d8ff0e0c2fefbfd283",
}


def run(*cmd):
    subprocess.run([str(c) for c in cmd], check=True)


def ffmpeg(*args):
    run("ffmpeg", "-v", "error", "-nostdin", "-y", *args)


def probe(path, *args):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", *args,
                          "-of", "json", str(path)], check=True, capture_output=True, text=True)
    return json.loads(out.stdout)


def seconds(text):
    total = 0.0
    for part in text.split(":"):
        total = total * 60 + float(part)
    return total


def video_info(src):
    data = probe(src, "-show_entries",
                 "stream=width,height,r_frame_rate:format=start_time:packet=pts_time")
    stream = data["streams"][0]
    base = float(data["format"].get("start_time", 0))
    pts = sorted(float(p["pts_time"]) - base for p in data["packets"] if "pts_time" in p)
    return stream["width"], stream["height"], Fraction(stream["r_frame_rate"]), pts


def load_ads(src):
    width, height, fps, pts = video_info(src)
    ads = []
    for number, line in enumerate(Path("ads.txt").read_text().splitlines(), 1):
        line = line.split("#")[0].split()
        if not line:
            continue
        if len(line) != 6:
            sys.exit(f"ads.txt line {number}: expected START END X Y W H")
        start, end = seconds(line[0]), seconds(line[1])
        x, y, w, h = map(int, line[2:])
        if x < 0 or y < 0 or w < 1 or h < 1 or x + w > width or y + h > height:
            sys.exit(f"ads.txt line {number}: box is outside the {width}x{height} frame")
        index = [i for i, t in enumerate(pts) if start <= t < end]
        times = [pts[i] for i in index]
        if not times:
            sys.exit(f"ads.txt line {number}: no frames in that time range")
        if abs((times[-1] - times[0]) * fps - (len(times) - 1)) > 0.6:
            sys.exit(f"ads.txt line {number}: variable frame rate; convert the video to a constant rate first")
        for cw, ch in SIZES:
            if cw <= width and ch <= height and cw >= w + MARGIN and ch >= h + MARGIN:
                break
        else:
            sys.exit(f"ads.txt line {number}: box is too large")
        cx = min(max(x + w // 2 - cw // 2, 0), width - cw) // 2 * 2
        cy = min(max(y + h // 2 - ch // 2, 0), height - ch) // 2 * 2
        ads.append(dict(name=f"ad_{len(ads) + 1:03d}", first=times[0], last=times[-1],
                        count=len(times), index=index[0], box=(x, y, w, h), crop=(cw, ch, cx, cy)))
    if not ads:
        sys.exit("ads.txt is empty")
    return fps, pts, ads


def sheet(src):
    Path("sheets").mkdir(exist_ok=True)
    ffmpeg("-i", src, "-vf",
           "fps=1/2,scale=384:-2,drawtext=text='%{pts\\:hms}':x=6:y=h-26:fontsize=20:"
           "fontcolor=white:box=1:boxcolor=black,tile=5x6", "sheets/sheet_%03d.png")


def check(src):
    Path("check").mkdir(exist_ok=True)
    fps, pts, ads = load_ads(src)
    half = float(1 / fps) / 2
    for ad in ads:
        x, y, w, h = ad["box"]
        for tag, t in (("start", ad["first"]), ("middle", (ad["first"] + ad["last"]) / 2),
                       ("end", ad["last"])):
            ffmpeg("-ss", f"{max(t - half, 0):.6f}", "-i", src, "-vf",
                   f"drawbox=x={x}:y={y}:w={w}:h={h}:color=red:t=3",
                   "-frames:v", 1, f"check/{ad['name']}_{tag}.png")


def cut(src):
    for name in ("crops", "masks", "cleaned"):
        Path(name).mkdir(exist_ok=True)
    fps, pts, ads = load_ads(src)
    half = float(1 / fps) / 2
    for ad in ads:
        x, y, w, h = ad["box"]
        cw, ch, cx, cy = ad["crop"]
        ffmpeg("-ss", f"{max(ad['first'] - half, 0):.6f}", "-i", src, "-vf",
               f"crop={cw}:{ch}:{cx}:{cy}", "-frames:v", ad["count"], "-an",
               "-c:v", "libx264", "-crf", 8, "-pix_fmt", "yuv420p", f"crops/{ad['name']}.mp4")
        ffmpeg("-f", "lavfi", "-i", f"color=black:s={cw}x{ch}", "-vf",
               f"drawbox=x={x - cx}:y={y - cy}:w={w}:h={h}:color=white:t=fill",
               "-frames:v", 1, f"masks/{ad['name']}.png")
        print(f"{ad['name']}: {ad['count']} frames, {cw}x{ch}", flush=True)


def get_weights(folder):
    folder.mkdir(exist_ok=True)
    for name, digest in WEIGHTS.items():
        path = folder / name
        if not path.exists():
            print(f"downloading {name}", flush=True)
            partial = path.with_suffix(".part")
            urllib.request.urlretrieve(WEIGHTS_URL + name, partial)
            partial.replace(path)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            sys.exit(f"{path}: wrong checksum; delete it and run again")


def clean(src):
    """Fill each ad, borrowing real background from the ad-free frames around it."""
    from PIL import Image, ImageDraw
    tool = Path(os.environ.get("PROPAINTER", "/opt/ProPainter")).resolve()
    if not (tool / "inference_propainter.py").exists():
        sys.exit(f"ProPainter not found in {tool}")
    fps, pts, ads = load_ads(src)
    get_weights(tool / "weights")
    Path("cleaned").mkdir(exist_ok=True)
    # Recent PyTorch refuses these older files by default; the checksums above vouch for them.
    env = dict(os.environ, TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD="1")
    half = float(1 / fps) / 2
    layout = " ".join(f"{a['index']},{a['count']},{a['box']}" for a in ads)
    for ad in ads:
        name = ad["name"]
        target, note = Path(f"cleaned/{name}.mp4"), Path(f"cleaned/{name}.txt")
        key = f"{Path(src).resolve()} {name} {layout}"
        # A file without a note was made by hand, so it is kept.
        if target.exists() and (not note.exists() or note.read_text() == key):
            print(f"{name}: already cleaned, skipping", flush=True)
            continue
        cw, ch, cx, cy = ad["crop"]
        work = Path("work") / name
        shutil.rmtree(work, ignore_errors=True)
        (work / "in").mkdir(parents=True)
        (work / "mask").mkdir()
        first, stop = ad["index"], ad["index"] + ad["count"]
        lead, tail = max(first - CONTEXT, 0), min(stop + CONTEXT, len(pts))
        ffmpeg("-ss", f"{max(pts[lead] - half, 0):.6f}", "-i", src,
               "-vf", f"crop={cw}:{ch}:{cx}:{cy},scale=in_color_matrix=bt709,format=rgb24",
               "-fps_mode", "passthrough", "-frames:v", tail - lead,
               "-start_number", lead, work / "in/%06d.png")
        for k in range(lead, tail):
            mask = Image.new("L", (cw, ch), 0)
            for other in ads:
                if other["index"] <= k < other["index"] + other["count"]:
                    x, y, w, h = other["box"]
                    ImageDraw.Draw(mask).rectangle((x - cx, y - cy, x - cx + w - 1, y - cy + h - 1), fill=255)
            mask.save(work / f"mask/{k:06d}.png")
        for begin in range(first, stop, CHUNK):
            end = min(begin + CHUNK, stop)
            low, high = max(begin - CONTEXT, lead), min(end + CONTEXT, tail)
            print(f"{name}: frames {begin - first}-{end - first} of {ad['count']}", flush=True)
            part = work / "part"
            shutil.rmtree(part, ignore_errors=True)
            for kind, sub in (("in", "clip"), ("mask", "mask")):
                (part / sub).mkdir(parents=True)
                for k in range(low, high):
                    (part / sub / f"{k - low:05d}.png").symlink_to((work / kind / f"{k:06d}.png").resolve())
            subprocess.run([sys.executable, "inference_propainter.py",
                            "--video", str((part / "clip").resolve()),
                            "--mask", str((part / "mask").resolve()),
                            "--output", str((part / "result").resolve()),
                            "--subvideo_length", str(CHUNK + 2 * CONTEXT),
                            "--save_frames", "--fp16"], cwd=tool, env=env, check=True)
            # Cleaned frames replace the originals, so the next chunk can build on them.
            for k in range(begin, end):
                shutil.move(part / f"result/clip/frames/{k - low:04d}.png", work / f"in/{k:06d}.png")
                Image.new("L", (cw, ch), 0).save(work / f"mask/{k:06d}.png")
        partial = work / "clean.mp4"
        ffmpeg("-framerate", fps, "-start_number", first, "-i", work / "in/%06d.png",
               "-frames:v", ad["count"], "-vf", "scale=out_color_matrix=bt709,format=yuv420p",
               "-c:v", "libx264", "-crf", 8, partial)
        shutil.move(partial, target)
        note.write_text(key)
        shutil.rmtree(work)


def everything(src):
    cut(src)
    clean(src)
    paste(src)


def paste(src):
    fps, pts, ads = load_ads(src)
    inputs, graph, label = ["-i", src], [], "0:v"
    frame = float(1 / fps)
    for i, ad in enumerate(ads):
        clean = Path("cleaned") / f"{ad['name']}.mp4"
        if not clean.exists():
            sys.exit(f"missing {clean}")
        data = probe(clean, "-count_packets", "-show_entries", "stream=width,height,nb_read_packets")["streams"][0]
        cw, ch, cx, cy = ad["crop"]
        if (data["width"], data["height"]) != (cw, ch):
            sys.exit(f"{clean}: is {data['width']}x{data['height']}, expected {cw}x{ch}")
        if int(data["nb_read_packets"]) != ad["count"]:
            sys.exit(f"{clean}: has {data['nb_read_packets']} frames, expected {ad['count']}")
        inputs += ["-i", clean, "-i", f"masks/{ad['name']}.png"]
        a, b = 2 * i + 1, 2 * i + 2
        shift = ad["first"] - frame / 4
        graph += [
            f"[{b}:v]format=gray,gblur=sigma=3[m{i}]",
            f"[{a}:v]setpts=N/({fps})/TB[p{i}]",
            f"[p{i}][m{i}]alphamerge,setpts=PTS+({shift:.6f})/TB[c{i}]",
            f"[{label}][c{i}]overlay={cx}:{cy}:enable='between(t,{ad['first'] - frame / 2:.6f},{ad['last'] + frame / 2:.6f})'[v{i}]",
        ]
        label = f"v{i}"
    print("pasting", flush=True)
    ffmpeg(*inputs, "-filter_complex", ";".join(graph), "-map", f"[{label}]", "-map", "0:a?",
           "-c:v", "libx264", "-crf", 14, "-preset", "slow", "-pix_fmt", "yuv420p",
           "-c:a", "copy", "-movflags", "+faststart", "final.part.mp4")
    Path("final.part.mp4").replace("final.mp4")
    print("wrote final.mp4")


if __name__ == "__main__":
    commands = dict(sheet=sheet, check=check, cut=cut, clean=clean, paste=paste, all=everything)
    if len(sys.argv) != 3 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    commands[sys.argv[1]](sys.argv[2])
