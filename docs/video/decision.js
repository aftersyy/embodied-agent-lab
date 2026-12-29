'use strict';
const pathsForTraining=[
 ['机器人状态与动作监督','仓储视频具备同步关节状态。按实测状态回放后，逐段核验相机标定、时序与夹持接触。','WAN 3 多出的 5 帧缺少真机状态。早餐缺少同步关节记录，两种生成结果均不能直接沿用真机动作标签。','用独立机位核对接触、提起和释放时刻，动作错位片段校正后重新验收。','warehouse.html#head-f43','comparisons/head','F043 夹爪状态与闭合指令'],
 ['目标识别与视觉增强','物体类别、数量和操作语义保持一致的画面可用于目标识别。WAN 3 的不同场景和光照版本可增加外观变化。','仅调暖光时，台面纹理较稳定，装盘仍滞后 0.64 秒。用于单帧识别时移除原动作标签，排除物体形态与遮挡失真。','逐段检查物体轮廓、数量及跨帧身份，再用独立真机图像验证识别效果。','breakfast.html#variations-f1110','comparisons/variations','第 37 秒台面纹理对照'],
 ['接触错误与代码纠错样本','将任务指令、错误脚本、异常帧、原因、修正脚本及复测结果配对。抓壶样本保留背面视角和 15 帧转轴偏差。','F470 和 F610 在修正后偏差增大，单独列为回归测试样本。失败动作不标为成功示范。','补充独立机位和夹持力、滑移数据，重新检查接触顺序与相对位移。','breakfast.html#grip-f525','grip','抓壶代码修正前后']
];
function choosePurpose(i){
  const [title,keep,hold,check,url,poster,link]=pathsForTraining[i];
  $('#decisionTitle').textContent=title;
  [keep,hold,check].forEach((copy,j)=>{
    const label=document.createElement('b');
    label.textContent=['筛选条件','适用限制','补充验证'][j];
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
