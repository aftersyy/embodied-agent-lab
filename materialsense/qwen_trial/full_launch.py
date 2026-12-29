"""Memory-only supervisor, one key for an explicitly selected Qwen comparison."""
import fcntl
import os
from pathlib import Path
import subprocess
import sys
import time

OUT=Path('output/benchmark/qwen-full')
def ask():
    dialog = '''
    activate
    set question to "请填写阿里云百炼华北2（北京）API Key。将运行四模型对比中的 Qwen 全量测试，含基础 120 组、新版 D5 54 局、D9 和 D10 共 156 局。题面、工位图、工具和本局反馈发送至百炼官方接口，按实际用量计费。密钥仅在本机进程内使用，不要发到聊天。"
    set reply to display dialog question with title "MaterialSense · Qwen4-Max XHigh 全量" default answer "" with hidden answer buttons {"取消","验证并运行全量"} default button "验证并运行全量" cancel button "取消"
    return text returned of reply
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
        flag=OUT/'dispatch'
        flag.unlink(missing_ok=True)
        if (OUT/'COMPLETE').exists() or (OUT/'RELEASE').exists():return
        key=ask()
        if not key:
            print('已取消或输入无效，未运行。',flush=True)
            return
        print('本机输入完成，等待脚本验证。',flush=True)
        (OUT/'ready').touch()
        env={n:os.environ[n] for n in ('HOME','LANG','PATH','TMPDIR') if n in os.environ}
        env.update(OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',VECLIB_MAXIMUM_THREADS='1')
        end=time.monotonic()+6*3600
        procs=[]
        try:
            while time.monotonic()<end:
                for proc in list(procs):
                    if proc.poll() is not None:
                        print('worker exited',proc.pid,proc.returncode,flush=True)
                        procs.remove(proc)
                        if proc.returncode==41:(OUT/'RELEASE').touch()
                if not procs and all(
                    sum(1 for _ in (OUT/k/'tasks').glob('*.ok'))==count
                    for k,count in [('base',120),('goals',54),('pilot',156)]
                ):
                    (OUT/'COMPLETE').touch()
                if not procs and any((OUT/f).exists() for f in ('COMPLETE','RELEASE')):break
                if flag.is_file() and not (OUT/'RELEASE').exists() and not (OUT/'COMPLETE').exists():
                    spec=flag.read_text().strip()
                    flag.unlink()
                    if spec:
                        count,mode=spec.split()
                        if mode not in ('first','goals','base','pilot','all','check') or not (0<int(count)<=14-len(procs)):continue
                        for i in range(int(count)):
                            logfile=OUT/f'worker-{time.time_ns()}.log'
                            with logfile.open('a') as log:
                                proc=subprocess.Popen([sys.executable,'-Bu','-m','qwen_trial.worker',mode],stdin=subprocess.PIPE,stdout=log,stderr=log,env=env)
                                proc.stdin.write((key+'\n').encode())
                                proc.stdin.close()
                            procs.append(proc)
                            print('worker started',proc.pid,mode,flush=True)
                            time.sleep(.18)
                time.sleep(.65)
        finally:
            del key
            for proc in procs:proc.wait()
            (OUT/'ready').unlink(missing_ok=True)
            print('进程结束，密钥已释放。',flush=True)
if __name__=='__main__':main()
