'use strict';
const {agents}=window.metrics;
const methodNote={
 press:'这件是硬垫，按压后剩 E、P。硬垫 E、P 的纹距不同，下一步扫纹。软垫 C、G 的质量不同，下一步称重。两种结果都能解。',
 weigh:'本件重 180 g，还剩 E、G、P，只测一次无法保证分开三件样品。',
 scan:'本件纹距 10 mm，还剩 C、G、P。接下来无论称重还是按压，都可能留下两件。'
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
    e.poster='../media/g03-'+i+'.jpg';e.src='../media/g03-'+i+'.mp4';e.load();e.play().catch(()=>{});
  }
  e.setAttribute('aria-label',m.name+' · G03 本局仿真动作回放');
  $('#steps').innerHTML=m.measure.map(({step,score,receipt})=>'<div><span>步骤 '+String(step).padStart(2,'0')+' · '+score+' 分</span><b class="'+(score<100?'bad':receipt.answer?'good':'')+'">'+explain(receipt)+'</b></div>').join('');
  $('#diagnosis').textContent=diagnoses[i];
  $('#caseJump').href='../reports/logs.html#logs/'+m.case;
}
$('#modelTabs').innerHTML=agents.map((m,i)=>'<button aria-pressed="'+(i===0)+'" data-i="'+i+'" title="'+m.model+'">'+m.name+'</button>').join('');
bind('#modelTabs',b=>caseView(+b.dataset.i,true));caseView(0,false);
