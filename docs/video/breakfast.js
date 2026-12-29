const framePath=i=>'../media/frames/'+i+((i>=22&&i<=24)||(i>=37&&i<=56)?'.png':'.jpg');
const imageLink=(i,alt,extra='')=>'<button class="zoom" data-image="'+framePath(i)+'" aria-label="放大'+alt+'"><img alt="'+alt+'" loading="lazy" src="'+framePath(i)+'">'+extra+'</button>';
const methods=['真机','代码','WAN 3'];
const keys=['真机','代码生成','WAN 3 木台面','WAN 3 石台面','WAN 3 暖光'], shades=['#566471','#01796b','#e24d19','#6b59bb','#b18712'];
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
$$('#bars button').forEach((b,i)=>{
 b.onmouseenter=b.onfocus=()=>pivotAt(i);
 b.onclick=()=>{pivotAt(i);openFrame('grip-f'+pivot[i][0]);};
});
pivotAt(3);
$('#toGrip').onclick=()=>openFrame('grip-f525');
