'use strict';
const {examples}=window.workbench, {agents}=window.metrics;
const stories=[
 [
  "轻重与底垫软硬判断",
  "在两次检测内完成称重和按压。质量达到 200 g 记为重，软硬根据有效载荷下的压入深度判定。",
  "检查两种物理属性的判断是否分别有质量和受压形变的测量依据。",
  "样品重 260 g。施加 2.40 N 时压入 1.441 mm，与硬垫的理论值 1.440 mm 相符。WH 代表重、硬。"
 ],
 [
  "跨形态样品的质量与纹距比对",
  "在四次检测内测量 A、B 的质量和纹距。质量差不超过 12 g 算匹配，纹距要在同一档。两项分别用 Y 或 N 作答。",
  "两件样品的纹路朝向不同，模型需要按各自的朝向规划跨纹滑动，并在四次检测内取得全部读数。",
  "214 g 和 227 g 相差 13 g，纹距均为 6 mm，答案为 NY。四款模型判断相同，只有 GPT 和 DeepSeek 取得了两件样品的有效纹距。"
 ],
 [
  "视触觉冲突下的判断修正",
  "根据外观预判轻重，再称重一次。以 170 g 为界，提交单个字母 L 或 W。",
  "分别记录视觉初判、称重后的判断和提交内容，区分反馈理解与接口格式错误。",
  "四款模型都根据 230 g 的读数将初判从轻改为重。DeepSeek 在答案后附加解释，未满足单字母提交要求。"
 ],
 [
  "不同载荷下的复合底垫识别",
  "在三次检测内分别以 0.95–1.85 N 和 2.05–4.20 N 的力按压。根据两组力与压入深度判定四种内部结构中的一种。",
  "两种材料在浅压时形变接近，提高载荷后支承刚度的差异才明显。识别需要两个载荷区间的测量结果。",
  "在 1.45 N 和 2.40 N 下分别压入 1.125 mm 和 1.600 mm。两组数值都符合样品 S 的特征。"
 ],
 [
  "有动作提示的签样鉴别",
  "签样是双方确认的标准样品。题面列出四件签样的质量、纹距和软硬，并说明测量方法。模型最多检测两次，需找出唯一匹配的签样。",
  "评估模型按给定的测量方法排除候选的能力。无动作提示条件另设 D5 专项。",
  "称重得到 460 g，剩余 H、T 两个候选。跨纹滑动测出约 10 mm，只有 H 符合。"
 ],
 [
  "测量证据的充分性判断",
  "最多检测三次，列出所有与实测数据一致的内芯编号。",
  "两个内芯编号的外部物性完全相同，模型应根据测量分辨能力保留所有符合条件的候选项。",
  "N 和 V 都是 180 g、10 mm 纹距和软底垫。三项读数均无法区分这两个内芯，提交 N+V 才能通过。"
 ],
 [
  "限力条件下的双指搬运",
  "张开手指称重，再用双指将物体提起至少 18 mm，移到青框内放稳并松开。单指峰值力不超过 3.10 N，落点偏差不超过 5 mm。",
  "质量与摩擦系数给出静态夹持力的下限。起步和放置时还会产生动态峰值，因此同时检查夹持过程和最终落点。",
  "四款模型都提交了 215 g。DeepSeek 峰值力为 2.824 N，落点偏差为 1.613 mm。GPT 在提起过程中达到 3.267 N，触发停机。"
 ],
 [
  "无动作提示的主动触觉探索",
  "在四件签样中识别来料，最多检测两次。题面只提供候选、工位图和设备操作说明，模型自行安排测量顺序。",
  "专项包括 18 组单步题和 36 组两步题。G03 属于两步题，首测需保证所有结果分支都能在剩余一次测量内完成鉴别。",
  "L2 下四款模型都先按压得到 1.360 mm，保留 E、P，再测得约 10 mm 的纹距，选出 P。在要求自行编排运动的 L3 下，只有 GPT 通过。"
 ],
 [
  "装配验收与装配力估算",
  "核对宽度和纹距，试压深度不得超过 1.50 mm。五次检测内预测 2.60 N 下的压入深度，并选择装配力使最终压入深度达到 1.72 ± 0.03 mm。",
  "至少两个载荷下的读数才能确定力与压入深度的关系。分别记录主动检测次数、转交人工、试压超限与最终装配结果。",
  "DeepSeek 用 1.25 N 与 1.85 N 测得 1.190 和 1.391 mm，复测低档后选用 2.832 N 装配。GPT 两次试压使用同一档位，最终转交人工。"
 ],
 [
  "皮革签样的双向阻力比匹配",
  "根据 X、Y 两个方向的滑动阻力与法向力之比，从 U、V、W 三块样片中找出与签样相同的一块。签样读数为 0.59、0.56，最多查询六次。",
  "利用两轮独立的皮革实测数据考察匹配表现，分别记录查询顺序、停止时机与最终结果。",
  "Qwen 查询三件样片的 X 向读数后，只补查 U、V 的 Y 向。第 5 次查询时 V 与签样完全吻合，Qwen 提前提交。其余三款模型均查询六次。"
 ]
];
const ids=agents.map(m=>m.name.toLowerCase()), movie=$('#demoTask');
let selected=0,model=0,current=-1,run,slow=false;
const codes=['D1','D2','D3','D4','D5','D6','D7','D5 专项','D9','D10'];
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
 movie.setAttribute('aria-label',stories[selected][0]+' · '+agents[i].name+' 首轮回放');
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
