from pathlib import Path
import csv,json,os
from review4 import publish
publish()
out=Path(os.environ['OUT4'])/'抓取逐帧对照.html'
table=list(csv.reader(open('pivots.csv',encoding='utf-8-sig')))[1:]
data={int(float(r[0])):[float(x) for x in r[1:]] for r in table}
css="""
details{margin:14px 0 6px;padding:12px 16px;border-radius:10px;background:#151a1e;border:1px solid var(--line);color:#cdd6dc;font-size:13px;line-height:1.65}
summary{cursor:pointer}summary strong{color:var(--hi);font-weight:500}summary span{padding-left:15px;color:#a9b9c1;font-size:12px}
details p{max-width:960px;margin:12px 0;color:#aab8c1}details b{color:#dee7eb;font-weight:500}#pins{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:6px}
#pins button{display:flex;background:#101417;border:1px solid var(--line);align-items:center;justify-content:space-between;font:12px var(--mono);padding:9px}
#pins button:hover,#pins button[data-current=true]{background:#233a35;color:var(--hi);border-color:#437569}
#pins em{font-style:normal;color:#93dac4}#pins em.worse{color:#ffc188}
@media(max-width:950px){#pins{grid-template-columns:repeat(3,minmax(0,1fr))}}@media(max-width:600px){#pins{grid-template-columns:repeat(2,minmax(0,1fr))}#pins button{font-size:10px;padding:7px 4px}details{padding:10px}summary span{display:block;padding:0}}
"""
html="""<details id="verify"><summary>抓取点核验　<strong>15 帧平均偏差从 44.8 降至 12.4 像素</strong><span>展开查看各帧</span></summary>
<p>取靠壶身一侧夹指上的同一颗转轴螺钉，人工标记真机原片中的中心位置，再计算两版模型的投影与它相距多少像素。<b>点选帧号</b>，在画面上查看圆环标记。每个按钮显示旧版与新版偏差，橙色表示偏差增大。</p>
<div id="pins"></div><p>画面为 960 × 768，数据仅描述这 15 帧中单个可见点的二维偏差。遮挡、人工选点和相机参数估计均会影响结果。早餐片段缺少实测关节记录，夹持以刚性约束重建，无法由此判断真机夹持力。</p></details>"""
js="""const measured="""+json.dumps(data)+""";
let markAt=-1;
for(const [k,d] of Object.entries(measured)){
 const b=document.createElement('button');b.dataset.k=k;
 b.innerHTML='<span>'+pad(+k)+'</span><em class="'+(d[7]>d[6]?'worse':'')+'">'+d[6].toFixed(1)+' → '+d[7].toFixed(1)+'</em>';
 b.onclick=()=>{pause();if(index!==0)change(0);chooseView(0);markAt=+k;seen=-1;seek(markAt);$('viewer').scrollIntoView({block:'center',behavior:'smooth'});for(const o of $('pins').children)o.dataset.current=String(b===o)};
 $('pins').append(b);
}
function annotate(ctx,x,y){
 if(markAt!==frame||!measured[frame])return;
 const i=y===50?(x===8?0:4):(x===8?2:-1);if(i<0)return;
 const d=measured[frame];
 ctx.save();ctx.lineWidth=4;ctx.strokeStyle='#09181b90';ctx.beginPath();ctx.arc(d[i]*640/456,d[i+1]*512/365,17,0,2*Math.PI);ctx.stroke();
 ctx.lineWidth=2;ctx.strokeStyle='#ffdf6d';ctx.stroke();ctx.restore();
}
$('verify').ontoggle=()=>{if(!$('verify').open){markAt=-1;seen=-1;displayViews()}}
"""
s=out.read_text().replace('</style>',css+'</style>').replace('</main>',html+'</main>').replace('function displayViews(){',js+'\nfunction displayViews(){')
s=s.replace('of canvases)ctx.drawImage(v,x,y,640,512,0,0,640,512);','of canvases){ctx.drawImage(v,x,y,640,512,0,0,640,512);annotate(ctx,x,y)}')
s=s.replace("if(hold)pause();paint(f);","if(hold)pause();if(f!==markAt)markAt=-1;paint(f);").replace('requested=true;transport();','markAt=-1;seen=-1;requested=true;transport();')
s=s.replace('if(i===0)chooseView(mode);','markAt=-1;if(i===0)chooseView(mode);')
out.write_text(s)
