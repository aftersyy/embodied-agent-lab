'use strict';
const {agents}=window.metrics;
const methodNote={
 press:'G03 的底垫为硬垫。E、P 质量相同，纹距分别为 6 mm 和 10 mm，第二次测量纹距即可区分。',
 weigh:'称重 180 g 后留下 E、G、P。按压无法区分 E、P，测纹距无法区分 G、P。',
 scan:'测得 10 mm 后留下 C、G、P。称重无法区分 G、P，按压无法区分 C、G。'
};
function firstChoice(choice) {
  $('#branch').textContent=methodNote[choice];
  const chosen={press:'EP',weigh:'EGP',scan:'CGP'}[choice];
  $$('.samples tbody tr').forEach(row=>row.classList.toggle('selected',chosen.includes(row.cells[0].textContent)));
}
firstChoice('press');bind('#strategy',b=>firstChoice(b.dataset.method));
const diagnoses=[
 '1.691 N 下压入 1.299 mm，符合硬垫特征。E、P 中只有 P 的纹距符合实测值 10.01 mm。',
 '称重后留下 E、G、P。第二次滑动未取得有效纹距，模型提交 G。即使测得 10 mm，仍无法区分 G 和 P。',
 '按压力 0.829 N，低于 1.55 N 的标定下限。模型将无效读数解释为软垫，称得 180 g 后误选 G。',
 '按压结果符合硬垫特征。第二次滑动未取得有效纹距，E 与 P 仍无法区分，模型提交 E。'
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
    e.poster='../media/g03-'+i+'.jpg';e.src='../media/g03-'+i+'.mp4';e.load();e.play().catch(()=>{});
  }
  e.setAttribute('aria-label',m.name+' · G03 本局仿真动作回放');
  $('#steps').innerHTML=m.measure.map(({step,score,receipt})=>'<div><span>步骤 '+String(step).padStart(2,'0')+' · '+score+' 分</span><b class="'+(score<100?'bad':receipt.answer?'good':'')+'">'+explain(receipt)+'</b></div>').join('');
  $('#diagnosis').textContent=diagnoses[i];
  $('#caseJump').href='../reports/logs.html#logs/'+m.case;
}
$('#modelTabs').innerHTML=agents.map((m,i)=>'<button aria-pressed="'+(i===0)+'" data-i="'+i+'" title="'+m.model+'">'+m.name+'</button>').join('');
bind('#modelTabs',b=>caseView(+b.dataset.i,true));caseView(0,false);
