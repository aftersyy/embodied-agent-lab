const framePath=i=>'../media/frames/'+i+((i>=22&&i<=24)||(i>=37&&i<=56)?'.png':'.jpg');
const imageLink=(i,alt,extra='')=>'<button class="zoom" data-image="'+framePath(i)+'" aria-label="放大'+alt+'"><img alt="'+alt+'" loading="lazy" src="'+framePath(i)+'">'+extra+'</button>';
const methods=['真机','代码生成','WAN 3'];
function shelf(start) {
  const coords=start===4?['(478, 35)','(459, 33)']:['(482, 25)','(435, 138)'];
  $('#position').innerHTML='<b>A2-03　/　F'+(start===4?'000':'085')+'</b><span>左腕 '+coords[0]+'</span><span>右腕 '+coords[1]+'</span>';
  const angles=['头部','左腕','右腕'];
  $('#shelf').innerHTML='<div></div>'+angles.map(x=>'<span>'+x+'</span>').join('')+methods.map((m,y)=>'<b>'+m+'</b>'+angles.map((a,x)=>imageLink(start+3*y+x,(start===4?'第 0 帧':'第 85 帧')+' · '+m+' · '+a)).join('')).join('');
}
shelf(4);bind('#shelf-tabs',b=>shelf(+b.dataset.start));
