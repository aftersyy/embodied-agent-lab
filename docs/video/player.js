"use strict";
const {video}=window.metrics;
const clips={
 warehouse:{name:'仓储抓瓶九画面对照',fps:30,n:120,offset:0,layout:'',intro:'三行依次为真机、代码生成和 WAN 3。三列依次为头部、左腕和右腕视角。',keys:[
  [0,'F000 · 货架','代码渲染中的货架层牌共用三维坐标。WAN 3 分路编辑后缺少稳定的共同标记。'],
  [46,'F046 · 遮挡','右腕背景被完全遮挡。代码生成画面中的瓶身倾角和反光与真机有差异。'],
  [85,'F085 · 抬起','夹爪提起后，重建场景中 A2-03 的投影在右腕画面内移动较大，左腕变化较小。'],
  [115,'F115 · 输出尾帧','真机和代码版止于 F114。F115 至 F119 为 WAN 3 的额外输出，没有对应的真机动作记录。']]},
 breakfast:{name:'早餐真机、代码与 WAN 3 同步对照',fps:30,n:1173,offset:0,layout:'wide',intro:'从左到右为真机、代码和 WAN 3 面包店。三路按时间戳对齐。真机与代码在 38.10 秒后保持末帧。',keys:[
  [180,'6 s · 台面','餐盘左侧为固定的纹理取样区域。第 6 秒的局部灰度差作为各路基准。'],
  [570,'19 s · 倒水','透明壶壁、液面和腕部姿态随倾倒变化。单目拟合无法唯一还原手腕角度。'],
  [900,'30 s · 装盘','操作进入吐司装盘阶段，后续以右夹爪经过检测区的时刻比较三路时序。'],
  [1073,'35.77 s · 代码过线','代码版右夹爪先经过检测区，比原片早 3 帧。'],
  [1076,'35.87 s · 真机过线','原片的过线基准是第 1,076 帧，此时 WAN 3 的右夹爪还未过线。'],
  [1096,'36.51 s · WAN 3 过线','WAN 3 源视频第 1,093 帧的时间戳为 36.508 秒。此处显示覆盖该事件的首个 30 fps 合成帧。'],
  [1110,'37 s · 台面','WAN 3 木台面版本的局部灰度差为第 6 秒的 4.45 倍，代码版为 0.96 倍。']]},
 grip:{name:'左夹爪抓壶半速回放',fps:15,n:430,offset:420,layout:'grip',intro:'半速逐帧播放。左上是真机，右上是修正后，左下是修正前，右下是从壶柄背面渲染的辅助机位。',keys:[
  [70,'F490 · 伸入','右下辅助视角显示内侧夹指进入壶柄与壶身之间，外侧夹指仍张开。'],
  [105,'F525 · 闭合','从 F524 开始保持壶和夹爪的相对姿态。左下旧版壶体已移动，夹指还没有对准。'],
  [165,'F585 · 倾倒','修正版在倾倒时固定夹爪与壶的相对位姿。刚性约束不能验证真实摩擦力。'],
  [365,'F785 · 松开','F785 起解除握持约束，夹指退出。背面视角显示壶柄与夹指的相对位置。']]},
 head:{name:'头部 · 室内重建与两种仓库换景',fps:30,n:115,offset:0,file:'comparisons/head',intro:'上排为真机和室内重建。下排为代码生成的仓库和 WAN 3 的编辑结果。',keys:[
  [0,'F000 · 起始','上排保留原场景，料箱位置和瓶身姿态可与真机逐项对照。'],
  [43,'F043 · 闭合指令','当前开度为 1.000，指令为 0.870，下一帧的实测开度才变为 0.870。'],
  [46,'F046 · 抓瓶','右上为室内重建，左下为仓库重建。瓶身偏差在室内重建时已经出现。'],
  [85,'F085 · 提起','机械臂抬起，头部机位保持固定，腕部机位随机械臂移动。']]},
 wrist:{name:'右腕 · 遮挡与前景修正',fps:30,n:115,offset:0,file:'comparisons/wrist',intro:'上排为真机与仓库重建。下排为 WAN 3 与保留前景后的修正。第 34–56 帧中，料箱与瓶子完全遮挡背景。',keys:[
  [0,'F000 · 可见背景','料箱边缘外的可见背景可用于检查实际替换范围。'],
  [34,'F034 · 遮挡开始','右腕视野被料箱与瓶子完全占据，前景保留版本从本帧起使用真机画面。'],
  [46,'F046 · 瓶身细节','右下为保留真机前景的版本，在完全遮挡的 23 帧中平均绝对差为 1.82。'],
  [56,'F056 · 遮挡结束','本帧为统计区间的末帧。背景重新出现的相邻帧需单独核验前景边界。']]},
 pair:{name:'早餐 · Blender 原场景与面包店重建',fps:30,n:1143,offset:0,file:'comparisons/pair',intro:'左为原场景重建，右为面包店重建。两版使用同一段拟合运动，环境与材质不同。',keys:[
  [180,'6 s · 初始台面','左右两版的餐盘、吐司和玻璃壶采用相同的场景坐标。'],
  [525,'F525 · 抓壶','夹指合拢后，壶和夹爪保持固定相对位姿。抓壶纠错片段保留了修正前后的版本。'],
  [570,'19 s · 倾倒','倾倒时，壶壁反光、液面和手腕遮挡会随视角和光照变化。'],
  [1073,'35.77 s · 装盘','右夹爪经过检测区。两版采用同一段由单目图像拟合的运动。']]},
 variations:{name:'早餐 · 真机和三种 WAN 3 编辑',fps:30,n:1173,offset:0,file:'comparisons/variations',intro:'左上是真机，右上是面包店木台面。左下为冷光石台面，右下只调暖光。按时间戳同步，原片结束后留黑。',keys:[
  [180,'6 s · 台面基准','餐盘左侧的固定区域为台面样本。各版本用第 6 秒的局部灰度差作为基准。'],
  [570,'19 s · 透明壶','壶壁折射与液面高光随倾角变化。颜色和材质也会影响像素测量结果。'],
  [900,'30 s · 吐司','木台面和石台面上出现深色细纹，右下仅调整暖光的版本变化较小。'],
  [1076,'35.87 s · 真机过线','左上原片的右夹爪经过检测区，三种编辑均未到达同一位置。'],
  [1096,'36.51 s · 三版过线','三条编辑视频的过线时间均为 36.508 秒。这里显示 30 fps 合成画面，按时间戳定位。'],
  [1110,'37 s · 台面纹理','与各自 6 秒位置比较，木台面、石台面、仅暖光三版的纹理指标依次为 4.45、4.55、1.17 倍。']]}
};
const ratios={head:'1286/1128',warehouse:'1800/1352',wrist:'1286/1064',breakfast:'1920/604',pair:'1606/692',variations:'1320/1188',grip:'1304/1176'};
const demo=$('#demo'),seek=$('#seek'),inspector=$('#inspectFrame'),canvas=inspector.querySelector('canvas');
const tabs=$$('#videoTabs button');
const first=tabs[0].dataset.clip;
let which=null, idx=0, requested=null;
function statusAt(k){
  const c=clips[which];idx=Math.max(0,Math.min(c.n-1,k));
  seek.value=idx;
  const frame=idx+c.offset;
  $('#clock').textContent='F'+String(frame).padStart(3,'0')+'  /  '+(frame/30).toFixed(2)+' s'+(which==='grip'?' · 0.5×':'');
  seek.setAttribute('aria-valuetext',$('#clock').textContent);
  $('#prev').disabled=idx===0;$('#next').disabled=idx===c.n-1;
  $$('#keyframes button').forEach(b=>b.classList.toggle('on',+b.dataset.frame===idx));
}
function applySeek(){
  if(requested===null||!demo.readyState)return;
  const t=(requested+.08)/clips[which].fps;
  if(Math.abs(demo.currentTime-t)<.0005&&!demo.seeking){requested=null;return}
  demo.currentTime=t;
}
function showFrame(k,why) {
  demo.pause();const c=clips[which];
  statusAt(k);requested=idx;
  const key=c.keys.find(a=>a[0]===idx);
  $('#frameNote').textContent=why||key?.[2]||c.intro;
  applySeek();
}
function updateLink(){
  history.replaceState(null,'','#'+which+'-f'+(idx+clips[which].offset));
}
function clip(name,at=0,initial=false,explain=true) {
  const tab=tabs.find(b=>b.dataset.clip===name);
  if(!tab)return;
  select('#videoTabs',tab);
  const c=clips[name];
  if(which!==name){
    demo.pause();which=name;requested=null;
    $('#movie').style.setProperty('--aspect',ratios[name]);
    $('#inspect').disabled=true;
    const path='../media/'+(c.file||name);
    if(!initial||name!==first){
      demo.poster=path+'.jpg';demo.src=path+'.mp4';demo.load();
    }
    demo.setAttribute('aria-label',c.name);
    seek.max=c.n-1;
    $('#keyframes').innerHTML=c.keys.map(([k,label])=>'<button data-frame="'+k+'">'+label+'</button>').join('');
    $$('#keyframes button').forEach(b=>b.onclick=()=>{showFrame(+b.dataset.frame);updateLink()});
  }
  showFrame(at,explain?c.intro:null);
  if(demo.readyState>=2&&!demo.seeking)$('#inspect').disabled=false;
}
function openFrame(target,replace=true){
  const m=target.match(/^([a-z]+)(?:-f(\d+))?$/);
  if(!m||!tabs.some(b=>b.dataset.clip===m[1]))return false;
  const c=clips[m[1]];
  const frame=m[2]!==undefined?+m[2]-c.offset:(m[1]==='grip'?105:0);
  clip(m[1],frame,which===null,m[2]===undefined&&m[1]!=='grip');
  if(replace)updateLink();
  scrollToElement($('#viewer'));return true;
}
demo.addEventListener('loadedmetadata',applySeek);
demo.addEventListener('loadeddata',()=>{$('#inspect').disabled=demo.seeking;});
demo.addEventListener('seeking',()=>{$('#inspect').disabled=true});
demo.addEventListener('seeked',()=>{
  if(demo.seeking)return;
  const k=Math.floor(demo.currentTime*clips[which].fps+.001);
  requested=null;statusAt(k);$('#inspect').disabled=false;
});
demo.addEventListener('play',()=>{requested=null;$('#frameNote').textContent=clips[which].intro});
demo.addEventListener('timeupdate',()=>{if(requested===null)statusAt(Math.floor(demo.currentTime*clips[which].fps+.001))});
seek.oninput=()=>showFrame(+seek.value);
seek.onchange=updateLink;
$('#prev').onclick=()=>{showFrame(idx-1);updateLink()};
$('#next').onclick=()=>{showFrame(idx+1);updateLink()};
tabs.forEach(b=>b.onclick=()=>{clip(b.dataset.clip);updateLink()});
$$('[data-jump]').forEach(a=>a.onclick=e=>{
 if(e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;
 e.preventDefault();openFrame(a.dataset.jump);
});
if(!openFrame(location.hash.slice(1),false))clip(first,0,true);
window.addEventListener('hashchange',()=>openFrame(location.hash.slice(1),false));
// Preserve the full comparison and allow pan or fit on a narrow screen.
function fitFrame(fit){
  inspector.classList.toggle('fit',fit);
  $('#zoomScale').textContent=fit?'查看原尺寸':'适应窗口';
}
$('#inspect').onclick=()=>{
  if(demo.readyState<2||demo.seeking)return;
  demo.pause();
  canvas.width=demo.videoWidth;canvas.height=demo.videoHeight;
  canvas.getContext('2d').drawImage(demo,0,0);
  $('#zoomTitle').textContent=clips[which].name+' · F'+(idx+clips[which].offset);
  fitFrame(false);
  inspector.showModal();
  inspector.querySelector('section').scrollTo(0,0);
};
$('#zoomScale').onclick=()=>fitFrame(!inspector.classList.contains('fit'));
$('#closeFrame').onclick=()=>inspector.close();
inspector.onclick=ev=>{if(ev.target===inspector)inspector.close()};

// Keep the entire comparison visible when a frame is paused.
const screenToggle=$('#full'),playToggle=$('#playVideo'),speedToggle=$('#speed');
let half=false;
function updatePlayLabel(){
  const text=demo.ended?'重播':demo.paused?'播放':'暂停';
  playToggle.setAttribute('aria-label',text);
  playToggle.textContent=(demo.paused?'▶ ':'Ⅱ ')+text;
}
function updateRate(){
  demo.playbackRate=half?.5:1;
  speedToggle.setAttribute('aria-pressed',half);
  speedToggle.textContent=half?'正常速度':'慢放';
}
function activate(){
  if(!demo.paused){demo.pause();return}
  if(demo.ended||idx===clips[which].n-1)demo.currentTime=0;
  demo.play().catch(e=>{if(e.name!=='AbortError')demo.controls=true;});
}
demo.controls=false;
demo.tabIndex=0;
demo.setAttribute('aria-keyshortcuts','Space ArrowLeft ArrowRight');
playToggle.onclick=activate;
speedToggle.onclick=()=>{half=!half;updateRate()};
demo.addEventListener('loadedmetadata',updateRate);
demo.addEventListener('click',()=>{if(!demo.controls)activate()});
demo.addEventListener('keydown',e=>{
  if(demo.controls)return;
  if([' ','Enter','ArrowLeft','ArrowRight'].includes(e.key)){
    e.preventDefault();
    if(e.key==='ArrowRight'||e.key==='ArrowLeft'){
      showFrame(idx+(e.key==='ArrowRight'?1:-1));updateLink();
    }else activate();
  }
});
for(const e of ['play','pause','ended','emptied'])demo.addEventListener(e,updatePlayLabel);
if(!demo.requestFullscreen&&!demo.webkitEnterFullscreen)screenToggle.hidden=true;
screenToggle.onclick=async()=>{
  demo.controls=true;
  try{
    if(demo.requestFullscreen)await demo.requestFullscreen();
    else demo.webkitEnterFullscreen();
  }catch{
    demo.controls=false;
    if(!$('#inspect').disabled)$('#inspect').click();
  }
};
document.addEventListener('fullscreenchange',()=>{demo.controls=document.fullscreenElement===demo});
demo.addEventListener('webkitendfullscreen',()=>{demo.controls=false});
updatePlayLabel();updateRate();
