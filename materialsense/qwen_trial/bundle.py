"""Package the public interface and cited materials, never the provider's raw transport."""
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile
from collections import Counter
from .progress import OUT
from .dashboard import compact,step_csv
from .summary import FILES

EXTRAS=['四模型排序与口径.csv','同题两两比较.csv','基础任务评分规则.csv','基础任务过程分.csv','百炼用量核对.csv','process.json','audit.json','四模型对比报告.md','report.html','结论.md','具身Agent评测笔试报告-四模型完整实测.docx']
RADARS=['radar-'+name+lev+'.'+extension for name in ['D5','base'] for lev in ['', '-L1','-L2','-L3'] for extension in ['svg','png']]
DISALLOWED=re.compile(rb'(?i)sk-[A-Za-z0-9_-]{20,}|/Users/|bearer [a-z0-9_-]{16,}|encrypted_content|reasoning_content|api_key|/private/var/folders/')
SUB='MaterialSense-Qwen/'
def checksum(b):return hashlib.sha256(b).hexdigest()

def collect(final=True):
    page=(OUT/'index.html').read_text()
    a,b=page.split('<script>window.D5=',1)
    payload,c=b.split(';</script>',1)
    data=json.loads(payload)
    rows=data['rows']
    n=Counter(r['family'] for r in rows if r['attempt']==1)
    if final:
        assert n=={'astra':330,'deepseek':330,'kimi':330,'qwen':330},n
        audit=json.loads((OUT/'audit.json').read_text())
        assert audit['verified']==330 and audit['complete'] and audit['ok']
        assert len(rows)==1019+audit['checked_attempts'],len(rows)
    media={}
    paths={}
    def transform(name):
        if not name:return None
        if name in paths:return paths[name]
        p=(OUT/name).resolve()
        assert p.is_relative_to(OUT.parent.resolve()) and p.is_file() and p.suffix in ('.jpg','.mp4','.jpeg','.png','.webm','.webp')
        dest='media/'+checksum(p.read_bytes())+p.suffix
        media[dest]=p
        paths[name]=dest
        return dest
    seen=set();steps=0
    for r in rows:
        if r.get('board'):r['board']=transform(r['board'])
        for s in r['steps']:
            steps+=1
            for k in ('image','video'):
                if s.get(k):s[k]=transform(s[k])
            if s['score'] is not None and s['score']<99.99999:assert s['why']
        rid=(r['family'],r['variant'],r['level'],r['case'],r['attempt'])
        assert rid not in seen
        seen.add(rid)
    portable=a+'<script>window.D5='+compact(data).replace('<','\\u003c').replace('>','\\u003e')+';</script>'+c
    services={'index.html':portable.encode(),'steps.csv':('\ufeff'+step_csv(rows)).encode(),'events.jsonl':(''.join(compact(r)+'\n' for r in rows)).encode()}
    assert '../' not in services['steps.csv'].decode()
    assert sum(1 for _ in csv.reader(io.StringIO(services['steps.csv'].decode())))==1+sum(max(1,len(r['steps'])) for r in rows)
    for name,buf in services.items():
        hit=DISALLOWED.search(buf)
        assert not hit,(name,hit.span() if hit else '-')
    print('attempts',len(rows),'steps',steps,'files',len(media),'MB',round(sum(f.stat().st_size for f in media.values())/1e6,1))
    return services,media

def pack():
    services,media=collect()
    files=list(FILES)+EXTRAS+RADARS
    for file in files:
        name=Path(file).name
        raw=(OUT/name).read_bytes()
        if name.endswith('.docx'):
            with zipfile.ZipFile(io.BytesIO(raw)) as doc:
                for k in doc.namelist():
                    if k.endswith(('.xml','.rels')):assert not DISALLOWED.search(doc.read(k)),k
        elif not name.endswith('.png'):assert not DISALLOWED.search(raw),name
        services[name]=raw
    services['请先阅读.txt']=('四模型机器人材料质检实测\n\n先解压整个目录，双击 report.html 阅读结论。index.html 可离线查看步骤、输入、原始公开工具参数和执行录像。\n'
        '四模型逐组明细.csv 记录 1,320 组实验。steps.csv 是步骤长表，整局用量在每步重复，不能按步骤累加。未适用的步骤分留空。步骤 0 只标记未采取动作的会话，不计入动作数。\n'
        'events.jsonl 每行是一次独立尝试，媒体路径相对于解压目录。D9 使用工位观测，D10 使用匿名测量记录，没有执行录像。\n'
        '本包不含密钥、模型内部推理或服务商原始传输日志。audit.json 记录复核结果。SHA256SUMS.txt 可核对文件。\n').encode('utf-8-sig')
    dest=OUT/'MaterialSense-Qwen.zip'
    hashes=[]
    with zipfile.ZipFile(dest.with_suffix('.tmp'),'w',compression=zipfile.ZIP_DEFLATED,compresslevel=5) as z:
        for k,b in sorted(services.items()):
            z.writestr(SUB+k,b)
            hashes.append(checksum(b)+'  '+k)
        for k,p in sorted(media.items()):
            b=p.read_bytes();assert checksum(b)==Path(k).stem
            z.writestr(SUB+k,b,compress_type=zipfile.ZIP_STORED)
            hashes.append(checksum(b)+'  '+k)
        z.writestr(SUB+'SHA256SUMS.txt','\n'.join(hashes)+'\n')
    with zipfile.ZipFile(dest.with_suffix('.tmp')) as z:
        assert not z.testzip()
        assert all(n.startswith(SUB) and '..' not in n.split('/') for n in z.namelist())
    dest.with_suffix('.tmp').replace(dest)
    print('Archive verified',dest.name,dest.stat().st_size)

if __name__=='__main__':
    import sys
    if '--check' in sys.argv:collect(False)
    else:pack()
