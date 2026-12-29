'use strict';
const pathsForTraining=[
  ['先保留实测状态，逐段核对动作','仓储有同步关节状态，先用实测状态回放，锁定前景后再改背景。','WAN 3 额外的 5 帧没有状态可配。早餐缺少同步关节记录，两类生成画面都不能直接当作真机动作标签。','逐机位检查闭合、提起与释放，用独立视角核对接触。未通过的区间单独标记。','warehouse.html#head-f43','comparisons/head','回看 F043 的闭合命令'],
  ['优先保留物体清晰、形态稳定的片段','WAN 3 可以快速试不同材质和厨房背景。只调暖光的版本可作为轻量视觉变化的候选。','台面纹理较稳定也有 0.64 秒事件偏差。保留给单帧识别时移除原动作标签，排除形态改变和遮挡失真的画面。','复查物体边缘、数量和跨帧身份，用独立真机图像验证识别收益。','breakfast.html#variations-f1110','comparisons/variations','检查 37 秒的纹理变化'],
  ['把失败、修改与复测放在同一条记录里','保留抓壶旧版、穿插位置、修改后的约束和 15 帧转轴偏差。用背面视角检查内外夹指的位置。','修正后 F470 与 F610 的偏差仍增大。把这两帧作为下一次改动的回归样例，避免被平均数遮住。','补充未参与拟合的独立视角，以及力和滑移数据，再检查几何约束是否符合真实接触。','breakfast.html#grip-f525','grip','回看抓壶修正前后']
];
function choosePurpose(i){
  const [title,keep,hold,check,url,poster,link]=pathsForTraining[i];
  $('#decisionTitle').textContent=title;
  [keep,hold,check].forEach((copy,j)=>{
    const label=document.createElement('b');
    label.textContent=['先保留','暂缓使用','补充验证'][j];
    $(['#keep','#hold','#check'][j]).replaceChildren(label,copy);
  });
  $('.decision img').src='../media/'+poster+'.jpg';
  $('.decision img').alt=link;
  $('.decision figure span').textContent=link+' ↗';
  $('#evidenceLink span').textContent=link;
  $('#evidenceLink').href=$('.decision figure a').href=url;
}
bind('#goals',b=>choosePurpose($$('#goals button').indexOf(b)));
choosePurpose(0);
