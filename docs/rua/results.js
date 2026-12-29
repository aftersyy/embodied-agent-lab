'use strict';
const {agents}=window.metrics;
const {models,examples,pairs,feedback}=window.workbench;
const colors=['#cc4615','#087867','#5757b5','#1b6fba'];
const dashes=['','10 5','4 4','13 4 3 4'];
const shown=agents.map(()=>true);
const fieldSets={
 common:[
 ['信息需求判断','信息判断','36 组两步题中，首测应保证所有可能结果都能在剩余一次测量内完成鉴别。','GPT 与 Qwen 均为 36 / 36，DeepSeek 为 35 / 36，Kimi 为 27 / 36。Kimi 其余 9 组中仍有 5 组通过验收。'],
 ['探索动作选择','动作选择','18 组单步题每次只给一个目标，检查首次动作与目标物理属性的对应关系。','四款模型均为 18 / 18。这组任务能确认基本的动作选择能力，在四款模型间没有显示出差异。'],
 ['探索动作执行','动作执行','在四款模型都选对首测方法的 45 组中，统计实际取得有效读数的组数。','GPT 取得 41 组有效读数，Kimi 和 Qwen 各 33 组，DeepSeek 31 组。接触力过低、滑动方向或行程不合适都会使测量失效。'],
 ['根据反馈调整','反馈调整','在四款模型首测方法均正确、读数均有效的 17 组两步题中，统计第二次动作可以区分剩余候选的次数。','四款模型的第二步方法全部正确。最终通过数分别为 '+feedback.join('、')+'，未通过的 16 次中有 14 次按压力不足。'],
 ['约束下的决策','约束决策','270 组常规任务中，首次尝试达到任务目标、满足测量依据和操作限制的比例。','GPT 通过 247 组，Kimi、DeepSeek 和 Qwen 分别通过 226、224 和 221 组。计入基础任务的重试后，Kimi 和 DeepSeek 排名互换。']
 ],
 stages:[
 ['首测方法正确','首测方法','合并 18 组单步题与 36 组两步题，检查首次动作与目标的对应关系及判断顺序。','Qwen 和 GPT 都选对 54 次。Kimi 的 9 次首测失分全部发生在两步题。'],
 ['首测读数有效','首测读数','54 组首次测量中，设备实际返回可判读数据的次数，独立于首测方法的选择。','GPT 为 49 / 54，Kimi 为 41 / 54，DeepSeek 为 36 / 54，Qwen 为 38 / 54。'],
 ['首测有效后的次测方法','次测方法','按各模型首测方法正确且读数有效的两步题统计，检查次测方法的正确率。','四款模型均为 100%。各自进入比较的组数分别是 32、20、23 和 25。四款共同满足条件的有 17 组。'],
 ['提交答案正确','答案正确','54 组中仅核对最终提交的编号，测量依据和操作限制另行检查。','Qwen 给出 42 个正确答案，其中 9 组证据不足，1 组超出调用限制。'],
 ['符合全部要求并通过','验收通过','54 组中同时满足任务目标、测量依据和操作约束的比例。','四款模型共 29 组答对但未通过验收。Kimi、DeepSeek、Qwen 各通过 32 组，主要失分分别出现在首测顺序、接触力与滑动轨迹。']
 ]
};
let metric='common', focus=2;
function rate(m,j){
 if(metric==='common')return [agents[m].ability[j],[36,18,45,17,270][j]];
 const [first,valid,second,den]=models[m].phase;
 return [[first,54],[valid,54],[second,den],[agents[m].correct,54],[agents[m].d5,54]][j];
}
const pct=(m,j)=>{const [a,b]=rate(m,j);return 100*a/b};
function point(i,r){const u=i*Math.PI*2/5-Math.PI/2;return [245+Math.cos(u)*r,214+Math.sin(u)*r]}
function drawRadar(){
 const fields=fieldSets[metric],R=151, lines=[];
 const poly=fn=>fields.map((_,i)=>point(i,fn(i)).join(',')).join(' ');
 for(const v of [1,.75,.5,.25])lines.push('<polygon points="'+poly(()=>R*v)+'" fill="'+(v===1?'#f5f7f6':'none')+'" stroke="#d3dcdc" stroke-width="1.2"/>');
 fields.forEach((arr,i)=>{
   const [x,y]=point(i,R),[u,v]=point(i,R+18),anchor=i===0?'middle':i<3?'start':'end';
   const top=v+(i===0?-3:i===2||i===3?16:6);
   lines.push('<path d="M245 214L'+x+' '+y+'" stroke="#dae0e1"/><text x="'+u+'" y="'+top+'" text-anchor="'+anchor+'" font-size="17" font-weight="600" fill="'+(i===focus?'#b34213':'#37444a')+'">'+arr[1]+'</text>');
 });
 for(let p=0;p<=100;p+=25)lines.push('<text font-size="12" x="236" y="'+(218-R*p/100)+'" fill="#677379" text-anchor="end">'+p+'</text>');
 const order=[0,1,2,3].filter(i=>shown[i]);
 for(const i of order){
   const points=poly(j=>R*pct(i,j)/100);
   lines.push('<polygon data-series="'+i+'" points="'+points+'" fill="'+colors[i]+'" fill-opacity=".045" stroke="'+colors[i]+'" stroke-width="2.8" stroke-linejoin="round" stroke-dasharray="'+dashes[i]+'"/>');
 }
 for(const i of order){
  fields.forEach((e,j)=>{
   const [x,y]=point(j,R*pct(i,j)/100);
   lines.push('<circle cx="'+x+'" cy="'+y+'" r="'+(j===focus?6:4.5)+'" fill="white" stroke="'+colors[i]+'" stroke-width="2.6"><title>'+agents[i].name+' · '+e[0]+' '+rate(i,j).join('/')+'</title></circle>');
  })
 }
 $('#radarPlot').innerHTML='<svg viewBox="0 0 490 406" role="img" aria-label="五轴雷达图，从中心零到外圈百分之百，数据见同页数表">'+lines.join('')+'</svg>';
}
function selectAxis(j){
 focus=j;
 $$('#axisRows tbody button').forEach((b,i)=>{b.setAttribute('aria-pressed',j===i);b.closest('tr').classList.toggle('chosen',j===i)});
 const [n,,a,b]=fieldSets[metric][j];
 $('#axisName').textContent=n;$('#axisMeaning').textContent=a;$('#axisFinding').textContent=b;
 drawRadar();
}
function showMetrics(mode){
 metric=mode;
 $('#scope').textContent=mode==='common'?'前四项取 D5 专项的相同题目，第五项覆盖全部常规任务。各行下方列出达标组数与样本量，点选指标可查看详细判据。':'次测方法按各模型首测方法正确且有效的两步题统计，其余四项的分母均为 54 组。首测失效后仍有可能通过补充测量完成任务。';
 $('#axisRows').innerHTML='<table><thead><tr><th>评测维度</th>'+agents.map((a,i)=>'<th style="color:'+colors[i]+'">'+a.name+'</th>').join('')+'</tr></thead><tbody>'+fieldSets[mode].map((field,j)=>'<tr><td><button aria-pressed="false" aria-label="'+field[0]+'的判据">'+field[1]+'</button></td>'+agents.map((a,i)=>'<td>'+Number(pct(i,j).toFixed(1))+'%<small>'+rate(i,j).join('/')+'</small></td>').join('')+'</tr>').join('')+'</tbody></table>';
 $$('#axisRows tbody tr').forEach((tr,j)=>tr.onclick=()=>selectAxis(j));
 selectAxis(mode==='common'?2:4);
}
$('#legend').innerHTML=agents.map((a,i)=>'<button aria-pressed="true" style="--c:'+colors[i]+'"><svg viewBox="0 0 36 10"><path d="M0 5h36" stroke-width="3" stroke-dasharray="'+dashes[i]+'"/></svg>'+a.name+'</button>').join('');
$$('#legend button').forEach((b,i)=>b.onclick=()=>{
 if(shown.filter(Boolean).length===1&&shown[i])return;
 shown[i]=!shown[i];b.setAttribute('aria-pressed',shown[i]);drawRadar()
});
bind('#metricView',b=>showMetrics(b.dataset.set));showMetrics('common');
const requestedAxis=new URLSearchParams(location.search).get('axis');
if(/^[0-4]$/.test(requestedAxis))selectAxis(+requestedAxis);
const ranks = {
  first:[270,'GPT 在 120 组基础任务中通过 119 组，唯一一次失分出现在双指搬运，单指夹持力超过上限。'],
  retry:[270,'仅基础任务允许重试，最多共三轮。DeepSeek 多通过 12 组，Kimi 多通过 8 组，两者排名互换。'],
  all:[330,'首轮加入偏移、屏蔽与缺少签样的 60 组对照。缺少参考时仍强制三选一，猜中次数会影响排名。'],
  d5:[54,'GPT 通过 50 组。Kimi、DeepSeek 和 Qwen 各通过 32 组，主要失分分别出现在首测顺序、按压力度和滑动轨迹。']
};
function score(key) {
  const [n,caption]=ranks[key];
  const top=Math.max(...agents.map(x=>x[key]));
  $('#denom').textContent='每款 '+n+' 组';
  $('#ranks').innerHTML=[...agents].sort((a,b)=>b[key]-a[key]).map(m=>{
    const rate=(m[key]*100/n).toFixed(1)+'%';
    return '<div class="rank '+(top===m[key]?'best':'')+'"><div><strong>'+m.name+'</strong><small>'+m[key]+' / '+n+'</small><b>'+rate+'</b></div><i style="--w:'+rate+'"></i></div>';
  }).join('');
  $('#rankNote').textContent=caption;
}
score('first');
bind('#scoreModes',b=>score(b.dataset.view));
const names=['D1　轻重与软硬','D2　跨形态比对','D3　视触觉冲突','D4　复合底垫识别','D5　有提示的鉴别','D6　证据充分性','D7　双指搬运','D5 专项　自主探索','D9　装配验收','D10　皮革签样匹配'];
const table=(heads,rs)=>'<table><thead><tr>'+heads.map(c=>'<th>'+c+'</th>').join('')+'</tr></thead><tbody>'+rs.map(r=>'<tr>'+r.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
$('#matrix').innerHTML=table(['任务','组数',...agents.map(a=>a.name)],examples.map(({counts,id},i)=>{
 const best=Math.max(...counts.map(d=>d[0]));
 return ['<a href="tasks.html#'+id+'">'+names[i].replace('　','<span class="matrix-label">')+'</span><span class="matrix-arr"> ↗</span></a>',counts[0][1],...counts.map(([x])=>x===best?'<b>'+x+'</b>':x)]
}));
$('#costTable').innerHTML=table(['模型与推理设置','D9 检测','D10 查询','首轮 Token','累计耗时 / 分钟'],agents.map((m,i)=>[m.model,models[i].mode[1][2],models[i].mode[5][2],m.tokens.toLocaleString('en-US'),m.minutes.toFixed(1)]));
const expenseLabels=['模型与推理设置','D9 检测次数','D10 查询次数','首轮 Token','累计耗时 / 分钟'];
$$('#costTable tbody tr').forEach(tr=>[...tr.cells].forEach((cell,i)=>cell.dataset.label=expenseLabels[i]));
const conditions=['D9 固定读数','D9 主动检测','D9 单次偏移 · 对照','D9 屏蔽读数 · 对照','D10 固定读数','D10 主动查询','D10 无签样参考 · 对照'];
$('#controlsTable').innerHTML=table(['通过或命中',...agents.map(m=>m.name)],conditions.map((x,j)=>[x.replace(' · 对照','<span class="control-mark">对照</span>'),...models.map(m=>m.mode[j].slice(0,2).join('/'))]));
const left=$('#leftAgent'),right=$('#rightAgent');
left.innerHTML=right.innerHTML=agents.map((m,i)=>'<option value="'+i+'">'+m.name+'</option>').join('');
left.value=1;right.value=2;
function compare(changed){
 if(left.value===right.value){
   (changed===left?right:left).value=(+changed.value+1)%4;
 }
 const l=+left.value,r=+right.value;
 const a=agents[l],b=agents[r];
 const amounts=pairs[l][r], [both,x,y,none]=amounts;
 const labels=['共同通过','仅 '+a.name+' 通过','仅 '+b.name+' 通过','共同未通过'];
 const tint=['#546975',colors[l],colors[r],'#bcc3c5'];
 $('#margin').textContent=(x>y?a:b).name+' 多通过 '+Math.abs(x-y)+' 组';
 $('#duel').innerHTML=amounts.map((n,i)=>'<span style="width:'+100*n/270+'%;background:'+tint[i]+'"></span>').join('');
 $('#duelNums').innerHTML=amounts.map((n,i)=>'<div><i style="--c:'+tint[i]+'" class="keydot"></i>'+labels[i]+'<b>'+n+'</b></div>').join('');
 const gaps=['basic','d5','d9','d10'].map((key,i)=>[key,['基础','D5 专项','装配','皮革'][i],a[key]-b[key]]);
 $('#duelText').textContent='首轮通过数之差（'+a.name+' − '+b.name+'），'+gaps.map(([key,name,v])=>name+' '+(v>0?'+':'')+v).join('，')+'。计入基础题重试后，两款分别通过 '+a.retry+' 和 '+b.retry+' 组。';
 $('#orderCount').textContent='查看 '+(x+y)+' 张结果不同的工单';
 const orderLink=(i,m,ok)=>'<a target="_blank" rel="noopener" href="../reports/logs.html#logs/'+(i+m)+'" class="'+(ok?'success':'')+'">'+agents[m].name+' '+(ok?'通过':'未通过')+' ↗</a>';
 $('#orders').innerHTML=window.workbench.orders.filter(row=>row[l+2]!==row[r+2]).map(([i,key,...hits])=>'<div><span>'+key+'</span>'+orderLink(i,l,hits[l])+orderLink(i,r,hits[r])+'</div>').join('');
}
left.onchange=()=>compare(left);right.onchange=()=>compare(right);compare(left);
