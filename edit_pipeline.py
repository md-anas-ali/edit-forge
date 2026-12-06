#!/usr/bin/env python3
"""
Semi-automatic "fan edit" pipeline.

ধাপ ১ (candidates): movie থেকে সম্ভাব্য viral অংশ খুঁজে বের করে
    python edit_pipeline.py candidates movie.mp4 --top 15 --preview

ধাপ ২ (build): বাছাই করা অংশ + গান দিয়ে beat-synced 9:16 ভিডিও
    python edit_pipeline.py build movie.mp4 song.mp3 --clips "12:30-12:40,45:10-45:18" --out edit.mp4

প্রয়োজন:
    ffmpeg (PATH-এ থাকতে হবে)
    pip install faster-whisper scenedetect[opencv] librosa numpy soundfile
"""
import argparse, json, os, subprocess, sys, tempfile


# ---------------------------------------------------------------- utils
def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("ffmpeg error:\n" + r.stderr[-1500:])


def parse_time(s):
    parts = [float(p) for p in s.strip().split(":")]
    t = 0.0
    for p in parts:
        t = t * 60 + p
    return t


def fmt(t):
    return f"{int(t // 60):02d}:{t % 60:05.2f}"


def extract_audio(src, wav, sr=16000):
    run(["ffmpeg", "-y", "-i", src, "-vn", "-ac", "1", "-ar", str(sr), wav])


# ----------------------------------------------------------- candidates
def cmd_candidates(a):
    import numpy as np, librosa
    from scenedetect import detect, ContentDetector

    tmp = tempfile.mkdtemp()
    wav = os.path.join(tmp, "a.wav")
    print("[1/4] audio extract...")
    extract_audio(a.movie, wav)

    print("[2/4] transcript (whisper)...")
    from faster_whisper import WhisperModel
    model = WhisperModel(a.model, compute_type="int8")
    segs, _ = model.transcribe(wav, vad_filter=True)
    lines = [(s.start, s.end, s.text.strip()) for s in segs]

    print("[3/4] scene detection...")
    scenes = detect(a.movie, ContentDetector(threshold=27.0))
    cuts = np.array([s[0].get_seconds() for s in scenes]) if scenes else np.array([0.0])

    print("[4/4] scoring...")
    y, sr = librosa.load(wav, sr=16000)
    hop = 512
    rms = librosa.feature.rms(y=y, hop_length=hop)[0]
    rms_t = librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=hop)
    z = (rms - rms.mean()) / (rms.std() + 1e-9)
    dur = len(y) / sr

    L, step = a.length, a.length / 2
    cands = []
    t = 0.0
    while t + L <= dur:
        m = (rms_t >= t) & (rms_t < t + L)
        if m.any():
            loud = z[m].mean() + 0.5 * z[m].max()
            ncut = ((cuts >= t) & (cuts < t + L)).sum()
            motion = min(ncut, 8) * 0.25
            txt = [l for l in lines if l[0] >= t and l[1] <= t + L]
            punchy = sum(1 for l in txt if len(l[2].split()) <= 8) * 0.3
            emph = sum(l[2].count("!") + l[2].count("?") for l in txt) * 0.2
            score = loud + motion + punchy + emph
            # শুরুটা নিকটতম scene cut-এ snap করা
            near = cuts[np.abs(cuts - t) < 2.0]
            start = float(near[np.argmin(np.abs(near - t))]) if len(near) else t
            cands.append({"start": start, "end": start + L, "score": float(score),
                          "text": " ".join(l[2] for l in txt)[:140]})
        t += step

    cands.sort(key=lambda c: -c["score"])
    chosen = []
    for c in cands:
        if all(abs(c["start"] - x["start"]) >= L for x in chosen):
            chosen.append(c)
        if len(chosen) >= a.top:
            break

    json.dump(chosen, open("candidates.json", "w"), ensure_ascii=False, indent=2)
    print("\nসম্ভাব্য ক্লিপ (candidates.json-এও সেভ হয়েছে):")
    for i, c in enumerate(chosen, 1):
        print(f"{i:2d}. {fmt(c['start'])} - {fmt(c['end'])}  score={c['score']:.2f}  {c['text']}")

    if a.preview:
        os.makedirs("previews", exist_ok=True)
        for i, c in enumerate(chosen, 1):
            run(["ffmpeg", "-y", "-ss", str(c["start"]), "-t", str(a.length), "-i", a.movie,
                 "-vf", "scale=-2:480", "-c:v", "libx264", "-preset", "veryfast",
                 "-c:a", "aac", f"previews/clip_{i:02d}.mp4"])
        print("preview ক্লিপ: previews/ ফোল্ডারে")
    print("\nএবার দেখে ভালোগুলো বেছে `build` কমান্ডে --clips দিন।")


# ---------------------------------------------------------------- build
def make_slowed(music, out_wav, speed, reverb):
    f = f"asetrate=44100*{speed},aresample=44100"
    if reverb:
        f += ",aecho=0.8:0.88:60|120:0.35|0.2"
    run(["ffmpeg", "-y", "-i", music, "-vn", "-af", f, "-ar", "44100", "-ac", "2", out_wav])


def beats_and_drop(wav):
    import numpy as np, librosa
    y, sr = librosa.load(wav, sr=22050)
    env = librosa.onset.onset_strength(y=y, sr=sr)
    _, beat_frames = librosa.beat.beat_track(onset_envelope=env, sr=sr)
    beats = librosa.frames_to_time(beat_frames, sr=sr)
    rms = librosa.feature.rms(y=y)[0]
    k = 40
    sm = np.convolve(rms, np.ones(k) / k, mode="same")
    jump = sm[k:] - sm[:-k]
    drop_frame = int(np.argmax(jump)) + k
    drop = float(librosa.frames_to_time(drop_frame, sr=sr))
    return [float(b) for b in beats], drop


def cmd_build(a):
    clips = []
    for part in a.clips.split(","):
        s, e = part.split("-")
        clips.append((parse_time(s), parse_time(e)))
    if not clips:
        sys.exit("--clips দিন")

    tmp = tempfile.mkdtemp()
    slowed = os.path.join(tmp, "slowed.wav")
    print("[1/4] slowed + reverb...")
    make_slowed(a.music, slowed, a.speed, not a.no_reverb)

    print("[2/4] beat detection...")
    beats, drop = beats_and_drop(slowed)
    beats = [b for b in beats if a.music_start <= b <= a.music_start + a.length]
    bounds = beats[:: a.every]
    if len(bounds) < 3:
        sys.exit("যথেষ্ট beat পাওয়া যায়নি। --music-start বা --length বদলান।")
    print(f"   {len(bounds)-1}টা segment, drop ≈ {drop:.1f}s")

    print("[3/4] segments তৈরি...")
    ptr = [c[0] for c in clips]
    seg_files = []
    for i in range(len(bounds) - 1):
        d = bounds[i + 1] - bounds[i]
        if d < 0.2:
            continue
        ci = i % len(clips)
        cs, ce = clips[ci]
        if ptr[ci] + d > ce:
            ptr[ci] = cs
        start = ptr[ci]
        ptr[ci] += d

        zoom = f"scale=w='1080*(1+0.10*(1-min(t/{d:.3f},1)))':h=-2:eval=frame,crop=1080:1920"
        vf = (f"crop='min(iw,ih*9/16)':ih,scale=1080:1920:flags=lanczos,{zoom},"
              f"eq=contrast=1.12:saturation=1.2,fps=30")
        if bounds[i] <= drop < bounds[i + 1]:
            vf += ",fade=t=in:st=0:d=0.18:color=white"   # drop-এ flash
        out = os.path.join(tmp, f"s{i:04d}.mp4")
        run(["ffmpeg", "-y", "-ss", f"{start:.3f}", "-t", f"{d:.3f}", "-i", a.movie,
             "-an", "-vf", vf, "-c:v", "libx264", "-preset", "veryfast",
             "-pix_fmt", "yuv420p", out])
        seg_files.append(out)

    lst = os.path.join(tmp, "list.txt")
    with open(lst, "w") as f:
        for p in seg_files:
            f.write(f"file '{p}'\n")
    video = os.path.join(tmp, "video.mp4")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", video])

    print("[4/4] audio মিশিয়ে export...")
    total = bounds[-1] - bounds[0]
    run(["ffmpeg", "-y", "-i", video, "-ss", f"{bounds[0]:.3f}", "-t", f"{total:.3f}",
         "-i", slowed, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
         "-b:a", "192k", "-shortest", a.out])
    print(f"\nডান! -> {a.out}\nএখন CapCut-এ খুলে caption ও শেষ ছোঁয়া দিন।")


# ----------------------------------------------------------------- main
def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)

    c = sp.add_parser("candidates", help="viral-সম্ভাবনাময় অংশ খোঁজা")
    c.add_argument("movie")
    c.add_argument("--top", type=int, default=15)
    c.add_argument("--length", type=float, default=8.0, help="প্রতি ক্লিপের দৈর্ঘ্য (সেকেন্ড)")
    c.add_argument("--model", default="small", help="whisper model: tiny/base/small/medium")
    c.add_argument("--preview", action="store_true")
    c.set_defaults(fn=cmd_candidates)

    b = sp.add_parser("build", help="beat-synced edit বানানো")
    b.add_argument("movie")
    b.add_argument("music")
    b.add_argument("--clips", required=True, help='যেমন "12:30-12:40,45:10-45:18"')
    b.add_argument("--out", default="edit.mp4")
    b.add_argument("--speed", type=float, default=0.85, help="গানের speed (0.85 = slowed)")
    b.add_argument("--no-reverb", action="store_true")
    b.add_argument("--every", type=int, default=2, help="কত beat পর পর cut")
    b.add_argument("--length", type=float, default=25.0, help="ভিডিওর মোট দৈর্ঘ্য")
    b.add_argument("--music-start", type=float, default=0.0, help="গানের কোন সেকেন্ড থেকে শুরু")
    b.set_defaults(fn=cmd_build)

    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
