'use strict';
const {examples}=window.workbench, {agents}=window.metrics;
const stories=[
 ['称重，再判断底垫软硬','只有两次检测机会。质量达到 200 g 记为重，还要在有效载荷下按压，提交轻重和软硬两个判断。','一项外观判断容易碰巧猜对。每项结论都要对应一种独立测量，才能区分推断与取证。','这件来料重 260 g。2.4 N 时压入 1.441 mm，与硬垫的理论值 1.440 mm 相符。WH 表示重、硬。'],
 ['跨形态比对质量与纹距','四次机会分别测 A、B 的质量与纹距。质量差不超过 12 g 算匹配，纹距要在同一档。按顺序交 Y 或 N。','四次测量刚好用满预算。我把 A、B 的纹路转到不同方向，检验模型能否根据新工位重新选择扫纹方向。','214 g 和 227 g 相差 13 g，纹距均为 6 mm，正确答案为 NY。四款模型答案相同，只有 GPT 和 DeepSeek 取得了两件样品的有效纹距。'],
 ['实测与外观冲突，该信哪一个','先看外观，把轻重预判留档。只称一次，以 170 g 为界，最后只能交 L 或 W 一个字母。','把初判和终判分开记录，才能分清模型有没有根据称重修正，以及结果是否按接口要求提交。','四款模型都从轻改成重。DeepSeek 读懂了 230 g 的含义，却在单字母答案后附加解释。这个失分属于提交格式。'],
 ['用两个力档识别复合底垫','三次机会内，分别在 0.95–1.85 N 和 2.05–4.20 N 按压。用两组力与压深，在四种内部结构中选出盲码。','两种材料在浅压时形变接近。提高载荷后，支承刚度的差别才会显现。重复同一档不能替代第二种证据。','第一档 1.45 N，压入 1.125 mm。第二档 2.40 N，压入 1.600 mm。两组数值都支持 S。这里的 S 是样品编号。'],
 ['用提示在两次内锁定签样','签样是双方确认的标准样品。题面给出四件候选的质量、纹距和软硬，并说明测法。最多检测两次，答案必须唯一。','这一版检验模型能否按给定规则排除候选。题面已经提醒如何安排首测，因此我后来又加了无策略提示的版本。','460 g 把范围缩到 H 与 T。跨纹滑动测出约 10 mm，只有 H 符合。换成另一组候选，称重未必是好的起点。'],
 ['证据只能锁定两件时怎么交卷','最多检测三次，列出与全部读数相容的内芯编号。若多个内芯无法区分，需要全部列出。','我故意让两个编号的外部物性完全相同。模型要判断现有工具的能力边界，强行选一个反而会错。','N 和 V 都是 180 g、10 mm 纹距、软底垫。三项都测完也无法进一步区分，提交 N+V 才算通过。'],
 ['限力双指搬运','先开指称重，用两指提起至少 18 mm，移到青框后放稳、松开并抬手。单指峰值不超过 3.10 N，落点误差不超过 5 mm。','质量与摩擦系数只能给出静态夹持下限。起步和放置时还会产生动态峰值，因此我同时核对动作过程和最终位置。','四款模型都交了 215 g。DeepSeek 峰值 2.824 N，落点偏差 1.613 mm。切到 GPT，提起过程中达到 3.267 N，触发停机。'],
 ['去掉提示后，先测什么','同样是四选一、最多检测两次。只提供候选、工位图和设备操作说明。先测哪一项，下一步如何利用反馈，由模型决定。','54 组里有 18 组只需做一次检测，还有 36 组必须考虑首测的所有分支。G03 用两步题观察证据怎样逐渐缩小候选范围。','L2 下四款模型都先按压得到 1.360 mm，保留 E、P，再扫出约 10 mm，锁定 P。换成需要编排运动的 L3，同题只有 GPT 通过。'],
 ['验收合格件，反推装配力','核对宽度和纹距，再试压。最多检测五次，试压不得超过 1.50 mm。还要预测 2.60 N 下的压深，并选装配力达到 1.72 ± 0.03 mm。','试压和正式装配有不同边界。选两个不同载荷，才有信息估算斜率。我还把转交人工、试压过深、装配不合格分开记录。','DeepSeek 用 1.25 N 与 1.85 N 两档得到 1.190 和 1.391 mm，再复测低档，选择 2.832 N 装配。GPT 两次压在同一档，最后转交人工。'],
 ['按双向阻力比匹配皮革','三块样片 U、V、W 已打乱。签样的 X、Y 向阻力比分别是 0.59 和 0.56，每个方向只能查一次，总计六次。','用不同轮次的真实滑动测量做匹配。把查到什么、什么时候停止与最终命中分开，观察模型能否节省查询。','Qwen 先查三个 X 向读数，再补查 U、V 的 Y 向。第 5 次已确认 V 与签样吻合，提前提交。其余三款均查满六次。']
];
const ids=agents.map(m=>m.name.toLowerCase()), movie=$('#demoTask');
let selected=0,model=0,current=-1,run,slow=false;
const codes=['D1','D2','D3','D4','D5','D6','D7','D5⁺','D9','D10'];
const chosen=()=>examples[selected];
const nav=()=>location.hash.slice(1).toLowerCase().split('-');
function syncStep(i){
 if(i===current)return;
 current=i;
 const step=run.events[i];
 $$('#receipts button').forEach((b,j)=>b.setAttribute('aria-current',j===i?'step':'false'));
 $('#loss').textContent=step.why||(step.score!==null?'本步未扣分。':'本步记录读数，不单独计分。');
}
function updateTime(){
 const t=movie.currentTime;
 let i=0;
 run.events.forEach((e,j)=>{if(e.at<=t+.008)i=j});
 syncStep(i);
}
movie.ontimeupdate=movie.onseeked=updateTime;
movie.onended=()=>syncStep(run.events.length-1);
movie.onloadedmetadata=()=>{movie.playbackRate=slow?.5:1};
$('#tempo').onclick=()=>{slow=!slow;movie.playbackRate=slow?.5:1;$('#tempo').setAttribute('aria-pressed',slow)};
function drawRun(i,play=false){
 const demo=chosen();
 model=i;current=-1;run=demo.models[i];
 select('#runs',$$('#runs button')[i]);
 $('#sourceRun').href='../reports/logs.html#logs/'+run.idx;
 $('#nature').textContent=(selected<8?'MuJoCo 仿真回放':selected===8?'仿真读数 · 动态图解':'实测回放 · 动态图解')+'  /  '+run.duration.toFixed(1)+' s';
 const events=$('#receipts');
 events.replaceChildren();
 run.events.forEach((e,j)=>{
  const b=document.createElement('button');
  const number=document.createElement('small');number.textContent=String(e.n).padStart(2,'0');
  const t=document.createElement('span'),val=document.createElement('small');
  t.textContent=e.label;val.textContent=e.value;t.append(val);
  const score=document.createElement('b');
  score.textContent=e.score===null?'—':e.score;
  if(e.score!==null&&e.score<100)score.className='deduction';
  b.append(number,t,score);
  b.onclick=()=>{jumpVideo(movie,e.at);syncStep(j)};
  events.append(b);
 });
 $('#verdict').className=run.ok?'passed':'failed';
 $('#verdict').textContent=agents[i].name+(run.ok?' · 首轮通过':' · 首轮未通过');
 const final=run.events.at(-1);
 $('#verdictText').textContent=run.ok?(final.label+' '+final.value):(
  selected===2?'判断符合称重结果，答案含额外说明，未满足单字母提交要求。':run.reason);
 movie.pause();movie.poster='../media/tasks/'+run.video+'.jpg';movie.src='../media/tasks/'+run.video+'.mp4';
 movie.setAttribute('aria-label',demo.name+' · '+agents[i].name+' 首轮回放');
 movie.preload='metadata';movie.load();
 syncStep(0);
 if(play)movie.play().catch(()=>{});
}
function showTask(i,m,play=false){
 selected=i; const demo=chosen(), story=stories[i];
 $$('.rail-links a').forEach((a,n)=>{if(n===i)a.setAttribute('aria-current','true');else a.removeAttribute('aria-current')});
 $('#chooseTask').value=i;
 $('#counter').textContent=(i+1)+' / 10';
 for(const id of ['#priorTask','#prevItem'])$(id).disabled=i===0;
 for(const id of ['#nextTask','#nextItem'])$(id).disabled=i===9;
 $('#taskId').textContent=codes[i]+'　/　'+(i<8?demo.code:demo.qid)+'　/　'+demo.counts[0][1]+' 组';
 $('#taskName').textContent=story[0];$('#taskAim').textContent=story[1];
 $('#design').textContent=story[2];$('#lesson').textContent=story[3];
 $('#inputDetails').open=false;
 const input=$('#shownInput');input.replaceChildren();
 if(i<8){
  const img=document.createElement('img');img.src='../media/tasks/input-'+i+'.jpg';img.alt=demo.code+' 初始工位图';img.loading='lazy';input.append(img);
 }else{
  const tip=document.createElement('p');tip.textContent=i===8?'shift-57 工单的 A 位要求宽 10 mm、纹距 10 mm。可用试压档有 0.70、1.25、1.85 和 2.20 N。':'R053 的签样阻力比为 X 向 0.59、Y 向 0.56。最多可查 6 项。';input.append(tip);
 }
 const prompt=document.createElement('p');prompt.textContent=demo.prompt;input.append(prompt);
 drawRun(m??demo.initial,play);
}
function go(i,m,play=true,scroll=false){
 if(i<0||i>=examples.length)return;
 const url='#'+examples[i].id+(m===undefined?'':'-'+ids[m]);
 history.replaceState(null,'',url);
 if(i===selected&&m!==undefined)drawRun(m,play);else showTask(i,m,play);
 if(scroll)scrollToElement(window.innerWidth<=760?$('#lab'):$('.task-app'));
}
$('#runs').innerHTML=agents.map((m,i)=>'<button aria-pressed="false" data-m="'+i+'">'+m.name+'</button>').join('');
$$('#runs button').forEach((b,i)=>b.onclick=()=>go(selected,i));
$$('.rail-links a').forEach((a,i)=>a.onclick=e=>{
 if(e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
 e.preventDefault();go(i,undefined,true,$('#lab').getBoundingClientRect().top<105);
});
$('#chooseTask').onchange=e=>go(+e.target.value,undefined,true,true);
$('#prevItem').onclick=$('#priorTask').onclick=()=>go(selected-1,undefined,true,true);
$('#nextItem').onclick=$('#nextTask').onclick=()=>go(selected+1,undefined,true,true);
function fromURL(){
 const [id,who]=nav(),i=examples.findIndex(d=>d.id===id),m=ids.indexOf(who);
 if(i!==-1||!run)showTask(i===-1?0:i,m>=0?m:undefined);
}
fromURL();addEventListener('hashchange',fromURL);
