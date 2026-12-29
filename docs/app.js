'use strict';
const $ = selector => document.querySelector(selector);
const $$ = selector => [...document.querySelectorAll(selector)];
const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)');
function select(id, button) {
  $$(id+' button').forEach(b => b.setAttribute('aria-pressed', b === button));
}
function bind(id,fn) {
  for (const b of $$(id+' button')) b.addEventListener('click', () => {select(id,b);fn(b)});
}
function scrollToElement(el) {
  el.scrollIntoView({block:'start',behavior:reduceMotion.matches?'instant':'smooth'});
}
function jumpVideo(video, seconds, start=false) {
  if(!start)video.pause();
  // Use the browser's initial playback position even when metadata has not arrived.
  if(!video.readyState && video.preload==='none')video.preload='auto';
  video.currentTime=seconds;
  if(start)video.play().catch(()=>{});
}
if(document.body.classList.contains('home')){
  // Retain addresses printed in v1 reports and earlier messages.
  const legacy = {'#rua':'rua/index.html','#case':'rua/analysis.html#case','#video':'video/index.html',
    '#viewer':'video/warehouse.html#viewer','#abilities':'rua/results.html#radar'};
  function oldAddress(){if(legacy[location.hash])location.replace(legacy[location.hash])}
  oldAddress();addEventListener('hashchange',oldAddress);
}
$$('video').forEach(v=>{
  v.addEventListener('play',()=>$$('video').forEach(o=>{if(o!==v)o.pause()}));
  v.addEventListener('error',()=>{
    if(!v.error)return;
    const id='warning-'+v.id;
    if(document.getElementById(id))return;
    const err=document.createElement('p');err.id=id;err.className='play-error';
    err.innerHTML='视频载入中断。<button type="button">重新加载</button> 或 <a>单独打开短片 ↗</a>';
    err.querySelector('button').onclick=()=>{v.load();v.play().catch(()=>{});err.remove()};
    err.querySelector('a').href=v.currentSrc||v.src;
    v.insertAdjacentElement('afterend',err);
    v.addEventListener('loadstart',()=>err.remove(),{once:true});
  });
});
const box=$('#lightbox');
document.addEventListener('click',ev=>{
  const btn=ev.target.closest('.zoom');
  if(btn&&box){
    const img=box.querySelector('img');img.src=btn.dataset.image;img.alt=btn.querySelector('img').alt;
    box.querySelector('p').textContent=img.alt;box.showModal();
  }
  if(box&&(ev.target===box||ev.target.closest('#lightbox button')))box.close();
});
if($('#copy')) $('#copy').onclick=async()=>{
 const title=$('#copy span');
 try{await navigator.clipboard.writeText($('#copy code').textContent);title.textContent='已复制'}
 catch{const r=document.createRange();r.selectNodeContents($('#copy code'));window.getSelection().removeAllRanges();window.getSelection().addRange(r);title.textContent='已选中'}
 setTimeout(()=>title.textContent='复制',1800);
};
function progress(){
 const limit=document.documentElement.scrollHeight-innerHeight;
 $('#progress').style.width=(scrollY/Math.max(1,limit)*100)+'%';
 $('nav a[href="#files"]')?.classList.toggle('on',scrollY>=limit-3&&limit>20);
}
window.addEventListener('scroll',progress,{passive:true});
window.addEventListener('resize',progress,{passive:true});progress();
