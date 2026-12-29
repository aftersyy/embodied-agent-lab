'use strict';
const film=$('#film');
$$('button[data-chapter]').forEach(b=>b.onclick=()=>jumpVideo(film,Number(b.dataset.chapter),true));
film.ontimeupdate=()=>$$('button[data-chapter]').forEach((b,i)=>b.classList.toggle('active',film.currentTime>=Number(b.dataset.chapter)&&film.currentTime<[60,152.5,240][i]));

const solo=$('#singleMeasure');
bind('#measurement',button=>{
 const {clip,key,receipt,record}=button.dataset;
 $('#receipt-link').textContent=key+' ↗';
 $('#receipt-link').href='../reports/logs.html#logs/'+record;
 $('#sample-reading').textContent=receipt;
 solo.setAttribute('aria-label',key+' '+button.querySelector('b').textContent+'仿真回放');
 solo.pause();
 if(solo.getAttribute('src')!==clip){solo.src=clip;solo.load()}
 else solo.currentTime=0;
 solo.play().catch(()=>{});
});
if(reduceMotion.matches)solo.loop=false;
