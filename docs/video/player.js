"use strict";
const {video}=window.metrics;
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
  [365,'F785 · 松开','F785 起解除握持约束，夹指退出。用背面视角复核壶柄是否与夹指穿插。']]},
 head:{name:'头部 · 从室内重建到两种仓库换景',fps:30,n:115,offset:0,file:'comparisons/head',intro:'左上是真机，右上是室内重建。下排为代码仓库和 WAN 3。先看瓶身与料箱，再到「三机位对照」检查货架。',keys:[
  [0,'F000 · 起始','比较左上和右上，查看原场景中料箱的位置、瓶子数量与摆放。'],
  [43,'F043 · 闭合指令','当前观测仍为张开，控制器此时收到新的闭合命令。前进一帧，才是命令执行后的状态。'],
  [46,'F046 · 抓瓶','对照右上的室内重建与左下的换景版，瓶身与真机的偏差在室内重建时就已出现。'],
  [85,'F085 · 提起','机械臂正在提起。切到三机位，比较头部与双腕视野的变化。']]},
 wrist:{name:'右腕 · 遮挡与前景修正',fps:30,n:115,offset:0,file:'comparisons/wrist',intro:'上排是真机与仓库重建。下排为 WAN 3 与保留前景后的修正。留意第 34–56 帧，画面里已经没有背景。',keys:[
  [0,'F000 · 可见背景','比较料箱边缘外的区域。只有背景可见时，才需要评价背景的实际替换效果。'],
  [34,'F034 · 遮挡开始','右腕视野开始全部被料箱与瓶子占据。这时应该尽量保留原像素。'],
  [46,'F046 · 瓶身细节','比较瓶子倾角、瓶盖和反光。右下保留真机前景，在完全遮挡的 23 帧上平均绝对差为 1.82。'],
  [56,'F056 · 遮挡结束','这是选定区间的最后一帧。向后检查背景重新进入视野时的边界。']]},
 pair:{name:'早餐 · Blender 原场景与面包店重建',fps:30,n:1143,offset:0,file:'comparisons/pair',intro:'左为原场景重建，右为面包店重建。两边共用一段拟合运动。对照壶柄、夹指和餐盘，检查更换背景后是否仍能复用这一段动作。',keys:[
  [180,'6 s · 初始台面','从原工作台变成面包店，比较餐盘、吐司和玻璃壶在两边的位置。'],
  [525,'F525 · 抓壶','夹指合拢后，壶和夹爪保持固定相对位姿。切换「抓壶纠错」观察修正前后。'],
  [570,'19 s · 倾倒','两边使用同一套运动。比较透明边缘、液面和手腕遮挡是否随换景改变。'],
  [1073,'35.77 s · 装盘','右夹爪经过检测带。这是一段由单目图像拟合的运动，不能直接当作真机关节标签。']]},
 variations:{name:'早餐 · 真机和三种 WAN 3 编辑',fps:30,n:1173,offset:0,file:'comparisons/variations',intro:'左上是真机，右上是面包店木台面。左下为冷光石台面，右下只调暖光。按时间戳同步，原片结束后留黑。',keys:[
  [180,'6 s · 台面基准','记住餐盘左侧的纹路。每个版本都用自己的 6 秒窗口作为基准。'],
  [570,'19 s · 透明壶','看液面、壶身反光和壶柄。颜色与材质变化也会影响局部的像素测量。'],
  [900,'30 s · 吐司','留意木台面和石台面上新增的深色细纹。右下只改暖光，便于对照。'],
  [1076,'35.87 s · 真机过线','左上原片的右夹爪经过检测带，三种编辑均未到达同一位置。'],
  [1096,'36.51 s · 三版过线','三条编辑视频的过线时间均为 36.508 秒。这里显示 30 fps 合成画面，按时间戳定位。'],
  [1110,'37 s · 再看台面','与各自 6 秒位置比较，木台面、石台面、仅暖光三版的纹理指标依次为 4.45、4.55、1.17 倍。']]}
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
