"""MacStageBar Opus promo - parallel renderer, encoder, muxer and contact-sheet verifier.

Usage:  python build.py            (full render)
        python build.py --sheet    (only rebuild contact sheet from the final MP4)
"""
import os
import sys
import time
import shutil
import subprocess
import multiprocessing as mp

import imageio_ffmpeg
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import timeline as TL  # noqa: E402

ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'MacStageBar_Promo_Opus.mp4')
TMP = os.path.join(HERE, '_tmp')
SHEET = os.path.join(HERE, 'contact_sheet.png')
FF = imageio_ffmpeg.get_ffmpeg_exe()
SEG = 30


def _init():
    import render
    render.ctx()


def render_segment(job):
    idx, f0, f1 = job
    import render
    path = os.path.join(TMP, f'seg_{idx:03d}.h264')
    cmd = [FF, '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{TL.W}x{TL.H}',
           '-r', str(TL.FPS), '-i', '-',
           '-vf', 'scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int',
           '-c:v', 'libx264', '-preset', 'slow', '-crf', '15', '-profile:v', 'high', '-level', '4.2',
           '-pix_fmt', 'yuv420p', '-threads', '2',
           '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
           '-x264-params', 'keyint=120:min-keyint=30:aq-mode=3:colorprim=bt709:transfer=bt709:colormatrix=bt709',
           '-f', 'h264', path]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    t0 = time.time()
    for fi in range(f0, f1):
        img = render.render_frame(fi)
        p.stdin.write(img.tobytes())
    p.stdin.close()
    rc = p.wait()
    if rc != 0:
        raise RuntimeError(f'ffmpeg failed on segment {idx}')
    return idx, f1 - f0, time.time() - t0


def build_video():
    os.makedirs(TMP, exist_ok=True)
    import render
    render.build_cache()
    jobs = [(i, f0, min(TL.NFRAMES, f0 + SEG)) for i, f0 in enumerate(range(0, TL.NFRAMES, SEG))]
    # heavier (finale / merged) segments first for better load balance
    jobs.sort(key=lambda j: -(j[1] >= int(15.5 * TL.FPS)))
    nproc = max(2, min(28, (os.cpu_count() or 8) - 3))
    print(f'[video] {TL.NFRAMES} frames, {len(jobs)} segments, {nproc} workers')
    t0 = time.time()
    done = 0
    with mp.Pool(nproc, initializer=_init) as pool:
        for idx, n, dt in pool.imap_unordered(render_segment, jobs):
            done += n
            print(f'  seg {idx:03d} ({n} f, {dt:.1f}s)  {done}/{TL.NFRAMES}', flush=True)
    print(f'[video] rendered in {time.time() - t0:.1f}s')
    allp = os.path.join(TMP, 'all.h264')
    with open(allp, 'wb') as out:
        for i in range(len(jobs)):
            with open(os.path.join(TMP, f'seg_{i:03d}.h264'), 'rb') as f:
                shutil.copyfileobj(f, out)
    return allp


def build_audio():
    import audio
    wav = os.path.join(TMP, 'score.wav')
    audio.build(wav)
    print('[audio] synthesized', wav)
    return wav


def mux(h264, wav):
    cmd = [FF, '-y', '-loglevel', 'error', '-framerate', str(TL.FPS), '-i', h264, '-i', wav,
           '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '256k', '-ar', '48000', '-ac', '2',
           '-movflags', '+faststart', '-video_track_timescale', '15360', OUT]
    subprocess.check_call(cmd)
    print('[mux] ->', OUT)


SHEET_TIMES = [1.4, 3.0, 3.9, 6.5, 7.7, 8.95, 10.6, 12.35, 13.4, 15.5, 16.25, 17.75, 18.6, 21.3, 22.4, 26.0, 27.6, 28.6]


def contact_sheet():
    from PIL import ImageFont
    os.makedirs(TMP, exist_ok=True)
    cols, tw, th = 3, 640, 360
    rows = (len(SHEET_TIMES) + cols - 1) // cols
    sheet = Image.new('RGB', (cols * tw, rows * (th + 30)), (12, 12, 16))
    f = ImageFont.truetype(r'C:\Windows\Fonts\segoeuib.ttf', 18)
    d = ImageDraw.Draw(sheet)
    for i, t in enumerate(SHEET_TIMES):
        png = os.path.join(TMP, f'sheet_{i:02d}.png')
        subprocess.check_call([FF, '-y', '-loglevel', 'error', '-ss', f'{t:.3f}', '-i', OUT, '-frames:v', '1', png])
        im = Image.open(png).convert('RGB')
        x, y = (i % cols) * tw, (i // cols) * (th + 30)
        sheet.paste(im.resize((tw, th), Image.LANCZOS), (x, y + 30))
        d.text((x + 10, y + 5), f't = {t:05.2f}s', font=f, fill=(220, 225, 240))
        os.remove(png)
    sheet.save(SHEET)
    print('[sheet] ->', SHEET)


def probe():
    r = subprocess.run([FF, '-hide_banner', '-i', OUT], capture_output=True, text=True, encoding='utf-8', errors='replace')
    lines = [ln for ln in r.stderr.splitlines() if 'Duration' in ln or 'Stream' in ln]
    print('\n'.join(lines))
    print(f'size: {os.path.getsize(OUT) / 1e6:.2f} MB')


if __name__ == '__main__':
    mp.freeze_support()
    if '--sheet' not in sys.argv:
        t0 = time.time()
        h264 = build_video()
        wav = build_audio()
        mux(h264, wav)
        shutil.rmtree(TMP, ignore_errors=True)
        print(f'[done] total {time.time() - t0:.1f}s')
    probe()
    contact_sheet()
    shutil.rmtree(TMP, ignore_errors=True)
