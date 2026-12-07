const $=id=>document.getElementById(id);
const definitions={
 hotspots:{title:'选择想看的鸟',intro:'可以选多只。优先推荐覆盖目标鸟更多、历史记录更有支持的热点。',action:'推荐热点',algorithms:[['heap','最小堆'],['sort','全部排序']],minimum:20,example:['Bald Eagle','Osprey'],explain:'单鸟按历史记录频率和样本量综合评分。多鸟先比较有历史记录的目标数量，再比较每只目标鸟的平均 Wilson 评分；没有该鸟记录的目标计零分。每只鸟的记录频率分别展示，不把多鸟个体数合成“看到全部鸟的概率”。'},
 new:{title:'告诉我你已经看过哪些鸟',intro:'根据全美完整清单中的共现关系推荐新目标，自动排除已选鸟类。',action:'推荐新鸟',algorithms:[['adjacency','邻接表累计'],['scan','遍历所有鸟']],minimum:5,example:['American Robin','Northern Cardinal'],explain:'如果一种新鸟经常和你已经看过的鸟出现在同一份清单中，它可能成为下一个目标。边权使用 Jaccard：共同出现清单数除以出现过其中任一种鸟的清单数。对你的已看鸟取平均关联分；这个分数不是看到它的概率。州和月份只筛选当地有足够记录的新鸟，评分关系仍来自全美。'},
 similar:{title:'选择一只鸟，比较它的分布模式',intro:'比较不同州和月份的历史出现频率，不需要填写个人观鸟记录。',action:'找相似鸟',algorithms:[['inverted','倒排索引'],['scan','逐一比较']],minimum:5,example:['Bald Eagle'],explain:'每只鸟都有一张“州 × 月份”的频率表。先除以当地观测量，再把它当作向量比较形状。余弦相似度越高，地域与季节模式越相近；不代表外形相似、亲缘更近或一定会一起出现。相似度显示为 0–1，接近 1 表示分布模式接近。'}
};
let mode='hotspots',selections={hotspots:[],new:[],similar:[]},requestId=0;
function text(tag,value,className){const n=document.createElement(tag);n.textContent=value;if(className)n.className=className;return n}
async function api(url){const r=await fetch(url),data=await r.json();if(!r.ok)throw Error(data.error||'查询失败');return data}
function status(value,error=false){$('message').textContent=value;$('message').className=error?'error':''}
function busy(value){$('run').disabled=value;$('compare').disabled=value}
function renderSelections(){
 $('selected').replaceChildren();
 for(const [i,bird] of selections[mode].entries()){
  const chip=text('div',bird.label,'chip'),remove=text('button','×');remove.type='button';remove.setAttribute('aria-label','移除 '+bird.label);
  remove.onclick=()=>{selections[mode].splice(i,1);renderSelections()};chip.append(remove);$('selected').append(chip);
 }
}
function setMode(value){
 mode=value;requestId++;busy(false);const d=definitions[mode];
 document.querySelectorAll('[data-mode]').forEach(n=>{n.classList.toggle('active',n.dataset.mode===mode);n.setAttribute('aria-pressed',String(n.dataset.mode===mode))});
 $('title').textContent=d.title;$('intro').textContent=d.intro;$('run').textContent=d.action;$('explanation').textContent=d.explain;
 $('minimum').value=d.minimum;$('minimum-label').firstChild.textContent=mode==='hotspots'?'最少完整清单':'新鸟最少记录清单';
 if(mode==='similar')$('minimum-label').firstChild.textContent='候选鸟最少记录清单';
 $('shared-label').hidden=mode!=='new';$('all-label').hidden=mode!=='hotspots';
 document.querySelectorAll('.location-field').forEach(n=>n.hidden=mode==='similar');
 $('algorithm').replaceChildren();for(const [value,label] of d.algorithms)$('algorithm').add(new Option(label,value));
 $('results').replaceChildren();$('comparison').hidden=true;status('');renderSelections();
}
for(const tab of document.querySelectorAll('[data-mode]'))tab.onclick=()=>setMode(tab.dataset.mode);
for(let i=1;i<=12;i++)$('month').add(new Option(i+'月',i));
$('lookup').onsubmit=async e=>{e.preventDefault();try{
 const birds=await api('/api/search?q='+encodeURIComponent($('query').value));$('matches').replaceChildren();
 for(const b of birds)$('matches').add(new Option(b.common+' · '+b.scientific,b.scientific));
 status(birds.length?'选择结果后点击“添加”。':'没有找到，请尝试英文名的一部分或学名。');
}catch(e){status(e.message,true)}};
$('add').onclick=()=>{
 const option=$('matches').selectedOptions[0];if(!option||!option.value){status('请先搜索并选择鸟类。',true);return}
 const item={name:option.value,label:option.textContent.split(' · ')[0]};
 if(mode==='similar')selections[mode]=[item];
 else if(!selections[mode].some(b=>b.name===item.name)){
  if(selections[mode].length>=20){status('一次最多选择 20 种鸟。',true);return}selections[mode].push(item);
 }
 renderSelections();status('');
};
$('example').onclick=()=>{selections[mode]=definitions[mode].example.map(name=>({name,label:name}));$('state').value=mode==='similar'?'':'US-MI';$('month').value=mode==='similar'?'0':'5';renderSelections();status('例子已填好，点击推荐按钮即可查询。')};
function parameters(){
 if(!selections[mode].length)throw Error('请先添加至少一种鸟，或点击“试用一个例子”。');
 const p=new URLSearchParams({month:$('month').value,state:$('state').value,minimum:$('minimum').value,top:$('top').value,algorithm:$('algorithm').value,min_shared:$('min-shared').value,require_all:$('require-all').checked?'1':'0'});
 for(const bird of selections[mode])p.append('bird',bird.name);return p;
}
function findHotspots(bird){setMode('hotspots');selections.hotspots=[{name:bird.scientific,label:bird.common}];renderSelections();run()}
function renderRows(rows){
 $('results').replaceChildren();
 for(const [i,r] of rows.entries()){
  const card=text('article','','card');card.append(text('div','#'+(i+1)+(mode==='hotspots'?' · '+r.state:''),'caption'),text('h3',mode==='hotspots'?r.name:r.common));
  if(mode!=='hotspots')card.append(text('div',r.scientific,'scientific'));
  if(mode==='hotspots'){
   card.append(text('div',r.target_count?`${r.coverage} / ${r.target_count}`:(r.frequency*100).toFixed(1)+'%','metric'));
   card.append(text('p',r.target_count?'有历史记录的目标鸟种数':'历史记录频率','caption'));
   card.append(text('p',r.checklists.toLocaleString()+' 份完整清单组 · 排序分 '+r.score.toFixed(4),'caption'));
   const evidence=text('div','','evidence');
   if(r.bird_details){for(const b of r.bird_details)evidence.append(text('p',`${b.common}：${b.seen.toLocaleString()} / ${r.checklists.toLocaleString()}（${(b.frequency*100).toFixed(1)}%）`))}
   else evidence.append(text('p',`${r.seen.toLocaleString()} / ${r.checklists.toLocaleString()} 份清单记录了目标鸟。`));
   card.append(evidence);
   if(!r.locality_id.startsWith('LDEMO')){const a=text('a','查看 eBird 热点 ↗');a.href=r.ebird_url;a.target='_blank';a.rel='noopener noreferrer';card.append(a)}
  }else{
   card.append(text('div',r.score.toFixed(mode==='new'?5:3),'metric'),text('p',mode==='new'?'共现关联得分':'分布余弦相似度','caption'));
   card.append(text('p','全美历史记录：'+r.checklists.toLocaleString()+' 份完整清单组','caption'));
   const evidence=text('div','','evidence');
   for(const item of r.evidence.slice(0,3))evidence.append(text('p',mode==='new'?`与 ${item.common} 同现于 ${item.shared.toLocaleString()} 份完整清单组`:`共同分布维度：${item.state} · ${item.month}月`));
   card.append(evidence);const button=text('button','去哪里看');button.type='button';button.onclick=()=>findHotspots(r);card.append(button);
  }
  $('results').append(card);
 }
}
async function run(){
 let p;try{p=parameters()}catch(e){status(e.message,true);return}
 const id=++requestId;busy(true);$('comparison').hidden=true;status('正在查询…');
 try{const path={hotspots:'/api/recommend',new:'/api/new',similar:'/api/similar'}[mode];const rows=await api(path+'?'+p);
  if(id!==requestId)return;renderRows(rows);status(rows.length?'找到 '+rows.length+' 个结果。':'没有符合条件的结果。可调整筛选或样本量门槛。');
 }catch(e){if(id===requestId)status(e.message,true)}finally{if(id===requestId)busy(false)}
}
$('recommend').onsubmit=e=>{e.preventDefault();run()};
$('compare').onclick=async()=>{
 let p;try{p=parameters()}catch(e){status(e.message,true);return}p.set('feature',mode);const id=++requestId;busy(true);status('正在用同一输入对比两种算法…');
 try{const r=await api('/api/compare?'+p);if(id!==requestId)return;
  $('comparison').textContent=(r.identical?'两种算法的有序结果完全一致。':'结果存在差异，请查看测试记录。')+' '+Object.entries(r.timings_ms).map(([a,t])=>a+'：'+t.toFixed(2)+' ms').join('；')+'。重复 '+r.repetitions+' 次取中位数。';
  $('comparison').hidden=false;status('单次查询对比完成；不同输入和缓存状态会影响耗时。');
 }catch(e){if(id===requestId)status(e.message,true)}finally{if(id===requestId)busy(false)}
};
api('/api/info').then(m=>{
 $('scope').textContent=(m.synthetic?'合成演示数据，用于体验功能，不代表真实推荐。':m.sample?'部分样本演示，不代表全国完整排名。':'全国数据已就绪。')+' '+m.stats.species.toLocaleString()+' 种鸟 · '+m.stats.hotspots.toLocaleString()+' 个热点'+(m.knowledge?' · 三个功能索引可用':' · 鸟类关系索引尚未准备');
 if(m.sample||m.synthetic)$('scope').className='warning';
}).catch(e=>{$('scope').textContent=e.message;$('scope').className='warning'});
api('/api/options').then(d=>{for(const state of d.states)$('state').add(new Option(state.slice(3),state))}).catch(e=>status(e.message,true));
setMode('hotspots');
