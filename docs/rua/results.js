'use strict';
const {agents}=window.metrics;
const {models,examples,pairs,feedback}=window.workbench;
const colors=['#cc4615','#087867','#5757b5','#1b6fba'];
const dashes=['','10 5','4 4','13 4 3 4'];
const shown=agents.map(()=>true);
const fieldSets={
 common:[
 ['信息需求判断','首测顺序','36 组两步题中，第一次选的属性能否保证所有结果分支都能在剩余一次内区分。','GPT 与 Qwen 均为 36 / 36。Kimi 的 9 次首测只在部分结果下可解，其中 5 次仍然通过了验收。'],
 ['探索动作选择','选对动作','18 组单步题中，只给一个目标，第一种动作能否测到所需物性。','四款模型都是 18 / 18。这些题能验证基本的动作选择，却无法拉开排名。'],
 ['探索动作执行','有效执行','先取四款模型都选对首测方法的 45 组，再看各自是否实际取得了有效读数。','GPT 有 41 组，DeepSeek 有 31 组。首测选对不等于接触有效，载荷和扫纹方向仍会导致失败。'],
 ['根据反馈调整','反馈调整','限于四款模型都选对首测且读数有效的 17 组两步题，检查第二个动作能否区分剩余候选。','四款的第二步方法全部选对。最终通过数分别为 '+feedback.join('、')+'，说明第二次测量仍可能失败。'],
 ['约束下的决策','整单通过','270 组常规工单首轮中，既满足任务目标，又满足证据与操作约束的比例。','GPT 通过 247 组。Kimi 和 DeepSeek 虽只差 2 组，但两款模型各自都有对方没能完成的题。']
 ],
 stages:[
 ['首测方法正确','首测方法','以每款模型的 54 组无策略提示任务为分母，合并单步和两步题的首次选择。','Qwen 和 GPT 都选对 54 次。Kimi 的 9 次首测失分全部发生在两步题。'],
 ['首测读数有效','首测读数','直接检查 54 组首测有没有返回可判读的数据，首测方法是否最优单独记录。','GPT 49 / 54，Kimi 41 / 54，DeepSeek 36 / 54，Qwen 38 / 54。方法与执行的分母和涵义需分开看。'],
 ['条件次测正确','第二步','各模型在自身首测方法正确且读数有效的两步题中，次测方法是否正确。各模型的分母不同。','四条线在此重合，但实际进入比较的组数分别是 32、20、23 和 25。要横向比较，请看同题口径。'],
 ['提交答案正确','答对','54 组中，仅核对最终提交的编号是否正确，暂不检查取得哪些证据。','Qwen 给出 42 个正确答案，其中 9 组证据不足，1 组超出调用限制。'],
 ['合规通过','验收通过','54 组中，同时满足答案、证据和操作约束。低载荷失效后仍可能靠下一次有效测量锁定唯一候选。','四款合计有 29 组答对却未通过。Kimi、DeepSeek、Qwen 各通过 32 组，失分原因并不相同。']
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
 $('#scope').textContent=mode==='common'?'同题口径把“选错方法”和“动作没做到”拆开。前四项取无提示 D5，最后一项覆盖全部常规任务。点击表中任一行查看判据。':'各轴是独立观测，首测失效仍可补救。除了条件次测按各自有效样本计算，其余四项都以 54 组为分母。';
 $('#axisRows').innerHTML='<table><thead><tr><th>点击看判据</th>'+agents.map((a,i)=>'<th style="color:'+colors[i]+'">'+a.name+'</th>').join('')+'</tr></thead><tbody>'+fieldSets[mode].map((field,j)=>'<tr><td><button aria-pressed="false" aria-label="'+field[0]+'的判据">'+field[1]+'</button></td>'+agents.map((a,i)=>'<td>'+Number(pct(i,j).toFixed(1))+'%<small>'+rate(i,j).join('/')+'</small></td>').join('')+'</tr>').join('')+'</tbody></table>';
 $$('#axisRows tbody tr').forEach((tr,j)=>tr.onclick=()=>selectAxis(j));
 selectAxis(mode==='common'?2:4);
}
$('#legend').innerHTML=agents.map((a,i)=>'<button aria-pressed="true" style="--c:'+colors[i]+'"><svg viewBox="0 0 36 10"><path d="M0 5h36" stroke-width="3" stroke-dasharray="'+dashes[i]+'"/></svg>'+a.name+'</button>').join('');
$$('#legend button').forEach((b,i)=>b.onclick=()=>{
 if(shown.filter(Boolean).length===1&&shown[i])return;
 shown[i]=!shown[i];b.setAttribute('aria-pressed',shown[i]);drawRadar()
});
bind('#metricView',b=>showMetrics(b.dataset.set));showMetrics('common');
const ranks = {
  first:[270,'按常规任务首次尝试统计。GPT 领先 Kimi 21 组，其中 18 组来自无提示 D5。Kimi 与 DeepSeek 仅差 2 组。'],
  retry:[270,'仅基础任务允许重试，最多共三轮。DeepSeek 多通过 12 组，Kimi 多通过 8 组，两者排名互换。'],
  all:[330,'首轮加入偏移、屏蔽与缺少签样的 60 组对照。缺少参考时仍强制三选一，猜中次数会影响排名。'],
  d5:[54,'无动作推荐的 D5 专项。三款模型都通过了 32 组，但问题分别出在首测顺序、按压力度和扫纹轨迹。']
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
const names=['D1　轻重软硬','D2　跨形态','D3　视触纠偏','D4　复合底垫','D5　有提示','D6　证据边界','D7　双指搬运','D5⁺ 无提示','D9　装配','D10 皮革'];
const table=(heads,rs)=>'<table><thead><tr>'+heads.map(c=>'<th>'+c+'</th>').join('')+'</tr></thead><tbody>'+rs.map(r=>'<tr>'+r.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
$('#matrix').innerHTML=table(['任务','组数',...agents.map(a=>a.name)],examples.map(({counts,id},i)=>{
 const best=Math.max(...counts.map(d=>d[0]));
 return ['<a href="tasks.html#'+id+'">'+names[i]+' ↗</a>',counts[0][1],...counts.map(([x])=>x===best?'<b>'+x+'</b>':x)]
}));
$('#costTable').innerHTML=table(['模型与推理设置','D9 检测','D10 查询','首轮 Token','累计耗时 / 分钟'],agents.map((m,i)=>[m.model,models[i].mode[1][2],models[i].mode[5][2],m.tokens.toLocaleString('en-US'),m.minutes.toFixed(1)]));
const conditions=['D9 固定读数','D9 正常主动','D9 单次偏移 · 对照','D9 屏蔽读数 · 对照','D10 固定读数','D10 主动查询','D10 缺失签样 · 对照'];
$('#controlsTable').innerHTML=table(['通过或命中',...agents.map(m=>m.name)],conditions.map((x,j)=>[x,...models.map(m=>m.mode[j].slice(0,2).join(' / '))]));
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
 $('#margin').textContent=(x>y?a:b).name+' 净多通过 '+Math.abs(x-y)+' 组';
 $('#duel').innerHTML=amounts.map((n,i)=>'<span style="width:'+100*n/270+'%;background:'+tint[i]+'"></span>').join('');
 $('#duelNums').innerHTML=amounts.map((n,i)=>'<div><i style="--c:'+tint[i]+'" class="keydot"></i>'+labels[i]+'<b>'+n+'</b></div>').join('');
 const gaps=['basic','d5','d9','d10'].map((key,i)=>[key,['基础','无提示 D5','装配','皮革'][i],a[key]-b[key]]);
 $('#duelText').textContent='按 '+a.name+' 减 '+b.name+' 分解首轮差值，'+gaps.map(([key,name,v])=>name+' '+(v>0?'+':'')+v).join('，')+'。计入基础题重试后，两款分别通过 '+a.retry+' 和 '+b.retry+' 组。';
 $('#orderCount').textContent='查看 '+(x+y)+' 张结果不同的工单';
 const orderLink=(i,m,ok)=>'<a target="_blank" rel="noopener" href="../reports/logs.html#logs/'+(i+m)+'" class="'+(ok?'success':'')+'">'+agents[m].name+' '+(ok?'通过':'未通过')+' ↗</a>';
 $('#orders').innerHTML=window.workbench.orders.filter(row=>row[l+2]!==row[r+2]).map(([i,key,...hits])=>'<div><span>'+key+'</span>'+orderLink(i,l,hits[l])+orderLink(i,r,hits[r])+'</div>').join('');
}
left.onchange=()=>compare(left);right.onchange=()=>compare(right);compare(left);
