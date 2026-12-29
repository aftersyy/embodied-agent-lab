"""Build the task clips from the public video fragments in docs/motion.

Requires FFmpeg. The two readout-only studies use the instrument renderer
in instruments.cjs, which requires Node, Playwright and Chromium.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
from studies import DEMOS, extract, motion, verify_studies


def ff(*args):
    subprocess.run([os.environ.get('FF','ffmpeg'),'-nostdin','-hide_banner','-loglevel','error','-y',*args],check=True)


def build():
    DEMOS.mkdir(exist_ok=True,parents=True)
    dataset=extract(check=False)
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        for demo in dataset['examples']:
            if demo['task'] in ['D9','D10']:
                continue
            for run in demo['models']:
                manifest=folder/'concat.txt'
                files=[motion(e['clip']) for e in run['events'] if 'clip' in e]
                manifest.write_text(''.join("file '"+str(f).replace("'","'\\''")+"'\n" for f in files))
                out=DEMOS/(run['video']+'.mp4')
                ff('-f','concat','-safe','0','-i',str(manifest),'-an','-c:v','copy','-map_metadata','-1',
                   '-movflags','+faststart',str(out))
                ff('-ss',str(run['duration']*.45),'-i',str(out),'-frames:v','1','-q:v','3',str(out.with_suffix('.jpg')))
        spec=folder/'examples.json'
        spec.write_text(json.dumps(dataset['examples'][-2:],ensure_ascii=False))
        subprocess.run(['node',Path(__file__).with_name('instruments.cjs'),str(spec),str(DEMOS)],check=True)
    verify_studies(write=True)


if __name__=='__main__':
    build()
