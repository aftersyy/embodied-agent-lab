'use strict';
const $ = selector => document.querySelector(selector);
const $$ = selector => [...document.querySelectorAll(selector)];
const {agents,video} = window.metrics;
const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)');
function select(id, button) {
  $$(id+' button').forEach(b => b.setAttribute('aria-pressed', b === button));
}
function bind(id,fn) {
  for (const b of $$(id+' button')) b.addEventListener('click', () => {select(id,b);fn(b)});
}
if ($('#rua')) {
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
const film=$('#film');
$$('[data-chapter]').forEach(b=>b.onclick=()=>{film.currentTime=Number(b.dataset.chapter);film.play().catch(()=>{});});
film.ontimeupdate=()=>$$('[data-chapter]').forEach((b,i)=>b.classList.toggle('active',film.currentTime>=Number(b.dataset.chapter)&&film.currentTime<[60,152.5,240][i]));
const methodNote={
 press:'按压把四件样品分成两对。硬垫 E、P 的纹距不同，下一步扫纹。软垫 C、G 的质量不同，下一步称重。两种结果都能解。',
 weigh:'若称出 140 g，可以直接锁定 C。但读到 180 g 时还剩 E、G、P，只测一次无法保证分开三件样品。',
 scan:'若扫到 6 mm，可以锁定 E。但读到 10 mm 时还剩 C、G、P。接下来无论称重还是按压，都可能留下两件。'
};
function firstChoice(choice) {
  $('#branch').textContent=methodNote[choice];
  const chosen={press:'EP',weigh:'EGP',scan:'CGP'}[choice];
  $$('.samples tbody tr').forEach(row=>row.classList.toggle('selected',chosen.includes(row.cells[0].textContent)));
}
firstChoice('press');bind('#strategy',b=>firstChoice(b.dataset.method));
const diagnoses=[
 '按压先留下 E 和 P，随后读到 10.01 mm，只有 P 符合。两次测量足以支持结论。',
 '称重后还有三件候选，第二次又没扫到有效纹距。即使读到 10 mm，也分不开 G 和 P。',
 '首测选择正确，保持力却低于 1.55 N 的标定下限。低载荷下的读数不能证明是软垫，随后称重也无法锁定 G。',
 '先按压再扫纹，动作顺序正确。第二次扫纹越界或中途脱离，没有读到有效纹距，E 与 P 仍无法区分。'
];
function explain(receipt) {
  const r=receipt;
  if (r.mode==='press') return '按压 '+r.hold_N+' N · '+Number(r.depth_mm).toFixed(3)+' mm';
  if (r.mode==='weigh') return '称重 '+r.mass_g+' g';
  if (r.mode==='scan') return r.reason?'扫纹未取得有效读数':'扫纹 '+r.interval_mm+' mm';
  return '提交 '+r.answer+(r.answer==='P'?' · 通过':' · 未通过');
}
function caseView(i, start) {
  const m=agents[i],e=$('#episode');
  if(start) {
    e.pause();
    e.poster='media/g03-'+i+'.jpg';e.src='media/g03-'+i+'.mp4';e.load();e.play().catch(()=>{});
  }
  e.setAttribute('aria-label',m.name+' · G03 本局仿真动作回放');
  $('#steps').innerHTML=m.measure.map(({step,score,receipt})=>'<div><span>步骤 '+String(step).padStart(2,'0')+' · '+score+' 分</span><b class="'+(score<100?'bad':receipt.answer?'good':'')+'">'+explain(receipt)+'</b></div>').join('');
  $('#diagnosis').textContent=diagnoses[i];
  $('#caseJump').href='reports/logs.html#logs/'+m.case;
}
$('#modelTabs').innerHTML=agents.map((m,i)=>'<button aria-pressed="'+(i===0)+'" data-i="'+i+'" title="'+m.model+'">'+m.name+'</button>').join('');
bind('#modelTabs',b=>caseView(+b.dataset.i,true));caseView(0,false);
const labels=['首测顺序','单步选动作','有效执行','根据反馈调整','约束下首轮通过'], denominators=[36,18,45,17,270];
function tableRow(label,format,css=''){
  return '<tr class="'+css+'"><td>'+label+'</td>'+agents.map(m=>'<td>'+format(m)+'</td>').join('')+'</tr>';
}
$('#abilities').innerHTML='<table><thead><tr><th>比较项</th>'+agents.map(m=>'<th>'+m.name+'</th>').join('')+'</tr></thead><tbody>'+
  labels.map((s,i)=>tableRow(s,m=>m.ability[i]+' / '+denominators[i])).join('')+
  [0,1,2].map(i=>tableRow('D5 · L'+(i+1),m=>m.level[i]+' / 18',i===0?'line':'')).join('')+
  tableRow('D5 答案正确',m=>m.correct+' / 54')+tableRow('D5 合规通过',m=>m.d5+' / 54')+
  tableRow('D9 装配验收',m=>m.d9+' / 24')+tableRow('D10 皮革匹配',m=>m.d10+' / 72')+
  tableRow('首轮 Token',m=>m.tokens.toLocaleString('en-US'),'line')+tableRow('首轮累计 / 分钟',m=>m.minutes.toFixed(1))+
  '</tbody></table><p class="note" style="margin-top:12px">'+agents.map(x=>x.model).join('　/　')+'</p>';
}

if ($('#video')) {
const clips={
 warehouse:{name:'仓储抓瓶九画面对照',fps:30,n:120,offset:0,layout:'',intro:'从上到下为真机、代码、WAN 3。从左到右为头部、左腕、右腕。先看右腕中瓶身的角度与反光。',keys:[
  [0,'F000 · 货架','对照头部与双腕。代码渲染的货架层牌有一致的三维坐标，分路编辑缺少共同标记。'],
  [46,'F046 · 遮挡','右腕背景被完全遮挡。注意中间一行的瓶身倾角和反光，换背景的任务也改变了前景。'],
  [85,'F085 · 抬起','在左腕和右腕画面寻找同一层货架。对照夹爪提起后，背景是否能随视角连续变化。'],
  [115,'F115 · 多出 5 帧','真机和代码只有第 0–114 帧。剩余五帧仅来自 WAN 3，缺少配套的真机动作记录。']]},
 breakfast:{name:'早餐真机、代码与 WAN 3 同步对照',fps:30,n:1173,offset:0,layout:'wide',intro:'从左到右为真机、代码和 WAN 3 面包店。三路按时间戳对齐。真机与代码在 38.10 秒后保持末帧。',keys:[
  [180,'6 s · 台面','观察右侧餐盘左边的木纹。以这个时刻为参照，再跳到 37 秒看同一位置。'],
  [570,'19 s · 倒水','比较透明壶壁、液面和腕部姿态。单目拟合无法完全恢复手腕角度和折射效果。'],
  [900,'30 s · 装盘','把注意力从台面转到夹爪与吐司，检查三路动作是否仍处在同一阶段。'],
  [1073,'35.77 s · 代码过线','代码版右夹爪先经过检测带，比原片早 3 帧。'],
  [1076,'35.87 s · 真机过线','原片的过线基准是第 1,076 帧，此时 WAN 3 的右夹爪还未过线。'],
  [1096,'36.51 s · WAN 3 过线','WAN 3 源视频第 1,093 帧的时间戳为 36.508 秒。此处显示覆盖该事件的首个 30 fps 合成帧。'],
  [1110,'37 s · 台面','注意右侧台面的纹理和斑点。它们的变化与夹爪运动的滞后分别计量。']]},
 grip:{name:'左夹爪抓壶半速回放',fps:15,n:430,offset:420,layout:'grip',intro:'半速逐帧播放。左上是真机，右上是修正后，左下是修正前，右下是从壶柄背面渲染的辅助机位。',keys:[
  [70,'F490 · 伸入','看右下机位，内侧夹指进入把手与壶身之间，外侧夹指仍然张开。'],
  [105,'F525 · 闭合','从 F524 开始保持壶和夹爪的相对姿态。左下旧版壶体已移动，夹指还没有对准。'],
  [165,'F585 · 倾倒','握持期间检查两指和壶柄之间的关系。刚性位姿约束不能验证真实摩擦力。'],
  [365,'F785 · 松开','F785 起解除握持约束，夹指退出。用背面视角复核壶柄是否与夹指穿插。']]}
};
const demo=$('#demo'), seek=$('#seek');
let which='warehouse',idx=0,requested=null;
function statusAt(k){
  const c=clips[which];idx=Math.max(0,Math.min(c.n-1,k));
  seek.value=idx;
  const t=(idx+c.offset)/30;
  $('#clock').textContent='F'+String(idx+c.offset).padStart(3,'0')+'  /  '+t.toFixed(2)+' s'+(which==='grip'?' · 0.5×':'');
  $('#prev').disabled=idx===0;$('#next').disabled=idx===c.n-1;
  $$('#keyframes button').forEach(b=>b.classList.toggle('on',+b.dataset.frame===idx));
}
function showFrame(k,why) {
  demo.pause();const c=clips[which];
  statusAt(k);requested=idx;
  const key=c.keys.find(a=>a[0]===idx);$('#frameNote').textContent=why||key?.[2]||c.intro;
  const t=(idx+.08)/c.fps;
  if(demo.readyState>0)demo.currentTime=t;
  else {demo.preload='auto'; demo.load();}
}
function clip(name,first=false) {
  which=name;requested=null;const c=clips[name];
  $('#movie').className='movie '+c.layout;
  if(!first){demo.pause();demo.poster='media/'+name+'.jpg';demo.src='media/'+name+'.mp4';demo.preload='metadata';demo.load();}
  demo.setAttribute('aria-label',c.name);
  seek.max=c.n-1;
  $('#keyframes').innerHTML=c.keys.map(([at,label])=>'<button data-frame="'+at+'">'+label+'</button>').join('');
  $$('#keyframes button').forEach(b=>b.onclick=()=>showFrame(+b.dataset.frame));
  $('#frameNote').textContent=c.intro;statusAt(0);
  if(!first)showFrame(0,c.intro);
}
demo.addEventListener('loadedmetadata',()=>{if(requested!==null)demo.currentTime=(requested+.08)/clips[which].fps;});
demo.addEventListener('seeked',()=>{requested=null;statusAt(Math.floor(demo.currentTime*clips[which].fps+.001));});
demo.addEventListener('play',()=>{requested=null;$('#frameNote').textContent=clips[which].intro;});
demo.addEventListener('timeupdate',()=>{if(requested===null)statusAt(Math.floor(demo.currentTime*clips[which].fps+.001));});
seek.oninput=()=>showFrame(+seek.value);
$('#prev').onclick=()=>showFrame(idx-1);$('#next').onclick=()=>showFrame(idx+1);
bind('#videoTabs',b=>clip(b.dataset.clip));clip('warehouse',true);
function goGrip(frame){
 select('#videoTabs',$('[data-clip="grip"]'));clip('grip');showFrame(frame-420);$('#viewer').scrollIntoView({behavior:reduceMotion.matches?'instant':'smooth'});
}
$('#toGrip').onclick=()=>goGrip(525);
const framePath=i=>'media/frames/'+i+((i>=22&&i<=24)||(i>=37&&i<=56)?'.png':'.jpg');
const imageLink=(i,alt,extra='')=>'<button class="zoom" data-image="'+framePath(i)+'" aria-label="放大'+alt+'"><img alt="'+alt+'" loading="lazy" src="'+framePath(i)+'">'+extra+'</button>';
const methods=['真机','代码','WAN 3'];
$('#wrist').innerHTML=methods.map((name,i)=>'<figure>'+imageLink(22+i,'第 46 帧 · '+name+'右腕画面')+'<figcaption><b>'+name+'</b><span>'+['基准','MAE 64.48','MAE 10.94'][i]+'</span></figcaption></figure>').join('');
function shelf(start) {
  const angles=['头部','左腕','右腕'];
  $('#shelf').innerHTML='<div></div>'+angles.map(x=>'<span>'+x+'</span>').join('')+methods.map((m,y)=>'<b>'+m+'</b>'+angles.map((a,x)=>imageLink(start+3*y+x,(start===4?'第 0 帧':'第 85 帧')+' · '+m+' · '+a)).join('')).join('');
}
shelf(4);bind('#shelf-tabs',b=>shelf(+b.dataset.start));
const keys=['真机','代码','WAN 3 木台面','WAN 3 石台面','WAN 3 暖光'], shades=['#566471','#01796b','#e24d19','#6b59bb','#b18712'];
const visible=keys.map(()=>true);
$('#keys').innerHTML=keys.map((name,i)=>'<button data-line="'+i+'" aria-pressed="true"><i class="keydot" style="--c:'+shades[i]+'"></i>'+name+'</button>').join('');
function chart(){
 const el=$('#linegraph'),w=el.clientWidth,h=w>620?278:230,x=i=>30+(w-49)*i/37,y=v=>h-28-v*(h-44)/10;
 let markup='';
 for(let i=0;i<=10;i+=2)markup+='<path d="M30 '+y(i)+'H'+(w-18)+'" stroke="#e5e8e9" stroke-width="1"/><text x="19" y="'+(y(i)+4)+'" text-anchor="end">'+i+'</text>';
 for(let i of (w>620?[0,5,10,15,20,25,30,35]:[0,10,20,30,37]))markup+='<text x="'+x(i)+'" y="'+(h-6)+'" text-anchor="middle">'+i+'s</text>';
 video.curves.forEach(({trend},i)=>{
   if(!visible[i])return;
   markup+='<polyline stroke-width="2.7" fill="none" stroke="'+shades[i]+'" points="'+trend.map((v,j)=>x(j)+','+y(v)).join(' ')+'"/>';
   markup+='<circle fill="'+shades[i]+'" cx="'+x(37)+'" cy="'+y(trend[37])+'" r="3.6"/>';
 });
 el.innerHTML='<svg viewBox="0 0 '+w+' '+h+'" role="img" aria-label="逐秒相邻像素灰度差，木台面与石台面的模型结果随时间升高。">'+markup+'</svg>';
}
new ResizeObserver(chart).observe($('#linegraph'));chart();
$$('#keys button').forEach(b=>b.onclick=()=>{
 const i=+b.dataset.line;
 if(visible.filter(Boolean).length===1&&visible[i])return;
 visible[i]=!visible[i];b.setAttribute('aria-pressed',visible[i]);chart();
});
$('#samples').innerHTML=['来源','6 秒','19 秒','30 秒','37 秒','倍数'].map(x=>'<small>'+x+'</small>').join('')+
  video.curves.map(({key,ratio},i)=>'<b>'+keys[i].replace('WAN 3 ','WAN 3<br>')+'</b>'+key.map((v,j)=>imageLink(37+4*i+j,keys[i]+' · '+[6,19,30,37][j]+' 秒局部','<span>'+v.toFixed(2)+'</span>')).join('')+'<strong>'+ratio.toFixed(2)+'×</strong>').join('');
const pivot=video.pivot;
$('#bars').innerHTML=pivot.map(([n,a,b],i)=>'<button data-i="'+i+'" aria-label="第 '+n+' 帧，修正前 '+a+'，修正后 '+b+' 像素"><i class="before" style="height:'+a*100/90+'%"></i><i class="after" style="height:'+b*100/90+'%"></i>'+(i%2===0?'<span>'+n+'</span>':'')+'</button>').join('');
function pivotAt(i) {
 const [n,a,b]=pivot[i];$('#pivotData').textContent='F'+n+'　'+a.toFixed(2)+' → '+b.toFixed(2)+' px　'+(a>b?'改善':'增大')+' '+Math.abs(a-b).toFixed(2)+' px';
 select('#bars',$$('#bars button')[i]);
}
$$('#bars button').forEach((b,i)=>{b.onmouseenter=b.onfocus=b.onclick=()=>pivotAt(i);});pivotAt(3);
}

$$('video').forEach(v=>v.addEventListener('play',()=>$$('video').forEach(o=>{if(o!==v)o.pause();})));
const box=$('#lightbox');
document.addEventListener('click',ev=>{
 const btn=ev.target.closest('.zoom');
 if (btn){
  const img=box.querySelector('img');img.src=btn.dataset.image;img.alt=btn.querySelector('img').alt;
  box.querySelector('p').textContent=img.alt;box.showModal();
 }
 if(ev.target===box||ev.target.closest('#lightbox button'))box.close();
});
$('#copy').onclick=async()=>{
 const title=$('#copy span');
 try{await navigator.clipboard.writeText($('#copy code').textContent);title.textContent='已复制';}
 catch{const r=document.createRange();r.selectNodeContents($('#copy code'));window.getSelection().removeAllRanges();window.getSelection().addRange(r);title.textContent='已选中';}
 setTimeout(()=>title.textContent='复制',1800);
};
function progress(){
 const limit=document.documentElement.scrollHeight-innerHeight;
 $('#progress').style.width=(scrollY/Math.max(1,limit)*100)+'%';
 let id=scrollY>=limit-3?'#files':['#files','#video','#rua'].find(id=>$(id)?.getBoundingClientRect().top<145);
 $$('nav a').forEach(a=>a.classList.toggle('on',a.hash===id));
}
window.addEventListener('scroll',progress,{passive:true});progress();
