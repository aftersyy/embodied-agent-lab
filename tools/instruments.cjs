// Render only the sequence of published readings, never an inferred robot path.
const fs=require('node:fs'), path=require('node:path'), {spawn}=require('node:child_process');
const {once}=require('node:events'), {chromium}=require('playwright');
const [spec,directory]=process.argv.slice(2);
const examples=JSON.parse(fs.readFileSync(spec,'utf8'));

function draw({task,run,model,t}){
  const canvas=document.querySelector('canvas'), c=canvas.getContext('2d');
  const WHITE='#f6faf9',GRAY='#a4b2bb',LINE='#364950',ORANGE='#ff895b',TEAL='#52d3b0',BG='#132328';
  const text=(x,y,s,col=WHITE,size=28,weight=500,align='left')=>{
    c.fillStyle=col;c.font=weight+' '+size+'px "PingFang SC","Microsoft YaHei",sans-serif';
    c.textAlign=align;c.fillText(s,x,y);
  };
  function rect(x,y,w,h,color,rad=0){
    c.fillStyle=color;c.beginPath();c.roundRect(x,y,w,h,rad);c.fill();
  }
  function line(x,y,x2,y2,color,width=2){
    c.beginPath();c.moveTo(x,y);c.lineTo(x2,y2);c.lineWidth=width;c.strokeStyle=color;c.stroke();
  }
  function marker(x,y,r,col){
    c.fillStyle=col;c.beginPath();c.arc(x,y,r,0,Math.PI*2);c.fill()
  }
  const n=run.events.findLastIndex(e=>e.at<=t+.00001);
  const e=run.events[n], u=(t-e.at)/1.8, pulse=Math.min(1,Math.max(u,0)*2);
  const revealed=run.events.slice(0,n+1), done=n===run.events.length-1;
  rect(0,0,1040,640,BG);
  for(let x=24;x<1040;x+=23)for(let y=12;y<640;y+=23)marker(x,y,1.05,'#26393f');
  text(44,61,task==='D9'?'D9   /   装配验收     SHIFT–57':'D10   /   皮革签样匹配     R053',WHITE,28,600);
  text(995,61,model+'     '+String(n+1).padStart(2,'0')+'  /  0'+run.events.length,TEAL,26,600,'right');
  line(44,89,996,89,LINE);
  if(task==='D9'){
    text(50,138,'保持压深   /   mm',GRAY,25);
    const x=f=>100+(f-1)*386,y=d=>458-(d-1)*360;
    for(const d of [1,1.25,1.50,1.72]){
      c.setLineDash(d>=1.5?[9,7]:[]);
      const col=d===1.5?ORANGE:d===1.72?TEAL:GRAY;
      line(97,y(d),910,y(d),d>=1.5?col:LINE,1.8);c.setLineDash([]);
      text(87,y(d)+8,d.toFixed(2),col,22,500,'right');
      if(d>=1.5) text(992,y(d)-11,d===1.5?'试压上限':'装配目标',col,22,500,'right');
    }
    for(const f of [1.25,1.85,2.6,3]){
      line(x(f),167,x(f),458,'#32474e',1.3);text(x(f),491,f.toFixed(2),GRAY,23,550,'center');
    }
    text(995,491,'力 / N',GRAY,23,500,'right');
    const pairs=revealed.map(a=>a.reading).filter(a=>a.force_N);
    if(!pairs.length) {
      rect(342,312,360,99,'#233e44',10);
      text(522,356,'工位 A   ·   节距 10 mm',WHITE,26,600,'center');
      text(522,391,'与工单要求相符',TEAL,22,500,'center')
    }
    if(new Set(pairs.map(p=>p.force_N)).size>=2){
      line(x(1.25),y(1.19),x(1.85),y(1.391),TEAL,4);
      if(done){
        c.setLineDash([10,7]);line(x(1.85),y(1.391),x(2.832),y(1.72),TEAL,3);c.setLineDash([]);
        marker(x(2.832),y(1.72),9,TEAL);text(x(2.832)-14,y(1.72)-17,'装配 2.832 N',TEAL,24,650,'right');
      }
    }
    pairs.forEach((pair,i)=>{
      const px=x(pair.force_N),py=y(pair.depth_mm);
      if(i===pairs.length-1&&!done) marker(px,py,12+18*pulse,'#ff956430');
      marker(px,py,9,ORANGE);
      text(px,py-22,pair.depth_mm.toFixed(3),WHITE,25,600,'center');
    });
    if(pairs.length>=2&&pairs[0].force_N===pairs.at(-1).force_N)
      text(x(1.25)+24,y(1.19)+11,'相同读数 ×2',ORANGE,24,550)
  }else{
    text(46,147,'签样    X  0.59     Y  0.56',WHITE,32,600);
    text(995,146,'滑动阻力 / 法向力',GRAY,24,500,'right');
    for(let i=0;i<3;i++){
      const x=46+i*323,slot='UVW'[i],on=done?slot==='V':slot===e.reading.slot;
      rect(x,187,299,274,on?'#20524c':'#23363b',16);
      rect(x+19,206,51,45,on?TEAL:'#3b5359',9);
      text(x+44,238,slot,on?BG:WHITE,28,650,'center');
      for(const [j,ax] of ['X','Y'].entries()){
        const y=300+j*82;
        const v=revealed.find(s=>s.reading.slot===slot&&s.reading.axis===ax)?.reading.ratio;
        const active=on&&!done&&e.reading.axis===ax;
        text(x+25,y,ax,GRAY,26);text(x+270,y,v?v.toFixed(2):'—',active?ORANGE:WHITE,32,600,'right');
        rect(x+26,y+20,248,6,'#3b5156',3);
        if(v)rect(x+26,y+20,248*v/.75*(active?1-Math.pow(1-pulse,3):1),6,active?ORANGE:TEAL,3);
        const ref=x+26+248*(ax==='X'?.59:.56)/.75;
        line(ref,y+13,ref,y+33,WHITE,2);
      }
    }
    text(48,503,'白线代表签样读数，横线表示尚未查询。',GRAY,23);
  }
  line(44,531,996,531,LINE);
  text(47,586,e.label,ORANGE,31,620);
  text(992,586,e.value,WHITE,30,600,'right');
  rect(0,634,1040,6,LINE);rect(0,634,1040*(t+.05)/run.duration,6,TEAL);
  return canvas.toDataURL('image/jpeg',.94).split(',')[1];
}
(async()=>{
  const browser=await chromium.launch({channel:'chromium',headless:true});
  try{
    const page=await browser.newPage();
    await page.setContent('<canvas width="1040" height="640"></canvas>');
    const fps=15;
    for(const {task,models} of examples){
      for(const [i,run] of models.entries()){
        const name=path.join(directory,run.video);
        const proc=spawn(process.env.FF||'ffmpeg',['-loglevel','error','-y','-f','image2pipe','-r',String(fps),'-vcodec','mjpeg','-i','pipe:0','-an','-vcodec','libx264','-crf','20','-threads','4','-pix_fmt','yuv420p','-movflags','+faststart',name+'.mp4'],{stdio:['pipe','ignore','inherit']});
        const finish=once(proc,'close');
        const frames=Math.round(run.duration*fps);
        for(let f=0;f<frames;f++){
          const data=await page.evaluate(draw,{task,run,model:['GPT','Kimi','DeepSeek','Qwen'][i],t:f/fps});
          const b=Buffer.from(data,'base64');
          if(f===frames-7)fs.writeFileSync(name+'.jpg',b);
          if(!proc.stdin.write(b))await once(proc.stdin,'drain');
        }
        proc.stdin.end();
        const [code]=await finish;if(code!==0)throw new Error('FFmpeg failed');
        console.log(run.video,frames,'frames');
      }
    }
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
