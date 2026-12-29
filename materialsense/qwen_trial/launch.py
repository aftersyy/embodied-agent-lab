"""Start only the six designated Qwen pilot sessions. No key persisted."""
import fcntl
import os
from pathlib import Path
import subprocess
import sys
import time

OUT=Path('output/benchmark/qwen-d5-pilot')
def ask():
    dialog = '''
    activate
    set question to "请输入阿里云百炼华北2（北京）API Key。本次只运行 D5 试测 6 局（每层 2 局），按官方用量计费。题面、工位图、工具说明和本局记录发往百炼官方接口。密钥只在本次进程内使用，不会写入文件或聊天。"
    set ans to display dialog question default answer "" with hidden answer with title "MaterialSense · Qwen4-Max XHigh" buttons {"取消","运行 6 局试测"} default button "运行 6 局试测" cancel button "取消"
    return text returned of ans
    '''
    res=subprocess.run(['/usr/bin/osascript','-e',dialog],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
    if res.returncode: return None
    key=res.stdout.strip()
    if not (key.isascii() and key.isprintable() and not any(v.isspace() for v in key) and len(key)>12):return None
    return key

def main():
    os.umask(0o077)
    with (OUT/'launch.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        flag=OUT/'RUN'
        flag.unlink(missing_ok=True)
        if (OUT/'DONE').exists():return
        key=ask()
        if not key:
            print('已取消或输入无效，未运行。',flush=True)
            return
        print('本机输入完成，等待本地测试就绪。',flush=True)
        end=time.monotonic()+3600
        while time.monotonic()<end and not (OUT/'RELEASE').exists():
            if not flag.exists():
                time.sleep(.75)
                continue
            flag.unlink()
            env={n:os.environ[n] for n in ('HOME','LANG','PATH','TMPDIR') if n in os.environ}
            env.update(OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',VECLIB_MAXIMUM_THREADS='1')
            with (OUT/'pilot.log').open('a') as log:
                proc=subprocess.Popen([sys.executable,'-Bu','-m','qwen_trial.worker'],stdin=subprocess.PIPE,stdout=log,stderr=log,env=env)
                proc.communicate(input=(key+'\n').encode())
            print('试运行进程状态',proc.returncode,flush=True)
            if proc.returncode in (0,41):break
        del key
        print('本机进程结束，密钥已释放。',flush=True)

if __name__=='__main__':main()
