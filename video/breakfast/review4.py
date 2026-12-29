from pathlib import Path
import os
def publish():
 s=Path('metals/review.html').read_text()
 css="""
 #views[hidden],#clips[hidden]{display:none}
 #views{position:absolute;inset:0;display:grid;place-content:center;gap:6px;grid-template-columns:var(--big) var(--big) var(--little);grid-template-rows:1fr 1fr;padding:8px 5px}
 #views.duo{grid-template-columns:repeat(2,var(--big))}
 #views.one{grid-template-columns:var(--big)}
 #views figure{margin:0;min-height:0;align-self:center;background:#142126;overflow:hidden;border-radius:4px;position:relative}
 #views figure.big{grid-row:1/3}
 #views figure.minor{grid-column:3;align-self:end} #views figure.minor:last-child{align-self:start}
 #views figcaption{height:29px;display:flex;align-items:center;gap:8px;background:#142126;padding:0 12px;font-size:13px;color:#d8e2e7;white-space:nowrap}
 #views figure.minor figcaption{height:22px;font-size:12px}
 #views figcaption:before{content:"";height:12px;width:3px;border-radius:3px;background:currentColor}
 #views .new figcaption{color:#92e5cf}
 #views .other figcaption{color:#f1c387}
 #views .old figcaption{color:#b1babb}
 #views canvas{display:block;width:100%;height:auto;cursor:pointer}
 .stage.montage video{opacity:0;pointer-events:none}
 #clips{display:flex;align-items:center;justify-content:center;padding:6px;background:#101619;gap:4px;flex-wrap:wrap}
 #clips button{font-size:12px;padding:5px 12px;color:#afbdc4}
 #clips button[aria-pressed=true]{background:#263f3c;color:#9ae5cc}
 .stage.montage{height:clamp(260px,calc(100dvh - 310px),1080px)}
 :fullscreen .stage.montage{height:0}
 @media(max-width:700px){
 .stage.montage{height:clamp(183px,calc(44vw + 32px),370px)}
 .stage.zoom{height:clamp(230px,calc(75vw + 25px),535px)}
 #views figcaption{font-size:11px;padding-left:6px;height:23px}
 #views figure.minor figcaption{font-size:10px;padding-left:4px;height:17px}
 #clips button{font-size:12px;padding:5px}
 #views{gap:3px;padding:3px}
 }
 """
 dom='<div id="views" hidden></div>'
 clips='<div id="clips" hidden aria-label="放大对照画面"></div>'
 js="""
const stage=document.querySelector('.stage');
const panels=[['真机原片','ref',8,50],['新版还原','new',656,50],['上一版','old',8,612],['壶柄背面','other',656,612]];
const modes=[['全部机位',[0,1,3,2]],['原片与新版',[0,1]],['新旧对比',[2,1]],['新版与背面',[1,3]],['放大背面',[3]]];
let mode=innerWidth<=700?1:0, canvases=[],seen=-1;
function fitPanels(){
 if(index!==0)return;
 const w=stage.clientWidth-12,h=stage.clientHeight-18;
 const count=modes[mode][1].length;
 const big=Math.max(1,Math.floor(Math.min((w-6*(count===4?2:count-1))/(count===4?2.5:count),(h-30)*1.25)));
 $('views').style.setProperty('--big',big+'px');
 $('views').style.setProperty('--little',Math.floor(Math.min(big*.5-13,(h*.5-24)*1.25))+'px');
}
new ResizeObserver(fitPanels).observe(stage);
function displayViews(){
 if(index!==0||v.readyState<2||v.seeking||v.videoWidth!==1304||seen===v.currentTime)return;
 for(const [ctx,x,y] of canvases)ctx.drawImage(v,x,y,640,512,0,0,640,512);
 seen=v.currentTime;
}
function chooseView(n){
 mode=n;seen=-1;
 for(const [k,b] of Array.from($('clips').children).entries())b.setAttribute('aria-pressed',n===k);
 const wrap=$('views'), ids=modes[mode][1];canvases=[];
 wrap.replaceChildren();wrap.className=ids.length===1?'one':ids.length===2?'duo':'';
 stage.classList.toggle('zoom',ids.length===1&&index===0);
 ids.forEach((num,i)=>{
  const [title,cls,x,y]=panels[num],fig=document.createElement('figure'),c=document.createElement('canvas'),t=document.createElement('figcaption');
  t.textContent=title;fig.className=cls+(i<2?' big':' minor');c.width=640;c.height=512;
  c.onclick=toggle;c.setAttribute('aria-label',title);c.title='单击播放或暂停';fig.append(t,c);wrap.append(fig);
  canvases.push([c.getContext('2d',{alpha:false}),x,y]);
 });
 fitPanels();displayViews();
}
modes.forEach(([name],i)=>{const b=document.createElement('button');b.textContent=name;b.onclick=()=>chooseView(i);$('clips').append(b)});
v.addEventListener('seeked',displayViews);
"""
 s=s.replace('</style>',css+'</style>').replace('<div id="message"',dom+'<div id="message"').replace('<div class="console">',clips+'<div class="console">').replace('function paint(f){',js+'\nfunction paint(f){')
 s=s.replace('function sync(){','function sync(){\n displayViews();')
 s=s.replace("lo=i===0?420:0;hi=i===0?849:1142;",'''stage.classList.toggle('montage',i===0);$('clips').hidden=$('views').hidden=i!==0;
 if(i===0)chooseView(mode);else stage.classList.remove('zoom');
 lo=i===0?420:0;hi=i===0?849:i===4?1172:1142;''')
 s=s.replace('frame=420,left=420','frame=490,left=420').replace("[468,'接近壶柄'],[523,'夹紧壶柄']","[490,'伸入壶柄'],[520,'开始合拢'],[525,'夹住壶柄']").replace("[755,'放回水壶'],[792,'松开夹爪']","[758,'放回水壶'],[790,'松开壶柄'],[820,'退出']")
 s=s.replace('从左至右为真机原片、旧版代码、新版代码。帧号与时间对应原片。','背面为同一 3D 动作的辅助机位。帧号和时间按原片标记。').replace(":'帧号与时间对应真机原片。'",":i===4?'按播放时间对齐。38.10 秒后，原片与代码画面停留至模型片段结束。':'帧号与时间对应真机原片。'")
 s=s.replace("if(index===0)","if(index===0)").replace('max-width:1330px','max-width:1630px')
 s=s.replace('机器人做早餐<span>抓取复核','机器人做早餐<span>左手抓壶').replace('机器人做早餐 · 抓取复核','机器人做早餐 · 左手抓壶')
 out=Path(os.environ['OUT4'])/'抓取逐帧对照.html';out.write_text(s)
if __name__=='__main__':publish()
