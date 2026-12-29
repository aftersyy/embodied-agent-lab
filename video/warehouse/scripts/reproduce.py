"""Rebuild the scene and videos, retaining the saved estimated calibration."""
from pathlib import Path
import argparse,subprocess,sys
OUT=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser()
p.add_argument('--blender',default='/Applications/Blender.app/Contents/MacOS/Blender')
p.add_argument('--refit',action='store_true',help='Re-estimate camera/scene from saved manual keypoints')
p.add_argument('--engine',default='EEVEE',choices=['EEVEE','CYCLES'])
p.add_argument('--samples',default=96,type=int)
a=p.parse_args()
def run(command):subprocess.run(command,cwd=OUT.parent,check=True)
run([sys.executable,str(OUT/'scripts/extract_trajectory.py')])
if a.refit:run([sys.executable,str(OUT/'scripts/fit_scene.py')])
run([a.blender,'--background','--factory-startup','--python',str(OUT/'scripts/build_scene.py')])
run([a.blender,'--background','--factory-startup','--threads','8','--python',str(OUT/'scripts/render_frames.py'),'--','--engine',a.engine,'--samples',str(a.samples),'--save'])
run([sys.executable,str(OUT/'scripts/encode_videos.py')])
