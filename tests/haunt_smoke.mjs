// Real Edge acceptance of the disposable haunt_preview fixture; Node built-ins only.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
const base='http://127.0.0.1:5057',debug='http://127.0.0.1:9224';
class CDP{
  async connect(url){this.ws=new WebSocket(url);this.seq=0;this.pending=new Map();this.errors=[];await new Promise(r=>this.ws.addEventListener('open',r,{once:true}));this.ws.addEventListener('message',e=>{const p=JSON.parse(e.data);if(p.id){const h=this.pending.get(p.id);this.pending.delete(p.id);p.error?h.reject(new Error(p.error.message)):h.resolve(p.result);}else if(p.method==='Runtime.exceptionThrown')this.errors.push(p.params.exceptionDetails);});return this;}
  call(method,params={}){return new Promise((resolve,reject)=>{const id=++this.seq;this.pending.set(id,{resolve,reject});this.ws.send(JSON.stringify({id,method,params}));});}
  async run(expression){const r=await this.call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw new Error(JSON.stringify(r.exceptionDetails));return r.result?.value;}
  async wait(expression){for(let i=0;i<150;i++){if(await this.run(expression))return;await new Promise(r=>setTimeout(r,80));}throw new Error('Timed out: '+expression);}
  close(){this.ws.close();}
}
const version=await fetch(debug+'/json/version').then(r=>r.json());
const browser=await new CDP().connect(version.webSocketDebuggerUrl),contexts=[],pages=[];
async function identityCookie(pid){
  const first=await fetch(base+'/api/bootstrap');let cookie=first.headers.getSetCookie().map(v=>v.split(';')[0]).join('; ');const b=await first.json();
  const restored=await fetch(base+'/api/join',{method:'POST',headers:{Cookie:cookie,'Content-Type':'application/json','X-CSRF-Token':b.csrf_token},body:JSON.stringify({restore_player_id:pid,recovery_code:'preview-'+pid})});
  assert.equal(restored.status,200);cookie=restored.headers.getSetCookie().map(v=>v.split(';')[0]).join('; ')||cookie;
  return cookie.slice(cookie.indexOf('=')+1);
}
async function page(pid){
  const cookie=await identityCookie(pid);
  const {browserContextId}=await browser.call('Target.createBrowserContext');contexts.push(browserContextId);
  const {targetId}=await browser.call('Target.createTarget',{url:'about:blank',browserContextId});
  const target=await fetch(debug+'/json/list').then(r=>r.json()).then(ts=>ts.find(t=>t.id===targetId));
  const p=await new CDP().connect(target.webSocketDebuggerUrl);pages.push(p);
  await p.call('Page.enable');await p.call('Runtime.enable');await p.call('Network.enable');
  await p.call('Network.setCookie',{name:'session',value:cookie,url:base,httpOnly:true,sameSite:'Lax'});
  await p.call('Emulation.setDeviceMetricsOverride',{width:1600,height:1100,deviceScaleFactor:1,mobile:false});
  await p.call('Page.navigate',{url:base});await p.wait(`!document.getElementById('table').hidden&&document.getElementById('sync').textContent==='同步已连接'`);return p;
}
async function snapshot(p){return p.run(`fetch('/api/bootstrap').then(r=>r.json())`);}
async function action(p,type,payload={}){
  const r=await p.run(`(async()=>{const b=await fetch('/api/bootstrap').then(r=>r.json());const r=await fetch('/api/actions',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':b.csrf_token},body:JSON.stringify({action_id:crypto.randomUUID(),game_id:b.game_id,expected_version:b.version,type:${JSON.stringify(type)},payload:${JSON.stringify(payload)}})});return {status:r.status,data:await r.json()};})()`);assert.equal(r.status,200,JSON.stringify(r));return r.data;
}
async function textButton(p,scope,label){assert.equal(await p.run(`(()=>{const b=[...document.querySelectorAll(${JSON.stringify(scope+' button')})].find(b=>b.textContent===${JSON.stringify(label)});if(!b||b.disabled)return false;b.click();return true;})()`),true,'Clickable button: '+label);}
async function click(p,selector){assert.equal(await p.run(`(()=>{const b=document.querySelector(${JSON.stringify(selector)});if(!b||b.disabled||b.getAttribute('aria-disabled')==='true')return false;b.dispatchEvent(new MouseEvent('click',{bubbles:true}));return true;})()`),true,'Clickable: '+selector);}
async function submit(p,values){await p.run(`(()=>{for(const [name,value] of Object.entries(${JSON.stringify(values)})){const input=document.querySelector('#modal [name="'+name+'"]');if(!input)throw new Error('Missing input '+name);input.value=value;}document.querySelector('#modal form').requestSubmit();})()`);await p.wait(`!document.getElementById('modal').open`);}
async function screenshot(p,name){const shot=await p.call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});await fs.mkdir(new URL('../tmp/',import.meta.url),{recursive:true});await fs.writeFile(new URL('../tmp/'+name,import.meta.url),Buffer.from(shot.data,'base64'));}
async function scenario(host,number){const r=await host.run(`(async()=>{const b=await fetch('/api/bootstrap').then(r=>r.json());const r=await fetch('/qa/scenario/${number}',{method:'POST',headers:{'X-CSRF-Token':b.csrf_token}});return {status:r.status,data:await r.json()};})()`);assert.equal(r.status,200,JSON.stringify(r));for(const p of pages)await p.wait(`document.getElementById('haunt-panel').textContent.includes('作祟 ${number}')`);return r.data;}
try{
  // Make reruns deterministic in scope even after an interrupted scenario.
  const resetCookie='session='+await identityCookie('p0');
  const resetBootstrap=await fetch(base+'/api/bootstrap',{headers:{Cookie:resetCookie}}).then(r=>r.json());
  const reset=await fetch(base+'/qa/scenario/50',{method:'POST',headers:{Cookie:resetCookie,'X-CSRF-Token':resetBootstrap.csrf_token}});
  assert.equal(reset.status,200);
  const clients={};for(const pid of ['p0','p1','p2'])clients[pid]=await page(pid);
  const host=clients.p0,actor=clients.p1,other=clients.p2;
  await actor.wait(`document.querySelector('.random-pool')`);
  assert.equal((await snapshot(host)).view.haunt.random_pool.remaining_count,20);
  assert.equal(await actor.run(`[...document.querySelectorAll('.random-pool button')].find(b=>b.textContent==='抽取 1 个编号').disabled`),true);
  await click(other,'[data-action="tools"]');await textButton(other,'#modal','添加标记');
  await submit(other,{label:'准备期五边形验收',shape:'pentagon',value:'2'});
  assert(Object.values((await snapshot(host)).view.tokens).some(t=>t.label==='准备期五边形验收'&&t.shape==='pentagon'));
  await other.wait(`document.querySelector('#board .room polygon')`);await screenshot(other,'haunt-setup-pentagon.png');
  const data=await snapshot(host),card=data.catalog.cards.phone_call;
  await other.wait(`document.querySelector('#log [data-card-id="phone_call"]')`);
  const story=card.rules[0].outcomes[0].story_zh;
  assert(await other.run(`document.querySelector('#log [data-card-id="phone_call"]').textContent.includes(${JSON.stringify(card.flavor_zh)})`));
  assert(await other.run(`document.querySelector('#log [data-card-id="phone_call"]').textContent.includes(${JSON.stringify(story)})`));
  if(await host.run(`!document.getElementById('event-popup').hidden`))await textButton(host,'#event-popup','关闭');
  await click(host,'[data-action="cards"]');await host.run(`const s=document.querySelector('#modal select');s.value='pending:p0';s.dispatchEvent(new Event('change'));`);
  await host.wait(`document.querySelector('#modal [data-card-id="phone_call"]')`);
  assert(await host.run(`document.querySelector('#modal [data-card-id="phone_call"]').textContent.includes(${JSON.stringify(card.flavor_zh)})`));
  assert(await host.run(`document.querySelector('#modal [data-card-id="phone_call"]').textContent.includes(${JSON.stringify(story)})`));
  await screenshot(host,'haunt-card-narrative.png');await click(host,'#modal-close');
  const dice=await host.run(`[...document.querySelectorAll('#log .die')].map(n=>({value:n.textContent,color:getComputedStyle(n).color,background:getComputedStyle(n).backgroundColor}))`);
  for(const value of ['0','1','2'])assert(dice.some(d=>d.value===value),'Real dice '+value);
  assert(dice.every(d=>d.color!==d.background&&d.color==='rgb(33, 39, 31)'));
  console.log('PASS setup token submit, pentagon SVG, card flavor/outcome story in modal and public log, readable real 0/1/2 dice.');
  for(const p of [host,actor,other])await textButton(p,'#haunt-panel',`准备完成 (${(await snapshot(p)).view.haunt.ready.length}/3)`);
  await action(host,'set_turn',{player_id:'p1',stage:'explorer'});
  await actor.wait(`[...document.querySelectorAll('.random-pool button')].find(b=>b.textContent==='抽取 1 个编号'&&!b.disabled)`);
  for(const count of [1,2]){
    await textButton(actor,'.random-pool',`抽取 ${count} 个编号`);await textButton(actor,'#modal','确认');await actor.wait(`document.querySelector('.random-pool').textContent.includes('剩余 ${count===1?19:17} / 20')`);
  }
  let pool=(await snapshot(actor)).view.haunt.random_pool;assert.equal(pool.drawn.length,3);assert.equal(new Set(pool.drawn.map(d=>d.number)).size,3);
  assert.equal(await host.run(`[...document.querySelectorAll('.random-pool button')].find(b=>b.textContent==='抽取 1 个编号').disabled`),true);
  await actor.call('Page.reload');await actor.wait(`document.querySelector('.random-pool')?.textContent.includes('剩余 17 / 20')`);
  assert.deepEqual((await snapshot(actor)).view.haunt.random_pool,pool);await screenshot(actor,'haunt-50-pool.png');
  console.log('PASS 50 UI draw 1+2, unique public history, wrong-turn disabled, refresh preserves remaining.');
  for(const number of [16,25,35]){
    const fixture=await scenario(host,number),p=clients[fixture.actor];
    await click(p,'[data-floor="basement"]');await click(p,'#board .room[aria-label="地穴"]');
    await textButton(p,'#detail','按本章规则跳过发现牌');await textButton(p,'#modal','确认');
    assert.equal((await snapshot(p)).view.board.rooms[fixture.room_id].discovery_claimed,true);
  }
  console.log('PASS 16/25/35 discovery skip through confirmation UI.');
  for(const number of [11,47]){
    const fixture=await scenario(host,number),p=clients[fixture.actor],before=await snapshot(p);
    const explorerPosition=before.view.entities[before.view.players[fixture.actor].entity_id].position;
    await click(p,'[data-floor="basement"]');await click(p,'#board .pawn[aria-label="Browser snake"]');
    const edge={north:'北',east:'东',south:'南',west:'西'}[fixture.edge];
    await click(p,`#board [aria-label="从地下室平台向${edge}探索"]`);await p.wait(`!document.getElementById('placement-overlay').hidden`);
    assert.equal((await snapshot(p)).view.pending.tile.entity_id,fixture.monster_id);
    for(let i=0;i<fixture.rotation/90;i++)await textButton(p,'#placement-overlay','90° ↷');
    await textButton(p,'#placement-overlay','确认放置');await p.wait(`document.getElementById('placement-overlay').hidden`);
    const after=await snapshot(p),room=Object.values(after.view.board.rooms).find(r=>r.definition_id==='crypt');
    assert.equal(after.view.entities[fixture.monster_id].position.room_instance_id,room.instance_id);
    assert.deepEqual(after.view.entities[after.view.players[fixture.actor].entity_id].position,explorerPosition);
    assert.equal(room.discovery_claimed,true);if(number===47)await screenshot(p,'haunt-47-monster-explore.png');
  }
  console.log('PASS 11/47 selected monster exploration moves only the selected monster.');
  const fixture=await scenario(host,43),infected=clients[fixture.actor];
  await textButton(infected,'#haunt-panel','确认非血清致死并宣告转化');await textButton(infected,'#modal','确认');
  await infected.wait(`document.getElementById('haunt-panel').textContent.includes('正在转化')`);
  await action(host,'set_turn',{player_id:fixture.actor,stage:'explorer'});await click(infected,'[data-action="next-turn"]');
  await action(host,'set_turn',{player_id:fixture.actor,stage:'explorer'});
  await infected.wait(`[...document.querySelectorAll('#haunt-panel button')].some(b=>b.textContent==='创建我的外星人'&&!b.disabled)`);
  await textButton(infected,'#haunt-panel','创建我的外星人');await submit(infected,{name:'Browser alien',speed:'4',might:'6',sanity:'4'});
  await infected.wait(`document.getElementById('haunt-panel').textContent.includes('外星人转化已完成')`);
  assert.equal((await snapshot(infected)).view.haunt.alien_transition.completed,true);await screenshot(infected,'haunt-43-alien-transition.png');
  console.log('PASS 43 reveal, retained skipped turn, later public alien creation UI.');
  for(const p of pages)assert.deepEqual(p.errors,[]);
  console.log('PASS zero uncaught browser JavaScript exceptions.');
}catch(error){for(let i=0;i<pages.length;i++)await screenshot(pages[i],`haunt-failure-${i}.png`).catch(()=>{});throw error;}
finally{
  for(const p of pages)p.close();for(const id of contexts)await browser.call('Target.disposeBrowserContext',{browserContextId:id}).catch(()=>{});browser.close();
}
