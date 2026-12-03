// Real Edge/CDP QA against tests.live_preview only. No npm packages required.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
const base='http://127.0.0.1:5056',debug='http://127.0.0.1:9223';
class CDP{
  async connect(url){this.ws=new WebSocket(url);this.seq=0;this.pending=new Map();this.errors=[];await new Promise(r=>this.ws.addEventListener('open',r,{once:true}));this.ws.addEventListener('message',e=>{const p=JSON.parse(e.data);if(p.id){const h=this.pending.get(p.id);this.pending.delete(p.id);p.error?h.reject(new Error(p.error.message)):h.resolve(p.result);}else if(p.method==='Runtime.exceptionThrown')this.errors.push(p.params.exceptionDetails);});return this;}
  call(method,params={}){return new Promise((resolve,reject)=>{const id=++this.seq;this.pending.set(id,{resolve,reject});this.ws.send(JSON.stringify({id,method,params}));});}
  async run(expression){const r=await this.call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw new Error(JSON.stringify(r.exceptionDetails));return r.result?.value;}
  async wait(expression){for(let i=0;i<120;i++){if(await this.run(expression))return;await new Promise(r=>setTimeout(r,80));}throw new Error('Timed out: '+expression);}
  close(){this.ws.close();}
}
const version=await fetch(debug+'/json/version').then(r=>r.json());
const browser=await new CDP().connect(version.webSocketDebuggerUrl);
const contexts=[],pages=[];
async function page(pid){
  const {browserContextId}=await browser.call('Target.createBrowserContext');contexts.push(browserContextId);
  const {targetId}=await browser.call('Target.createTarget',{url:base,browserContextId});
  const target=await fetch(debug+'/json/list').then(r=>r.json()).then(ts=>ts.find(t=>t.id===targetId));
  const p=await new CDP().connect(target.webSocketDebuggerUrl);pages.push(p);
  await p.call('Page.enable');await p.call('Runtime.enable');
  await p.call('Emulation.setDeviceMetricsOverride',{width:1600,height:1100,deviceScaleFactor:1,mobile:false});
  await p.wait(`document.getElementById('rejoin-form')&&document.getElementById('sync').textContent==='同步已连接'`);
  assert.equal(await p.run(`(async()=>{const b=await fetch('/api/bootstrap').then(r=>r.json());return (await fetch('/api/join',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':b.csrf_token},body:JSON.stringify({restore_player_id:${JSON.stringify(pid)},recovery_code:${JSON.stringify('preview-'+pid)}})})).status;})()`),200);
  await p.call('Page.reload');
  await p.wait(`!document.getElementById('table').hidden&&document.getElementById('sync').textContent==='同步已连接'`);
  return p;
}
async function snapshot(p){return p.run(`fetch('/api/bootstrap').then(r=>r.json())`);}
async function action(p,type,payload={}){
  const r=await p.run(`(async()=>{const b=await fetch('/api/bootstrap').then(r=>r.json());const r=await fetch('/api/actions',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':b.csrf_token},body:JSON.stringify({action_id:crypto.randomUUID(),game_id:b.game_id,expected_version:b.version,type:${JSON.stringify(type)},payload:${JSON.stringify(payload)}})});return {status:r.status,data:await r.json()};})()`);
  assert.equal(r.status,200,JSON.stringify(r));return r.data;
}
async function click(p,selector){assert.equal(await p.run(`(()=>{const b=document.querySelector(${JSON.stringify(selector)});if(!b||b.disabled)return false;b.click();return true;})()`),true,'Clickable '+selector);}
async function textButton(p,scope,label){assert.equal(await p.run(`(()=>{const b=[...document.querySelectorAll(${JSON.stringify(scope+' button')})].find(b=>b.textContent===${JSON.stringify(label)});if(!b||b.disabled)return false;b.click();return true;})()`),true,'Button '+label);}
async function screenshot(p,name){await p.run('window.scrollTo(0,0)');const r=await p.call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});await fs.writeFile(new URL('../tmp/'+name,import.meta.url),Buffer.from(r.data,'base64'));}
async function closePopup(p){while(await p.run(`!document.getElementById('event-popup').hidden`)){await textButton(p,'#event-popup','关闭');}}
async function draw(p,kind){
  await closePopup(p);const before=await snapshot(p);
  await click(p,`[data-action="draw-${kind}"]`);
  await p.wait(`document.getElementById('modal').open`);
  assert.equal((await snapshot(p)).version,before.version,'No draw before confirmation');
  await textButton(p,'#modal','确认');
  await p.wait(`!document.getElementById('modal').open&&!document.getElementById('event-popup').hidden`);
  const after=await snapshot(p),id=after.view.log.at(-1).card_ids[0];
  assert.equal(after.view.deck_counts[kind],before.view.deck_counts[kind]-1);
  assert.equal(await p.run(`document.querySelector('#event-popup h3').textContent`),after.catalog.cards[id].name_zh);
  const shot=await p.call('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
  await fs.writeFile(new URL('../tmp/feedback-popup-'+kind+'.png',import.meta.url),Buffer.from(shot.data,'base64'));
  await p.wait(`document.querySelector('#log [data-card-id="${id}"]')`);
  return id;
}
try{
  const p=await page('p0'),other=await page('p1');
  assert.equal(await p.run(`document.querySelectorAll('#players .player-row').length`),8);
  assert.equal(await p.run(`document.querySelector('.left-column').scrollHeight<=document.querySelector('.left-column').clientHeight+1`),true);
  assert.equal(await p.run(`document.querySelector('.players-panel').scrollHeight<=document.querySelector('.players-panel').clientHeight+1`),true);
  assert.equal(await p.run(`document.querySelector('#deck-board')===null&&document.querySelector('#dice-history')===null`),true);
  assert.equal(await p.run(`document.querySelector('#map-wrap .map-toolbar')!==null`),true);
  assert.equal(await p.run(`document.querySelector('.right-column').firstElementChild.id`),'action-panel');
  assert.equal(await p.run(`document.documentElement.scrollWidth<=innerWidth`),true);
  const before=await snapshot(p);
  await click(p,'[data-action="draw-item"]');await textButton(p,'#modal','取消');
  assert.equal((await snapshot(p)).version,before.version);
  const item=await draw(p,'item');
  await other.wait(`document.querySelector('#log [data-card-id="${item}"]')`);
  assert.equal(await other.run(`document.getElementById('event-popup').hidden`),true);
  const event=await draw(p,'event');
  await other.wait(`document.querySelector('#log [data-card-id="${event}"]')`);
  assert.equal(await other.run(`document.getElementById('event-popup').hidden`),true);
  await textButton(p,'#event-popup','打开等待结算（1）');
  await p.wait(`document.querySelector('#modal .card[data-card-id="${event}"]')`);
  await textButton(p,'#modal .card','结算并弃牌');
  await p.wait(`document.querySelector('#modal select')?.value==='settled'`);
  assert.equal(await p.run(`document.querySelector('#modal .card').dataset.cardId`),event);
  await click(p,'#modal-close');
  const omen=await draw(p,'omen');await closePopup(p);
  await click(p,'[data-action="cards"]');
  assert.equal(await p.run(`document.querySelector('#modal select').value`),'settled');
  assert.equal(await p.run(`document.querySelector('#modal .card').dataset.cardId`),omen);
  assert.equal(await p.run(`document.querySelectorAll('#modal .card').length`),3);
  for(const cid of [item,event,omen])assert.equal(await p.run(`[...document.querySelectorAll('#modal .card[data-card-id="${cid}"] button')].some(b=>b.textContent==='放回牌堆')`),true);
  await textButton(p,`#modal .card[data-card-id="${omen}"]`,'放回牌堆');await textButton(p,'#modal','确认');
  await p.wait(`document.querySelector('#modal select')?.value==='settled'&&!document.querySelector('#modal .card[data-card-id="${omen}"]')`);
  assert.equal((await snapshot(p)).view.haunt.omen_count,0);
  await click(p,'#modal-close');
  await click(p,'[data-action="dice"]');await p.run(`document.querySelector('#modal input[name="purpose"]').value='统一记录验收';document.querySelector('#modal form').requestSubmit()`);
  await p.wait(`document.querySelector('#log .dice-line')?.textContent.includes('统一记录验收')`);
  assert.equal(await p.run(`document.querySelectorAll('#log .dice-line').length`),1);
  const seeded=await snapshot(p),room=Object.values(seeded.view.board.rooms).find(r=>r.definition_id==='bedroom');
  await click(p,'#players [aria-label="查看 Player 1 的角色"]');
  assert.equal(await p.run(`document.querySelector('[data-floor="upper"]').classList.contains('active')`),true);
  const center=await p.run(`(()=>{const b=document.getElementById('board').viewBox.baseVal;return [b.x+b.width/2,b.y+b.height/2];})()`);
  assert(Math.abs(center[0]-(room.x*210+105))<.01&&Math.abs(center[1]-(room.y*210+105))<.01);
  const scrollState=await p.run(`(()=>{const a=document.getElementById('action-panel'),d=document.querySelector('.details-panel'),copy=document.getElementById('detail').cloneNode(true);copy.removeAttribute('id');d.append(copy);const top=a.getBoundingClientRect().top;d.scrollTop=10000;return [top,a.getBoundingClientRect().top,d.scrollTop,getComputedStyle(document.querySelector('.right-column')).overflowY];})()`);
  assert.equal(scrollState[0],scrollState[1]);assert(scrollState[2]>0);assert.equal(scrollState[3],'visible');
  await p.run(`(()=>{const d=document.querySelector('.details-panel');d.lastElementChild.remove();d.scrollTop=0;})()`);
  await screenshot(p,'feedback-desktop.png');
  const entrance=Object.values(seeded.view.board.rooms).find(r=>r.definition_id==='entrance_hall');
  await action(p,'move_entity',{entity_id:seeded.view.players.p1.entity_id,target_room_instance_id:entrance.instance_id});
  await p.run(`document.querySelector('#board .room[aria-label="卧室"]').dispatchEvent(new MouseEvent('click',{bubbles:true}))`);
  await textButton(p,'#detail','放回牌堆');await textButton(p,'#modal','确认');
  await p.wait(`!document.querySelector('#board .room[aria-label="卧室"]')`);
  assert.equal((await snapshot(p)).view.board.rooms[room.instance_id],undefined);
  assert.equal(await p.run(`document.querySelector('#turn-counter .turn-number').textContent`),'1');
  for(let i=0;i<8;i++){
    const b=await snapshot(p);const client=b.view.turn.player_id==='p0'?p:b.view.turn.player_id==='p1'?other:await page(b.view.turn.player_id);
    await action(client,'next_turn');
    assert.equal((await snapshot(p)).view.turn.round_number,i===7?2:1);
  }
  await p.wait(`document.querySelector('#turn-counter .turn-number').textContent==='2'`);
  await p.call('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
  await p.run('window.dispatchEvent(new Event("resize"))');
  assert.equal(await p.run(`document.documentElement.scrollWidth<=innerWidth`),true);
  await screenshot(p,'feedback-mobile.png');
  await p.call('Page.reload');await p.wait(`document.getElementById('sync').textContent==='同步已连接'`);
  assert.equal(await p.run(`document.getElementById('event-popup').hidden`),true,'Dismissed draws stay closed on refresh');
  for(const page of pages)assert.deepEqual(page.errors,[]);
  console.log('PASS: all 11 feedback items; two isolated identities, 8-player layout/round, draw confirmation/cancel, 3 private popups/public effects, settlement order/return, unified dice, independent details scrolling, room return, cross-floor focus, desktop/mobile and refresh.');
}finally{
  for(const p of pages)p.close();
  for(const id of contexts)await browser.call('Target.disposeBrowserContext',{browserContextId:id}).catch(()=>{});
  browser.close();
}
