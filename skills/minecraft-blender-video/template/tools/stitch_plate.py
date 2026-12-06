"""Join the rendered shots into one video, in edit order. Missing frames become black and are reported.
Usage: python3 tools/stitch_plate.py [out.mp4]      (30 fps, size from project.json)"""
import json, os, subprocess, sys, tempfile
H = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = sys.argv[1] if len(sys.argv) > 1 else f'{H}/video.mp4'
cfg = json.load(open(f'{H}/project.json'))
W, HT = cfg['width'], cfg['height']
tmp = tempfile.mkdtemp(prefix='plate_')
black = f'{tmp}/black.jpg'
subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', f'color=black:s={W}x{HT}', '-frames:v', '1', black], check=True)
missing, i = {}, 0
for s in json.load(open(f'{H}/edl.json')):
    for k in range(s['end'] - s['start']):
        src = f"{H}/blender/frames/{s['plate']}/f{k:04d}.jpg"
        if not os.path.exists(src):
            missing[s['id']] = missing.get(s['id'], 0) + 1
            src = black
        os.symlink(src, f'{tmp}/{i:05d}.jpg')
        i += 1
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-framerate', '30', '-i', f'{tmp}/%05d.jpg', '-vf', f'scale={W}:{HT}:flags=lanczos',
                '-c:v', 'libx264', '-crf', '14', '-preset', 'medium', '-pix_fmt', 'yuv420p', OUT], check=True)
print(OUT, i, 'frames; missing per shot:', missing or 'none')
