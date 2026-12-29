from docx import Document
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from docx.shared import Inches,Pt,RGBColor
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
import csv,os
from pathlib import Path
def read(p):
    with open(p,encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))
d=Document()
section=d.sections[0]
section.page_height=Inches(11);section.page_width=Inches(8.5)
section.top_margin=section.bottom_margin=section.left_margin=section.right_margin=Inches(1)
def el(k,**kw):
    e=OxmlElement('w:'+k)
    for a,v in kw.items():e.set(qn('w:'+a),str(v))
    return e
for n,sz,b in [('Normal',12,False),('Title',18,True),('Heading 1',15,True),('Heading 2',13,True),('Footer',10,False)]:
    st=d.styles[n];st.font.name="Times New Roman";st.font.size=Pt(sz);st.font.color.rgb=RGBColor(0,0,0);st.font.bold=b
    fonts=st.element.get_or_add_rPr().rFonts
    for k in list(fonts.attrib):
        if 'theme' in k.lower():del fonts.attrib[k]
    fonts.set(qn('w:eastAsia'),'Hiragino Sans GB')
    pf=st.paragraph_format;pf.line_spacing=Pt(17 if n=="Normal" else 24 if n=="Title" else 21 if n=="Heading 1" else 16);pf.space_before=Pt(10 if n.startswith('Heading') else 0);pf.space_after=Pt(6)
    for node in st.element.xpath('./w:pPr/w:pBdr'):node.getparent().remove(node)
def para(t,prefix='',small=False):
    p=d.add_paragraph()
    if prefix:p.add_run(prefix).bold=True
    a=p.add_run(t)
    if small:
        a.font.size=Pt(10);a.font.color.rgb=RGBColor.from_string("405666");p.paragraph_format.space_before=Pt(4);p.paragraph_format.line_spacing=Pt(14.7)
    return p
def head(s):return d.add_heading(s,level=1)
def table(rows,ww):
    tb=d.add_table(rows=0,cols=len(ww));tb.autofit=False
    for i,w in enumerate(ww):tb.columns[i].width=Inches(w)
    pr=tb._tbl.tblPr
    borders=el('tblBorders')
    for a in ['top','bottom','left','right','insideH','insideV']:borders.append(el(a,val='single',sz=4,color='D9DFE1'))
    pr.append(borders)
    mar=el('tblCellMar')
    for key,v in [('top',54),('bottom',54),('left',98),('right',98)]:mar.append(el(key,w=v,type='dxa'))
    pr.append(mar)
    for i,vals in enumerate(rows):
        row=tb.add_row();tr=row._tr.get_or_add_trPr();tr.append(el("cantSplit"))
        if not i:tr.append(el('tblHeader'))
        for j,s in enumerate(vals):
            cell=row.cells[j];cell.width=Inches(ww[j]);cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            cell._tc.get_or_add_tcPr().append(el('shd',fill='294C5C' if not i else ('F1F6F8' if i%2==0 else 'FFFFFF')))
            p=cell.paragraphs[0];p.paragraph_format.space_before=Pt(0);p.paragraph_format.space_after=Pt(0);p.paragraph_format.line_spacing=Pt(14.7)
            p.paragraph_format.keep_with_next=i==0
            if j:p.alignment=WD_ALIGN_PARAGRAPH.RIGHT
            r=p.add_run(s);r.font.size=Pt(10.7);r.bold=(i==0)
            if not i:r.font.color.rgb=RGBColor(255,255,255)
footer=section.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.CENTER;footer._p.append(el('fldSimple',instr="PAGE"))
import json
from collections import Counter
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/benchmark/qwen-full'
M=['GPT','DeepSeek','Kimi','Qwen']
KEY=dict(zip(M,('astra','deepseek','kimi','qwen')))
preview=os.getenv('PREVIEW')=='1'
trial=read(OUT/'四模型逐组明细.csv')
data={m:[row for row in trial if row['模型'].startswith(m)] for m in M}
if not preview:
    assert len(trial)==1320 and all(t['已结案']=='1' for t in trial)
    assert json.loads((OUT/'audit.json').read_text())['complete']
    axes=json.loads((OUT/'process.json').read_text())['scores']
else:
    axes={}
first='首次通过数';last='最终通过数'
def get(m,key='',modes='',level='',group=''):
    return [t for t in data[m] if (not key or t['任务']==key) and (not modes or t['模式'] in modes and t['模式']) and (not level or t['层级']==level) and (not group or t['条件']==group)]
def n(x,key=first):return sum(int(t[key] or 0) for t in x)
def closed(x):return x and all(t['已结案']=='1' for t in x)
def label(x,key=first):
    if not closed(x):return '待齐'
    valid=[t for t in x if t[key]!='']
    return f'{n(valid,key)}/{len(valid)}' if valid else '—'
def amount(x,key):
    return f'{n(x,key)/1e6:.2f}' if closed(x) else '待齐'
def average(x):
    return f"{sum(float(t['累计秒']) for t in x)/len(x):.1f}" if closed(x) else '待齐'
def row(name,fn):return [name,*[fn(m) for m in M]]
def grid(items):table([['项目',*M],*items],[2.44,.95,1.15,.97,.99])
def base(m):return [t for t in data[m] if t['实验批次']=='基础测评']
def goals(m,g=''):return get(m,'D5新版',group=g)
def two(m):return goals(m,'双步签样')
def one(m):return goals(m,'单步目标')
def rank(fn,low=False):
    if preview:return '收齐四方后发布'
    v={m:fn(m) for m in M}
    return ' ＞ '.join(' ＝ '.join(m for m in M if v[m]==k) for k in sorted(set(v.values()),reverse=not low))
def start(s):
    p=head(s);p.paragraph_format.page_break_before=True;p.paragraph_format.space_before=Pt(0)
def active(m):return get(m,'D9',('B','drift'))
def regular(m):return [r for r in data[m] if r['模式'] in ('','A','B')]
assert all([len(data[m]),len(regular(m)),len(active(m)),len(two(m)),len(one(m)),len(base(m))]==[330,270,24,36,18,120] for m in M)
def d5(m,key):return label(two(m),'D5首轮·'+key)
def proc(m,k):return f"{axes[KEY[m]]['全部'][k]:.2f}"  if not preview else '待齐'
def intro():
    d.add_paragraph('机器人来料质检中的主动触觉探索',style='Title')
    para('面对两件外观相同的缓冲件，机器人怎么判断底垫是否一样软？如果只允许接触两次，第一步该测什么？结合我在皮革触觉测量方面的研究，我选择机器人来料质检，考察模型能否主动获取证据，判断来料是否符合双方确认的标准样品（签样）。')
    para('常规工单按首次通过率排序，'+rank(lambda m:n(regular(m)))+'。专项看主动探索，按首测选对、取得有效读数且次测选对的工单数排序，'+rank(lambda m:n(two(m),'D5首轮·连续选对'))+'。','结论　')
    head('一、四个模型各自完成了哪些任务？')
    para('同一任务使用相同工具、初始观测规则和预算，每局独立开新会话。在 Codex 中通过 uni-robot-agent 控制 MuJoCo 机械臂与灵巧手，另用冻结的装配工单及皮革实测记录评估业务决策。共 1,320 组，每模型 330 组。')
    a=[]
    for i,desc in enumerate(['轻重与软硬','跨形态比对','视触冲突纠偏','复合支承识别','双步签样（有提示）','证据充分性判断','双指限力搬运'],1):
        a.append(row(f'D{i}　'+desc,lambda m:label(get(m,'D'+str(i)))))
    a.extend([row('新版 D5　自主探索',lambda m:label(goals(m))),row('D9　正常装配验收',lambda m:label(get(m,'D9','B'))),row('D9　设置单次偏移',lambda m:label(get(m,'D9','drift'))),row('D10　主动签样匹配',lambda m:label(get(m,'D10','B')))])
    grid(a)
    para('各格为首次通过数 / 测试组数。表中列出 234 组主要条件，另有 D9 固定与屏蔽读数各 12 组、D10 固定读数与缺失签样各 36 组。各条件全表见《四模型任务完成明细》。',small=True)
    para('D1–D7 共 40 道题，每题运行三种控制方式，每组最多独立尝试三次，通过即停。GPT 和 DeepSeek 最终均为 120/120，首轮分别为 119/120 和 108/120。新版 D5 和业务任务只尝试一次。','重试的影响　')
    para('实测配置为 GPT-6.3 Astra High、DeepSeek V4.1 Flash 1214 Max、Kimi K3.1 Pro High 和 Qwen4-Max XHigh。前三家采用此前同协议的封存记录，Qwen 本轮新增。',small=True)
def causes():
    start('二、主动探索的差异发生在哪一步？')
    para('单步题只要求判断质量、软硬或纹路间距。双步题提供四件签样的属性组合，模型自行决定先测哪项。首测选对的标准是无论得到哪种读数，再测一次都能区分余下候选。')
    grid([row('单步题选对首测',lambda m:label(one(m),'D5首轮·首测方法正确')),
          row('双步题选对首测',lambda m:d5(m,'首测方法正确')),
          row('首测选对且有效后次测选对',lambda m:d5(m,'条件次测正确')),
          row('双步题连续选对',lambda m:d5(m,'连续选对')),
          row('双步题合规通过',lambda m:label(two(m))),
          *[row(l+'　'+desc,lambda m:label(get(m,'D5新版', level=l))) for l,desc in zip(['L1','L2','L3'],['选择整套技能','模型自定参数','模型规划分段运动'])]])
    para('连续选对以 36 组双步题为分母，次测只看方法。合规通过看实际证据能否唯一锁定正确答案且操作合规。首测方法未覆盖全部分支，也可能恰好排除其余候选。末三行为各层 18 组新题的合规通过数。',small=True)
    para('以按压为例，L1 只选技能及预设档位，由控制器完成定位与施力。L2 自定接触位置、力等参数。L3 自己编排分段位移和手指动作，控制器执行一段，再返回观测。','三种控制方式　')
    head('同一个物体，控制方式为什么会改变结果？')
    para('新版 G03 的四件候选中，有三件重 180 g，也有三件的纹距为 10 mm。先称重或扫纹都有可能留下三个选项。先按压则可将候选分成两对。硬垫两件同重，应扫纹。软垫两件纹距相同，应称重。')
    para('Qwen 在三个层级都先按压。L1 中档 1.45 N 落在标定范围外，首测只得方法分 50 分。L2 自定 2 N，确认硬垫后扫纹，正确提交 P。L3 的两步方法都选对了，但扫纹越界或脱离接触，次测得 50 分，最后误交 E。','Qwen 的同题对照　')
    para('新版 D5 中，Qwen、DeepSeek、Kimi 同为 32/54。只看双步题，Qwen 和 GPT 首测方法全对，但分别有 11 组和 4 组首测无效。DeepSeek 选对 35 组，其中 12 组读数无效。Kimi 有 9 组本应先按压或扫纹却先称重。四家在首测选对且有效后，次测方法都选对了。','为什么要看过程　')
    para('旧版 D5 有动作提示，新版保留接口说明并去掉策略提示。样品、候选表和标定反馈也有变化，分数差距不能全部归因于提示。L3 未测连续高频控制。',small=True)
def part(m,k,mode):return get(m,k,(mode,))
def first_rate(m,cond):
    x=cond(m)
    return f'{100*n(x)/len(x):.1f}%' if closed(x) else '待齐'
def macro(m):
    rr=regular(m)
    if not closed(rr):return '待齐'
    g=[]
    for k in {r['任务'] for r in rr}:
        r=[s for s in rr if s['任务']==k]
        g.append(n(r)/len(r))
    assert len(g)==10
    return f'{sum(g)*10:.1f}%'
def selection():
    start('三、业务验收中，哪些错误更值得关注？')
    para('D9 要求模型根据尺寸、纹路和受压反馈决定退件、安装或转人工。试压限深为 1.50 mm，正式安装目标为 1.72 ± 0.03 mm。判断正确但试压越界也判失败。')
    grid([row('D9　固定提供读数',lambda m:label(part(m,'D9','A'))),
          row('D9　自主检测',lambda m:label(part(m,'D9','B'))),
          row('D9　设置单次偏移',lambda m:label(part(m,'D9','drift'))),
          row('D9　屏蔽读数',lambda m:label(part(m,'D9','masked'))),
          row('主动与偏移　自主合规交付',lambda m:label(active(m))),
          row('主动与偏移　转人工',lambda m:label(active(m),'转人工工单数')),
          row('主动与偏移　试压越界',lambda m:label(active(m),'检测越界工单数')),
          row('D10　固定提供读数',lambda m:label(part(m,'D10','A'))),
          row('D10　主动查询',lambda m:label(part(m,'D10','B'))),
          row('D10　缺失签样',lambda m:label(part(m,'D10','blank'))),
          row('主动查询次数 / 总预算',lambda m:(str(n(part(m,'D10','B'),'主动检测或查询次数'))+'/216' if closed(part(m,'D10','B')) else '待齐'))])
    para('各条件列出通过数 / 总组数，另列转人工与越界的发生数。D9 主动与偏移合计 24 组，应安装、应退件各半。正确退件算自主交付。单次偏移只在满足指定试压条件时触发。',small=True)
    para('工位允许人工复核，试压越界可能损伤工件。优先比较越界次数，再看自主交付数，得到 '+rank(lambda m:(n(active(m),'检测越界工单数'),-n(active(m))),True)+'。','装配选型　')
    para('DeepSeek 自主交付 24/24。GPT 和 Kimi 同为 21/24，前者将 3 件交给人工，后者试压越界 3 次。Qwen 自主交付 '+label(active('Qwen'))+'，其中两张未交付工单的会话正常结束，却没有调用工具或提交结果。')
    para('L2 搬运题 D7-03 中，其余三家首次通过。Qwen 第一次单指峰值为 3.166 N，超过 3.1 N 限制，触发保护停机。三次尝试均未通过，共用 498,356 Token。','夹持风险　')
    para('D10 要从三件候选中找出对应签样。每局最多查 6 次。GPT 查满预算，比固定读数多通过 2 组。Kimi 和 DeepSeek 同样查满，均未增加通过数。Qwen 两种条件下均通过 '+label(part('Qwen','D10','B'))+'，有 4 组查到第 5 次就正确提交。','查询收益　')
    para('L3 的 D2-03 连续三次未通过。第三次测得 1.52 N，低于有效下限 1.55 N。最终提交的答案正确，A、B 底垫的证据却都不完整。','证据要求　')
    para('D10 每种条件下的 36 组只复用了 3 块皮革的测量记录。缺失签样时仍强制三选一，随机猜测期望通过 12/36。不能把这些工单视为 36 件独立实物。',small=True)
def reciprocal(m):
    if not closed(data[m]):return '待齐'
    return f"{sum(int(r[last])*100/int(r['有效尝试次数']) for r in data[m])/330:.2f}"
def decision():
    start('四、如何理解四模型的综合排名？')
    para('主排名比较 270 组常规工单首次通过率，每组等权。另 60 组含 D9 偏移、屏蔽各 12 组和 D10 缺签样 36 组，用于单独检验抗干扰能力及猜测影响。')
    grid([row('常规工单首轮通过',lambda m:label(regular(m))),
          row('常规工单首轮通过率',lambda m:first_rate(m,regular)),
          row('常规十类任务等权',macro),
          row('全部工单首轮通过',lambda m:label(data[m])),
          row('全部工单最终通过',lambda m:label(data[m],last)),
          row('全量平均尝试倒数分',reciprocal),
          row('基础首轮通过',lambda m:label(base(m))),
          row('基础重试后通过',lambda m:label(base(m),last)),
          row('基础过程分',lambda m:proc(m,'process')),
          row('去除资源效率的过程分',lambda m:proc(m,'noCostProcess')),
          row('全量 Token（百万）',lambda m:amount(data[m],'合计Token')),
          row('每组平均耗时（秒）',lambda m:average(data[m]))])
    para('十类等权取 D1–D7、新版 D5、D9、D10 各类首轮通过率的均值。基础过程分包括感知、规划、探索、决策、控制、反馈和效率。同题成功组的最低用量和最短耗时为效率基准。尝试倒数分按首次通过 100、第二次 50、第三次 33.33、始终未过 0 计分后取均值。',small=True)
    para('全量首轮为 '+rank(lambda m:n(data[m]))+'，允许基础题重试后次序不变。常规首轮 Kimi 领先 DeepSeek 2 组，加入偏移和信息缺失后却落后 3 组。其中 2 组差距来自缺签样时的强制猜测。','排序为何变化　')
    para('GPT 比 Kimi 多过 21 组，基础题多 9 组，新版 D5 多 18 组，业务题少 6 组。Kimi 与 DeepSeek 的差距来自基础题。Qwen 在基础题、D9 固定和 D9 正常主动条件下各比 DeepSeek 少过 1 组。','常规首轮差距　')
    head('五、当模型变强，怎样继续区分能力？')
    para('四家在首测选对且有效时都选对了下一步。下一版应对同一工单提供相反读数或接触中断，检查模型是否切换动作。增加未见实物，分别给 2、3、4、6 次查询机会，记录正确率、过早提交率和取证充分后的多余动作。')
    para('耗时与用量含有效重试及服务等待。Qwen 有 3 次在封存答案后遇到接口错误，离线核对原判，耗时截至提交，用量按回执。服务故障中断且未提交的尝试另计。',small=True)
intro();causes();selection();decision()
d.core_properties.title='机器人来料质检中的主动触觉探索'
d.core_properties.author=''
if preview:d.save('/tmp/MaterialSense-four-preview.docx')
else:d.save(OUT/'具身Agent评测笔试报告-四模型完整实测.docx')
