import {GameAPI,newId} from './api.js';
import {Board} from './board.js';
import {$,el,button,field,option,traits,floors,decks,colors,replaceIfChanged} from './dom.js';
import {rulesNode,cardNode,zoneLabel} from './cards.js';

const api=new GameAPI();
let board,state,catalog,selected=null,mode=null,lastGame=null,lastViewer=null,identityHidden=false;
const dismissedEvents=new Set();
const modal=$('modal');let toastTimer;
const OWN_EFFECT_CARD='it_is_meant_to_be';

/* ------------------------------------------------------------------ basics */
function toast(message,error=false){$('toast').textContent=message;$('toast').classList.toggle('error',error);$('toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').hidden=true,error?9000:3500);}
function open(title,content){$('modal-title').textContent=title;$('modal-body').replaceChildren(content);if(!modal.open)modal.showModal();refreshPermissions();}
function close(){if(modal.open)modal.close();}
$('modal-close').onclick=close;
modal.addEventListener('click',e=>{if(e.target===modal){const r=modal.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)close();}});
function form(title,build,submit,permission='turn_action'){
  const form=el('form');build(form);
  const error=el('div','form-error');error.hidden=true;form.append(error);
  const footer=el('div','modal-footer');footer.append(button('取消',close));const save=el('button','primary','确认并保存');save.type='submit';permit(save,permission);footer.append(save);form.append(footer);
  form.onsubmit=async event=>{event.preventDefault();if(save.disabled||!form.reportValidity())return;save.disabled=true;error.hidden=true;try{const result=await submit(new FormData(form),form);if(result!==false)close();}catch(e){error.textContent=e.message;error.hidden=false;}finally{applyPermission(save);}};
  open(title,form);return form;
}
async function act(type,payload={}){if(!canPerform(type))throw new Error('当前不能执行此操作，请等待自己的对应行动回合');const result=await api.action(type,payload);toast(result.result?.message||'已保存');return result;}
async function attempt(work){try{return await work();}catch(error){toast(error.message,true);}}
function myId(){return state.viewer_player_id;}
function me(){return state.players[myId()];}
function myEntity(){return state.entities[me()?.entity_id];}
function sharedMonsterEntities(){return (state.haunt.shared_monsters?.entity_ids||[]).map(id=>state.entities[id]).filter(Boolean);}
function canOfferMonsterCreation(){const h=state.haunt;return h.can_add_monster&&(!h.shared_monsters?.enabled||h.shared_monsters.entity_ids.length===0)&&(h.number!==43||h.alien_transition?.can_create);}
function attachmentList(entityId){return state.attachments?.[entityId]||[];}
function attachmentSuffix(entityId){return attachmentList(entityId).length?' △':'';}
function attachmentText(entityId){return attachmentList(entityId).map(item=>item.label).join('、');}
function safeHouseRoom(){return Object.values(state.board.rooms).find(room=>room.virtual&&room.definition_id==='safe_house');}
function exploringEntity(){
  const entity=selected?.kind==='entity'?state.entities[selected.id]:null;
  if([11,47].includes(state.haunt.number)&&state.turn.player_id===myId()&&state.turn.stage==='monster'&&entity?.kind==='monster'&&entity.can_control)return entity;
  return myEntity();
}
function playerOptions(){return state.seat_order.map(id=>[id,`${state.players[id].seat_no} · ${state.players[id].nickname}`]);}
function roomOptions(){return Object.values(state.board.rooms).map(r=>[r.instance_id,`${floors[r.floor]} · ${catalog.rooms[r.definition_id].name_zh}`]);}
function entityOptions(controlled=true){return Object.values(state.entities).filter(e=>!controlled||e.can_control).map(e=>[e.instance_id,e.name]);}
function ownerName(pid){return state.players[pid]?.nickname||'桌边玩家';}
function isPlayer(){return state.seat_order.includes(myId());}
function isHost(){return myId()===state.host_player_id;}
function canPerform(kind){return kind==='turn_action'?Boolean(state?.permissions?.can_act):Boolean(state?.permissions?.allowed_actions?.includes(kind));}
function hasOwnEffectCard(){return Object.entries(state.card_zones).some(([zone,ids])=>(zone==='pending:'+myId()||zone==='player:'+myId()||zone==='active:'+myId())&&ids.includes(OWN_EFFECT_CARD));}
function permit(node,kind,eligible=true){node.dataset.gameAction=kind;node.dataset.permissionEligible=String(eligible);applyPermission(node);return node;}
function localButton(label,handler,cls){const node=button(label,handler,cls);node.dataset.localAction='true';return node;}
function applyPermission(node){node.disabled=!canPerform(node.dataset.gameAction)||node.dataset.permissionEligible==='false';node.title=node.disabled?'当前不可操作：请等待自己的对应回合，并选择自己控制的对象':'';}
function refreshPermissions(){
  if(!state)return;
  const actions={'draw-item':'draw_card','draw-omen':'draw_card','draw-event':'draw_card',move:'move_entity',dice:'roll_dice','haunt-check':'haunt_check',retrieve:'deck_tool','card-effect':'card_effect','next-turn':'next_turn'};
  for(const node of document.querySelectorAll('[data-action]')){
    const action=node.dataset.action;
    if(action==='cards')continue;
    if(action==='private-markers'){node.hidden=!isPlayer()||![34,43].includes(state.haunt.number)||!state.haunt.private_markers;node.disabled=node.hidden;continue;}
    if(action==='safe-house'){node.hidden=!safeHouseRoom();node.disabled=node.hidden;continue;}
    if(action==='tools'){node.disabled=!isPlayer();continue;}
    let eligible=true;
    if(action==='move'){const entity=selected?.kind==='entity'?state.entities[selected.id]:myEntity();eligible=Boolean(entity&&entity.status!=='dead'&&entity.can_move);}
    if(action==='haunt-check')eligible=Boolean(state.pending.omen_check)&&state.phase==='exploration';
    if(action==='card-effect')eligible=hasOwnEffectCard();
    if(action==='retrieve')eligible=isPlayer();
    permit(node,actions[action],eligible);
  }
  const pending=state.pending.tile;
  const entity=selected?.kind==='entity'?state.entities[selected.id]:null;
  for(const node of document.querySelectorAll('#detail .detail-actions button,#detail .track-controls button,#detail .counter button')){
    if(!node.dataset.gameAction&&!node.dataset.localAction)permit(node,'turn_action',!entity||entity.can_control);
  }
  for(const node of document.querySelectorAll('#modal button.danger'))if(!node.dataset.gameAction)permit(node,'turn_action');
  for(const node of document.querySelectorAll('[data-game-action]'))applyPermission(node);
}
function roomName(id){return catalog.rooms[state.board.rooms[id]?.definition_id]?.name_zh||'房间';}
function locationFields(f,defaultRoom,name='room_instance_id',zoneName='zone_id'){
  const input=field(f,'房间',name,{options:roomOptions(),value:defaultRoom||myEntity()?.position.room_instance_id});
  const zone=field(f,'区域',zoneName,{options:[['','整个房间']],required:false});
  const update=()=>{const r=state.board.rooms[input.value],def=catalog.rooms[r?.definition_id];zone.replaceChildren();if(def?.zones?.length)for(const z of def.zones)zone.append(option(z.id,zoneNameLabel(z.id)));else zone.append(option('','整个房间'));};
  input.onchange=update;update();return [input,zone];
}
function zoneNameLabel(id){return ({north_side:'北侧',south_side:'南侧',east_side:'东侧',west_side:'西侧',inside:'库内',outside:'门外'})[id]||'指定区域';}
function positionData(data,name='room_instance_id',zoneName='zone_id'){return{room_instance_id:data.get(name),zone_id:data.get(zoneName)||null};}
function deckItemName(deck,id){return deck==='tile'?catalog.rooms[catalog.tiles[id].room_ids[0]]?.name_zh:id;}
function localGet(key){try{return localStorage.getItem(key);}catch{return null;}}
function localSet(key,value){try{localStorage.setItem(key,value);}catch{}}

/* -------------------------------------------------------------- connection */
api.addEventListener('error',e=>toast(e.detail,true));
api.addEventListener('connection',e=>{$('sync').textContent=e.detail?'同步已连接':'连接中断 · 正在重连';$('sync').classList.toggle('offline',!e.detail);});
api.addEventListener('busy',e=>{$('save-state').textContent=e.detail?'正在保存…':'操作后自动保存';});
api.addEventListener('pending',e=>$('retry').hidden=!e.detail);
api.addEventListener('state',e=>{state=e.detail;catalog=api.catalog;if(!board&&catalog)board=new Board(catalog,{room:selectRoom,entity:selectEntity,door:explore,place:placePending});if(board)render();});
$('reconnect').onclick=()=>api.connect();$('retry').onclick=()=>attempt(()=>api.retry());

/* -------------------------------------------------------------- top render */
function applyLayout(){
  const hideLeft=localGet('house-layout-left')==='1';
  const hideRight=localGet('house-layout-right')==='1';
  $('table').classList.toggle('hide-left',hideLeft);$('table').classList.toggle('hide-right',hideRight);
  $('toggle-left').setAttribute('aria-pressed',String(hideLeft));$('toggle-right').setAttribute('aria-pressed',String(hideRight));
  document.body.classList.toggle('hide-left',hideLeft);document.body.classList.toggle('hide-right',hideRight);
  setTimeout(()=>board?.draw(),0);
}
$('toggle-left').onclick=()=>{localSet('house-layout-left',localGet('house-layout-left')==='1'?'0':'1');applyLayout();};
$('toggle-right').onclick=()=>{localSet('house-layout-right',localGet('house-layout-right')==='1'?'0':'1');applyLayout();};
$('detail-collapse').onclick=()=>{localSet('house-layout-right','1');applyLayout();};

function render(){
  if(lastGame!==state.game_id||lastViewer!==myId()){
    lastGame=state.game_id;lastViewer=myId();selected=null;setMode(null);if(modal.open)close();
    dismissedEvents.clear();
    identityHidden=localGet('house-identity-hidden:'+state.game_id+':'+myId())==='1';
  }
  const joined=Boolean(me()),lobby=state.phase==='lobby',inGame=!lobby;
  $('lobby').hidden=inGame;
  $('rejoin').hidden=!inGame||joined;
  $('table').hidden=lobby||!joined;
  $('phase').textContent=({lobby:'等待入屋',exploration:'探索阶段',haunt:'作祟阶段',finished:'本局结束'})[state.phase];
  $('notice').textContent=api.packet.recovery_notice||'';$('notice').hidden=!api.packet.recovery_notice?.startsWith('警告');
  $('join-form').hidden=joined;
  $('join-title').textContent=joined?(me().spectator?'正在旁观':`欢迎，${me().nickname}`):'坐到桌边';
  $('my-seat').hidden=!joined;
  if(joined)$('my-seat').textContent=me().spectator?'本局已经开始或席位已满，你可查看公共桌面。':(lobby?'选择下方角色，等待建局者开始。':`固定座次 ${me().seat_no}，刷新会保留你的座位。`);
  replaceIfChanged($('restore-player'),JSON.stringify(state.players),node=>{for(const player of Object.values(state.players))node.append(option(player.id,player.nickname));});
  replaceIfChanged($('lobby-players'),JSON.stringify(state.players),node=>{for(const p of Object.values(state.players)){const row=el('div','lobby-player');row.append(el('span','',`${p.nickname}${p.id===myId()?' · 你':''}`),el('span','muted',p.character_id?catalog.characters[p.character_id].name_zh:(p.spectator?'旁观':'待选角色')));node.append(row);}});
  $('start').hidden=!lobby||!isHost();
  $('expanded-setting').hidden=!lobby||!isHost();
  $('expanded-players').checked=Boolean(state.settings?.expanded_players);
  $('save-confirm').hidden=!isHost()||!inGame;
  $('close-room').hidden=!isHost()||!inGame;
  $('recovery-info').hidden=!joined;
  if(lobby)renderCharacters();
  if(!joined&&inGame)renderRejoin();
  if(!lobby&&joined){
    if((mode?.type==='move'&&!state.entities[mode.entityId]?.can_move)||(mode?.type==='connection'&&!canPerform('add_connection')))setMode(null);
    board.selection=selected?.id;board.update(state);
    renderTurnCounter();renderPlayers();renderSharedMonsters();renderHaunt();renderDrawCounts();renderPending();renderActivity();renderDetail();
    if(!selected)$('detail').replaceChildren(defaultDetail());
    $('version').textContent=`已保存 · v${state.version}`;
  }
  $('retry').hidden=!api.pending;
  $('pending-count').textContent=String(state.pending_count||0);
  $('pending-count').setAttribute('aria-label',`我的等待结算 ${state.pending_count||0} 张`);
  refreshPermissions();
  if(!mode)setMode(null);
  applyLayout();
  renderEventPopup();
  renderIdentity();
}
function renderRejoin(){
  replaceIfChanged($('rejoin-player'),JSON.stringify(state.players),node=>{
    node.replaceChildren();
    for(const player of Object.values(state.players))node.append(option(player.id,`${player.seat_no?player.seat_no+'号 · ':''}${player.nickname}${player.spectator?'（旁观）':''}`));
  });
}
function renderCharacters(){
  replaceIfChanged($('character-grid'),JSON.stringify([state.players,myId(),state.settings]),node=>{
    const pairLocked=!state.settings?.expanded_players;
    for(const char of Object.values(catalog.characters)){
      const owner=Object.values(state.players).find(p=>p.character_id===char.id);
      const pair=catalog.characters[char.paired_character_id];
      const pairOwner=Object.values(state.players).find(p=>p.character_id===char.paired_character_id);
      const blockedByPair=pairLocked&&pairOwner&&pairOwner.id!==myId();
      const card=button('',()=>attempt(()=>act('choose_character',{character_id:char.id})),'character');
      card.style.setProperty('--char-color',colors[char.color]);
      card.disabled=!me()||me().spectator||Boolean(owner&&owner.id!==myId())||Boolean(blockedByPair);
      card.classList.toggle('selected',owner?.id===myId());
      card.append(el('h3','',char.name_zh),el('div','en',char.name_en),el('div','hint',`${char.age} 岁 · 生日 ${char.birthday.month}/${char.birthday.day}`));
      const values=el('div','traits');for(const[t,label]of Object.entries(traits)){const v=el('span','',label);v.append(el('b','',String(char.traits[t].start_value)));values.append(v);}card.append(values);
      card.append(el('div','hint',`同色另一面：${pair.name_zh}`));
      if(owner)card.append(el('div','chosen',`${owner.nickname} 已选择`));
      if(blockedByPair)card.append(el('div','pair-lock',`${pairOwner.nickname} 已选择同面板另一面；未开启扩展人数时互斥`));
      else if(pairLocked&&pairOwner?.id===myId())card.append(el('div','pair-open','点击可换到这一面'));
      if(owner)card.classList.add('special-pair');
      node.append(card);
    }
  });
}
$('expanded-players').onchange=event=>attempt(async()=>{try{await act('set_settings',{expanded_players:event.target.checked});}catch(error){event.target.checked=!event.target.checked;throw error;}});
$('join-form').onsubmit=event=>{event.preventDefault();attempt(async()=>{
  const recoveryCode=newId();
  // Keep the code locally before sending, so response loss never loses seat recovery.
  try{localStorage.setItem('house-recovery:'+myId(),recoveryCode);}catch{}
  await api.action('join',{nickname:$('nickname').value,recovery_code:recoveryCode},'/api/join');
  const box=el('div');box.append(el('p','','请保存这份恢复码。换浏览器或设备后，可用昵称与恢复码接回同一座位。'),el('div','recover-code',recoveryCode),button('我已保存',close));open('已入座 · 保存恢复码',box);
});};
$('recover-form').onsubmit=event=>{event.preventDefault();attempt(async()=>{
  const player=$('restore-player').value,code=$('restore-code').value.trim();
  await api.send('/api/join',{restore_player_id:player,recovery_code:code});
  try{localStorage.setItem('house-recovery:'+player,code);}catch{}
  api.connect();toast('原座位已恢复');
});};
$('rejoin-form').onsubmit=event=>{event.preventDefault();attempt(async()=>{
  const player=$('rejoin-player').value,code=$('rejoin-code').value.trim();
  $('rejoin-error').hidden=true;
  try{
    await api.send('/api/join',{restore_player_id:player,recovery_code:code});
    try{localStorage.setItem('house-recovery:'+player,code);}catch{}
    api.connect();toast('原座位已恢复');
  }catch(error){$('rejoin-error').textContent=error.message;$('rejoin-error').hidden=false;throw error;}
});};
$('watch-table').onclick=()=>attempt(async()=>{
  await api.action('join',{nickname:'旁观者'+myId().slice(-4),recovery_code:newId()},'/api/join');
  api.connect();
});
$('recovery-info').onclick=()=>{let code;try{code=localStorage.getItem('house-recovery:'+myId());}catch{}const box=el('div');box.append(el('p','',me()?`座位：${me().nickname}`:'请先加入游戏'),el('div','recover-code',code||'此浏览器没有保存恢复码。请使用加入时记录的恢复码，或请主机协助重置。'));open('我的座位恢复码',box);};
$('start').onclick=()=>attempt(()=>act('start_game'));

/* ------------------------------------------------------------- left panels */
function renderEventPopup(){
  const node=$('event-popup');
  if(!node)return;
  if(!state||!catalog||!isPlayer()||state.phase==='lobby'||state.phase==='finished'){
    node.hidden=true;node.replaceChildren();delete node.dataset.signature;return;
  }
  const storageKey='house-draw-popups:'+state.game_id+':'+myId();
  let saved=[];try{saved=JSON.parse(localGet(storageKey)||'[]');}catch{}
  for(const key of Array.isArray(saved)?saved:[]) dismissedEvents.add(key);
  const pending=state.card_zones['pending:'+myId()]||[];
  const draws=state.log.filter(entry=>entry.game_id===state.game_id).flatMap(entry=>(entry.card_draws||[])
    .filter(draw=>draw.player_id===myId()).map(draw=>({id:draw.card_id,key:entry.version+':'+draw.card_id})));
  // Preserve the ability to open already pending events from an older save.
  for(const id of pending)if(!draws.some(draw=>draw.id===id))draws.push({id,key:'legacy:'+id});
  const current=draws.find(draw=>!dismissedEvents.has(draw.key));
  if(!current){node.hidden=true;node.replaceChildren();delete node.dataset.signature;return;}
  const cid=current.id;
  const cardZone=Object.keys(state.card_zones).find(zone=>state.card_zones[zone].includes(cid));
  const signature=JSON.stringify([current.key,cardZone,state.card_states[cid]||{},pending.length,draws.length]);
  if(node.dataset.signature===signature&&!node.hidden)return;
  node.dataset.signature=signature;
  const card=catalog.cards[cid];
  const hide=()=>{dismissedEvents.add(current.key);localSet(storageKey,JSON.stringify([...dismissedEvents].slice(-400)));node.hidden=true;node.replaceChildren();delete node.dataset.signature;renderEventPopup();};
  const box=el('div');
  const head=el('div','event-popup-head');
  head.append(el('span','eyebrow','抽到'+decks[card.type]+(card.type==='event'?' · 等待结算':'')),button('×',hide,'event-popup-close'));
  box.append(head,el('h3','',card.name_zh),el('div','event-popup-en',card.name_en),rulesNode(card.rules));
  if(card.notes_zh)box.append(el('p','hint',card.notes_zh));
  box.append(el('p','event-popup-note','完整效果已向全桌广播。关闭后可在「卡牌与持续效果」查看。'));
  if(pending.length>1)box.append(el('p','hint',`你还有 ${pending.length-1} 张等待结算的牌。`));
  const actions=el('div','event-popup-actions');
  actions.append(
    button(card.type==='event'?`打开等待结算（${pending.length}）`:'查看我的卡牌',()=>{hide();showCards(card.type==='event'?'pending:'+myId():'player:'+myId());},'primary'),
    permit(button('放回牌堆',()=>returnCardForm(cid)),'return_card',Boolean(cardZone)),
    button('关闭',hide));
  box.append(actions);
  node.replaceChildren(box);node.hidden=false;
}
function renderTurnCounter(){
  const node=$('turn-counter');
  const haunt=state.phase==='haunt'||Boolean(state.haunt.number);
  const order=state.seat_order;
  replaceIfChanged(node,JSON.stringify([state.turn,state.phase,order,state.entities,state.haunt.shared_monsters]),n=>{
    n.append(el('span','turn-kicker',haunt?'作祟回合 · HAUNT':'探索回合 · EXPLORATION'));
    n.append(el('div','turn-number',String(state.turn.round_number||1)));
    const dots=el('div','turn-order');
    for(const pid of order){
      const player=state.players[pid],entity=state.entities[player.entity_id];
      const dot=el('span','turn-dot',String(player.seat_no));
      dot.title=`${player.nickname}${entity?.status==='dead'?' · 已死亡':''}`;
      dot.classList.toggle('current',state.turn.player_id===pid&&!state.haunt.shared_monsters?.active);
      dot.classList.toggle('dead',entity?.status==='dead');
      dots.append(dot);
      const group=state.haunt.shared_monsters;
      if(group?.enabled&&group.anchor_player_id===pid){const monster=el('span','turn-dot monster-dot','M');monster.title=group.label||'怪物';monster.classList.toggle('current',group.active);dots.append(monster);}
    }
    n.append(dots);
  });
  const omen=$('omen-counter');
  omen.hidden=haunt||state.phase==='finished';
  if(!omen.hidden){omen.replaceChildren(document.createTextNode('预兆已揭示'),el('b','',String(state.haunt.omen_count)));}
}
function renderPlayers(){
  const group=state.haunt.shared_monsters;
  const signature=JSON.stringify([state.players,state.entities,state.turn,state.seat_order,state.attachments,group]);
  replaceIfChanged($('seat-ring'),signature,node=>{
    const seats=[];
    for(const pid of state.seat_order){seats.push({pid});if(group?.enabled&&group.anchor_player_id===pid)seats.push({monster:true});}
    seats.forEach((seat,i)=>{
      const a=(i/seats.length)*Math.PI*2-Math.PI/2;
      const player=seat.monster?null:state.players[seat.pid],entity=player&&state.entities[player.entity_id];
      const dot=el('span',`seat-dot${seat.monster?' monster-dot':''}`,seat.monster?'M':String(player.seat_no)+attachmentSuffix(player.entity_id));
      dot.style.left=`${50+Math.cos(a)*48}%`;dot.style.top=`${50+Math.sin(a)*48}%`;
      dot.style.setProperty('--char-color',seat.monster?'#b9a1c8':colors[catalog.characters[player.character_id].color]);
      dot.classList.toggle('current',seat.monster?Boolean(group.active):state.turn.player_id===seat.pid&&!group?.active);
      dot.classList.toggle('dead',entity?.status==='dead');
      dot.title=seat.monster?`${group.label||'怪物'} · 全桌共同控制`:player.nickname+(attachmentList(player.entity_id).length?' · '+attachmentText(player.entity_id):'');
      const choose=()=>{if(seat.monster){const first=sharedMonsterEntities()[0];if(first)selectEntity(first.instance_id);else $('shared-monsters').scrollIntoView({block:'nearest'});}else if(entity)selectEntity(entity.instance_id);};
      dot.onclick=choose;dot.tabIndex=0;dot.setAttribute('role','button');dot.onkeydown=e=>{if(e.key==='Enter')choose();};node.append(dot);
    });
  });
  replaceIfChanged($('players'),signature,node=>{
    for(const pid of state.seat_order){
      const player=state.players[pid],entity=state.entities[player.entity_id],char=catalog.characters[player.character_id];
      const row=el('div','player-row');
      if(entity){row.tabIndex=0;row.setAttribute('role','button');row.setAttribute('aria-label',`查看 ${player.nickname} 的角色`);row.onclick=()=>selectEntity(entity.instance_id);row.onkeydown=e=>{if(e.key==='Enter')selectEntity(entity.instance_id);};}
      const head=el('div','player-head');const dot=el('span','swatch');dot.style.setProperty('--char-color',colors[char.color]);
      head.append(dot,el('b','',`${player.seat_no}. ${player.nickname}${pid===myId()?' · 你':''}${attachmentSuffix(player.entity_id)}`));
      if(state.turn.player_id===pid&&!group?.active)head.append(el('span','badge',state.turn.stage==='monster'?'怪物回合':'当前回合'));
      if(entity?.status==='dead')head.append(el('span','badge danger-badge','已死亡'));
      row.append(head,el('div','player-meta',char.name_zh+(player.faction?` · ${player.faction==='traitor'?'奸徒':'英雄'}`:'')));
      if(attachmentList(player.entity_id).length)row.append(el('div','player-meta attachment-labels','△ '+attachmentText(player.entity_id)));
      if(player.left_player_id)row.append(el('div','player-meta',`左邻：${state.players[player.left_player_id].seat_no}号 ${ownerName(player.left_player_id)} · 右邻：${state.players[player.right_player_id].seat_no}号 ${ownerName(player.right_player_id)}`));
      if(entity){const values=el('div','player-values');for(const[t,label]of Object.entries(traits)){const v=el('span','',label.slice(0,1));v.append(el('b','',String(char.traits[t].track[entity.traits[t]])));values.append(v);}row.append(values);}else row.append(el('div','player-meta','位置隐藏'));
      node.append(row);
    }
  });
}
function renderSharedMonsters(){
  const node=$('shared-monsters'),group=state.haunt.shared_monsters;
  node.hidden=!group?.enabled;if(node.hidden){node.replaceChildren();return;}
  replaceIfChanged(node,JSON.stringify([group,state.entities,state.card_zones,state.attachments,state.permissions]),box=>{
    box.classList.toggle('active',Boolean(group.active));
    box.append(el('h3','',`M · ${group.label||'怪物'}${group.active?' · 当前回合':''}`),el('p','hint','共享怪物席位，全桌入座玩家都可操作。固定人类座次保持不变。'));
    for(const entity of sharedMonsterEntities()){
      const row=el('div','shared-monster-row'),cards=state.card_zones['monster:'+entity.instance_id]||[],pending=state.card_zones['pending_monster:'+entity.instance_id]||[];
      const choose=button(entity.name+attachmentSuffix(entity.instance_id),()=>selectEntity(entity.instance_id),'quiet');choose.title=attachmentText(entity.instance_id);row.append(choose,el('p','hint',`${roomName(entity.position.room_instance_id)} · ${({alive:'存活',stunned:'眩晕',dead:'死亡'})[entity.status]}`));
      row.append(button(`怪物卡牌 (${cards.length})`,()=>showCards('monster:'+entity.instance_id),'quiet'));
      if(pending.length)row.append(button(`等待结算 (${pending.length})`,()=>showCards('pending_monster:'+entity.instance_id),'quiet'));
      if(attachmentList(entity.instance_id).length)row.append(el('p','hint','△ '+attachmentText(entity.instance_id)));
      box.append(row);
    }
    if(group.active&&isPlayer())box.append(permit(button('结束怪物回合',()=>attempt(()=>act('next_turn')),'primary'),'next_turn'));
  });
}
function renderIdentity(){
  const node=$('my-identity'),h=state.haunt,role=h.my_identity;
  const visible=Boolean(h.number&&role&&['haunt','finished'].includes(state.phase)&&!identityHidden);
  node.hidden=!visible;
  if(!visible){node.replaceChildren();delete node.dataset.signature;return;}
  replaceIfChanged(node,JSON.stringify([state.game_id,myId(),h.number,role,identityHidden]),box=>{
    box.className=`identity-banner identity-${role}`;
    const text=el('div');text.append(el('span','identity-privacy',`仅你可见 · 作祟 ${h.number}`),el('strong','identity-role',`${h.number===43?'系统初始身份':'你的身份'}：${role==='traitor'?'奸徒':'好人'}`));
    text.append(el('p','',h.number===34?'身份与只读暗标记已分配，请在“持有标记”中查看；标记不可转移。':h.number===43?'这里只记录初始发放的身份。后续感染与转变请按本章自行判断，程序不会随标记交易更新身份。':'请确认自己的身份，并阅读对应规则。'));
    const link=el('a','','阅读我的规则 ↗');link.href='/haunt/chapter';link.target='_blank';link.rel='noopener';
    const hide=button('×',()=>{identityHidden=true;localSet('house-identity-hidden:'+state.game_id+':'+myId(),'1');renderIdentity();},'identity-close');hide.title='收起身份提示（下方仍可查看）';hide.setAttribute('aria-label','收起身份提示');
    box.append(text,link,hide);
  });
}
function renderHaunt(){
  replaceIfChanged($('haunt-panel'),JSON.stringify([state.haunt,myId(),state.phase,state.winners,state.entities,state.turn,state.permissions]),node=>{
    if(state.pending.omen_check)node.append(el('p','hint','预兆效果处理后，请进行作祟检定。'));
    if(!state.haunt.number)return;
    const h=state.haunt;node.append(el('span','badge',`作祟 ${h.number}`),el('p','',h.title));
    if(h.my_identity)node.append(el('p','',`${h.number===43?'系统初始身份':'你的身份'}：${h.my_identity==='traitor'?'奸徒':'好人'}`));
    if(h.my_tokens?.length&&!h.private_markers)node.append(el('p','',`你的暗标记：${h.my_tokens.join('、')}（仅你可见）`));
    if(h.chapter_available){
      node.append(el('p','hint','你的中文说明书已发放，仅当前身份可读。'));
      const a=el('a','','阅读我的中文章节 ↗');a.href='/haunt/chapter';a.target='_blank';a.rel='noopener';node.append(a);
      const original=el('a','hint','核对本章英文原页 ↗');original.href='/api/haunt/current.pdf';original.target='_blank';original.rel='noopener';node.append(original);
      if([34,43].includes(h.number))node.append(el('p','hint','全员共读本号正文，已附基础规则第 17–18 页相关通则；该页码不是第 17 号作祟。'));
    }
    if(h.number===43&&h.private_markers)node.append(el('p','hint','可在“持有标记”中私密转交或交换。程序仅记录初始身份；后续是否成为奸徒，请按本章自行判断。不会展示其他人的标记。'));
    else if(h.notes)node.append(el('p','hint',h.notes));
    if(h.turn_note)node.append(el('p','hint',h.turn_note));
    if(h.subphase==='haunt_setup'&&isPlayer()){const ready=h.ready.includes(myId());const b=button(ready?'你已准备':`准备完成 (${h.ready.length}/${state.seat_order.length})`,()=>attempt(()=>act('ready')),'primary');node.append(permit(b,'ready',!ready));}
    if(canOfferMonsterCreation()&&state.phase==='haunt'&&h.number!==43)node.append(permit(button('添加本剧本棋子',()=>monsterForm()),'add_monster'));
    if(h.conversion&&state.phase==='haunt'&&isPlayer()){
      node.append(el('p','hint',h.conversion.condition));
      node.append(permit(button(h.my_identity==='traitor'?'你已属于敌方':`确认转变为${h.conversion.label}`,()=>confirmAction('确认公开转变',h.conversion.condition+' 确认后将广播给所有玩家，并开放本号奸徒章节；不会自动结算数值、卡牌或棋子效果。',()=>act('convert_identity',{confirm:true}),'convert_identity')),'convert_identity'));
    }
    if(h.number===34&&state.phase==='haunt'&&isPlayer())node.append(permit(button('公开我的隐藏身份',()=>confirmAction('公开身份','仅公开自己的身份。公开后所有玩家都会知道，无法收回；好人生前不能主动公开。',()=>act('reveal_identity',{confirm:true}),'reveal_identity')),'reveal_identity'));
    if(h.number===43&&state.phase==='haunt'&&isPlayer())renderAlienTransition(node);
    if(h.number===12&&state.phase==='haunt'&&isPlayer())node.append(permit(button('本章身份操作',specialForm),'haunt_special'));
    if(h.number===50&&h.random_pool)renderRandomPool(node);
    for(const c of h.counters)node.append(el('div','counter',`${c.visibility==='private'?'仅你可见 · ':''}${c.name}：${c.value}`));
    if(h.window_notes?.length)node.append(el('p','hint','本章特定效果允许计入假窗，请以当前章节为准。'));
    if(state.phase==='finished')node.append(el('p','',`本局已结束：${state.winner_note}`));
  });
}
function renderDrawCounts(){
  for(const kind of ['item','omen','event']){
    const node=document.querySelector(`[data-action="draw-${kind}"]`);
    node.textContent=`抽${decks[kind]}（${state.deck_counts[kind]??0}）`;
  }
  const next=document.querySelector('[data-action="next-turn"]');if(next)next.textContent=state.haunt.shared_monsters?.active?'结束怪物回合':'结束回合';
}
function renderRandomPool(node){
  const pool=state.haunt.random_pool;
  const box=el('div','random-pool');
  box.append(el('h3','',pool.label),el('p','',`剩余 ${pool.remaining_count} / 20 个编号`),el('p','hint','本章采用不放回编号抽取，代替预先在房间布置随机线索。请先自行阅读章节，确认可以取得线索后再抽取；获得的编号、持有人和效果由玩家手工记录与结算。已抽编号不会再次出现，不能重置。'));
  if(isPlayer()&&state.phase==='haunt'){
    const ownTurn=state.haunt.subphase==='active'&&state.turn.player_id===myId()&&state.turn.stage==='explorer'&&myEntity()?.kind==='explorer'&&myEntity().status!=='dead';
    const row=el('div','detail-actions');
    for(const count of [1,2])row.append(permit(button(`抽取 ${count} 个编号`,()=>confirmAction('确认抽取线索编号',`请确认本章允许你本次取得 ${count} 个线索编号。抽取结果会保存并公开，不能重置。请自行记录持有人并结算效果。`,()=>act('haunt_random',{operation:'draw',count}),'haunt_random')),'haunt_random',Boolean(ownTurn)&&pool.remaining_count>=count));
    if(isHost()||state.haunt.revealer_player_id===myId())row.append(permit(button('校正已有编号',randomExcludeForm),'haunt_random'));
    box.append(row);
    if(state.haunt.subphase==='haunt_setup')box.append(el('p','hint','准备阶段可校正旧局已经取得的编号；开始行动后，只能在自己存活的探索者回合抽取。'));
  }
  box.append(el('p','hint',`已排除：${pool.excluded?.length?pool.excluded.join('、'):'无'}`));
  if(pool.drawn?.length){const last=pool.drawn.at(-1);box.append(el('p','',`最近抽取：${last.number}号 · ${ownerName(last.player_id)}`));}
  const history=el('details'),summary=el('summary','',`抽取记录（${pool.drawn?.length||0}）`);
  history.append(summary);
  if(pool.drawn?.length){const list=el('ol');for(const item of pool.drawn)list.append(el('li','',`${item.number}号 · ${ownerName(item.player_id)} · 第${item.turn}回合`));history.append(list);}
  else history.append(el('p','hint','尚未抽取。'));
  box.append(history);node.append(box);
}
function randomExcludeForm(){
  form('校正旧局已有线索编号',f=>{
    f.append(el('p','hint','仅供房主或本号揭示者排除旧局已经取得的编号。请输入1至20之间互不重复的整数，用逗号、顿号或空格分隔。只能排除仍在池内的编号，不能放回、重置或更改抽取历史。'));
    field(f,'需要排除的编号','values',{maxLength:100});
    const wrap=el('label','check-label'),check=el('input');check.type='checkbox';check.name='confirm';check.required=true;wrap.append(check,document.createTextNode('这些编号已在本局取得，我确认永久排除。'));f.append(wrap);
  },data=>{
    const pieces=data.get('values').trim().split(/[\s,，、;；]+/);
    if(!pieces.length||pieces.some(value=>!/^\d+$/.test(value)))throw new Error('请填写1至20之间的整数编号');
    const values=pieces.map(Number);
    if(values.some(value=>value<1||value>20)||new Set(values).size!==values.length)throw new Error('编号须为1至20，且不能重复');
    return act('haunt_random',{operation:'exclude',values});
  },'haunt_random');
}
function renderAlienTransition(node){
  const h=state.haunt,transition=h.alien_transition;
  if(canPerform('reveal_identity'))node.append(permit(button('确认非血清致死并宣告转化',()=>confirmAction('宣告第三阶段转化','仅在你已是奸徒、已标记死亡，且本次死亡并非血清造成时确认。将公开你的身份并开始转化；系统会保留转化回合，先跳过一次自己的回合，再在下一次自己的回合创建外星人。血清致死不能使用此入口。',()=>act('reveal_identity',{confirm:true,reason:'non_serum_death'}),'reveal_identity')),'reveal_identity'));
  if(!transition){
    if(h.subphase==='active'&&h.my_identity==='traitor'&&myEntity()?.status==='dead'&&!canPerform('reveal_identity'))node.append(permit(button('确认非血清死亡，开始转化',()=>confirmAction('开始外星人转化','你已公开奸徒身份。请再次确认本次死亡不是血清造成；先跳过一次自己的回合，再于下一次自己的回合创建外星人。',()=>act('haunt_special',{operation:'start_alien_transform',confirm:true}),'haunt_special')),'haunt_special'));
    return;
  }
  if(transition.cancelled){node.append(el('p','hint','已按血清永久死亡结算，外星人转化已取消。'));return;}
  if(transition.completed){node.append(el('p','hint','外星人转化已完成，请按本章控制自己的外星人。'));return;}
  node.append(el('p','hint',transition.can_create?'已跳过一次自己的回合。现在可以按本章创建自己的外星人。':transition.skipped_turn?'已跳过一次自己的回合，等待下一次自己的回合创建外星人。':'正在转化：先跳过下一次自己的回合，再于下一次自己的回合创建外星人。'));
  if(transition.can_create)node.append(permit(button('创建我的外星人',()=>monsterForm('alien')),'add_monster'));
  node.append(permit(button('确认血清使我永久死亡',()=>confirmAction('取消外星人转化','仅在本次已按本章注射血清、永久死亡时确认。确认后取消待转化状态，不能再通过本次死亡创建外星人。',()=>act('haunt_special',{operation:'cancel_alien_transform',confirm:true}),'haunt_special')),'haunt_special'));
}
function setMode(value){mode=value;$('cancel-mode').hidden=!mode;$('mode-text').textContent=mode?.prompt||(state&&!canPerform('turn_action')?`等待 ${ownerName(state.turn.player_id)} 的行动回合；掷骰、检定和属性调整仍可进行`:'选择房间查看详情，或选择棋子后移动');$('mode-bar').classList.toggle('working',Boolean(mode));}
$('cancel-mode').onclick=()=>setMode(null);

/* ---------------------------------------------------------------- details */
function selectRoom(id){
  if(mode?.type==='move'){moveToRoom(mode.entityId,id);return;}
  if(mode?.type==='connection'){const a=mode.first;setMode(null);connectionForm(a,id);return;}
  selected={kind:'room',id};board.selection=id;board.draw();renderDetail();
}
function focusRoom(id){if(!state.board.rooms[id])return;board.focusRoom(id);selectRoom(id);}
function selectEntity(id,focus=true){selected={kind:'entity',id};board.selection=id;if(focus)board.focusEntity(id);else board.draw();renderDetail();}
function explore(roomId,edge){
  if(!isPlayer()){toast('旁观者不能探索',true);return;}
  const entity=exploringEntity();
  if(!canPerform('draw_tile')||!entity||entity.status==='dead'||entity.position.room_instance_id!==roomId||(state.turn.stage==='monster'&&entity.kind!=='monster')){toast('请在自己的行动回合，从自己的探索者或本章可探索的已选怪物所在房间探索',true);return;}
  if(mode){toast('请先完成或取消当前目标选择',true);return;}
  attempt(async()=>{await act('draw_tile',{source_room_id:roomId,edge,entity_id:entity.instance_id});board.angle=0;renderPending();board.draw();});
}
function beginMove(entity){
  if(!entity)return;
  if(entity.status==='dead'){toast('已死亡的探索者不能移动',true);return;}
  if(!entity.can_move){toast('当前不能移动这个棋子（可能已死亡或不可见）',true);return;}
  setMode({type:'move',entityId:entity.instance_id,prompt:`移动 ${entity.name}：点击目的房间`});
}
function startMove(){
  const entity=selected?.kind==='entity'?state.entities[selected.id]:myEntity();
  if(!entity){toast('请先选择要移动的棋子',true);return;}
  beginMove(entity);
}
function moveToRoom(entityId,roomId){
  const def=catalog.rooms[state.board.rooms[roomId].definition_id];
  if(def.zones?.length){form('选择目的地区域',f=>field(f,'所在区域','zone',{options:def.zones.map(z=>[z.id,zoneNameLabel(z.id)])}),async data=>{await act('move_entity',{entity_id:entityId,target_room_instance_id:roomId,target_zone_id:data.get('zone')});setMode(null);selectRoom(roomId);},'move_entity');}
  else attempt(async()=>{await act('move_entity',{entity_id:entityId,target_room_instance_id:roomId,target_zone_id:null});setMode(null);selectRoom(roomId);});
}
function defaultDetail(){
  const box=el('div');
  box.append(el('span','eyebrow','HOUSE NOTES'),el('h2','','探索山屋'),el('p','muted','点击房间查看门窗、发现牌、地面物品与特殊规则。点击空门开始探索。'),el('p','hint','移动距离、路径、检定结果与复杂效果由玩家按规则结算。'));
  return box;
}
function renderDetail(){
  const node=$('detail');if(!selected)return;  const object=selected.kind==='room'?state.board.rooms[selected.id]:state.entities[selected.id];
  if(!object){selected=null;node.replaceChildren(el('p','muted','选中的对象已改变，请重新选择。'));return;}
  const signature=JSON.stringify([selected,object,state.card_zones,state.tokens,state.connections,state.entities,state.attachments,state.version,state.phase]);
  replaceIfChanged(node,signature,n=>selected.kind==='room'?roomDetail(n,object):entityDetail(n,object));
  refreshPermissions();
}
function roomDetail(node,room){
  const def=catalog.rooms[room.definition_id];
  node.append(el('span','eyebrow',`${floors[room.floor]} · ${room.x}, ${room.y}`),el('h2','',def.name_zh),el('div','detail-en',def.name_en));
  const info=[];if(room.windows?.length)info.push(`朝外窗 ${room.outward_windows.length} · 假窗 ${room.windows.length-room.outward_windows.length}`);if(def.is_outdoor)info.push('露天房间');if(room.virtual)info.push('本局安全区域');if(info.length)node.append(el('p','hint',info.join(' / ')));
  if(def.printed_symbols&&Object.keys(def.printed_symbols).length)node.append(el('p','hint','印刷符号：'+Object.entries(def.printed_symbols).map(([k,v])=>`${decks[k]||'特殊'} ${v}`).join(' · ')));
  if(def.discovery_draw){
    node.append(el('p','',room.discovery_claimed?'发现牌已处理（每间房只能触发一次）':`发现牌待领取 ${room.discovery_remaining} 张`));
    if(!room.discovery_claimed&&isPlayer()){
      node.append(permit(button('领取发现牌',()=>attempt(()=>act('claim_discovery',{room_instance_id:room.instance_id})),'primary'),'claim_discovery',myEntity()?.position.room_instance_id===room.instance_id));
      if([16,25,35].includes(state.haunt.number)&&state.turn.player_id===myId())node.append(permit(button('按本章规则跳过发现牌',()=>confirmAction('确认跳过发现牌','请先阅读本章规则，确认当前角色和房间满足跳过发现牌的条件。确认后只将该房间的发现牌标记为已处理，不会抽牌。',()=>act('skip_discovery',{room_instance_id:room.instance_id,confirm:true}),'skip_discovery')),'skip_discovery',myEntity()?.position.room_instance_id===room.instance_id));
    }
  }
  node.append(rulesNode(def.rules));if(def.notes_zh)node.append(el('p','hint',def.notes_zh));
  if(def.zones?.length)node.append(el('p','hint','区域：'+def.zones.map(z=>zoneNameLabel(z.id)).join(' / ')));
  const names={is_empty:'已搜空',is_open:'已打开',last_used_turn_id:'上次使用回合',last_used_traitor_monster_round_id:'奸徒/怪物使用回合'};
  for(const[key,value]of Object.entries(room.state||{}))node.append(el('p','hint',`${names[key]||'房间状态'}：${value===true?'是':value===false?'否':value??'未记录'}`));
  for(const entity of Object.values(state.entities).filter(e=>e.position.room_instance_id===room.instance_id))node.append(button(`${entity.name}${entity.position.zone_id?' · '+zoneNameLabel(entity.position.zone_id):''}${entity.status==='dead'?' · 已死亡':''}`,()=>selectEntity(entity.instance_id),'quiet'));
  const cards=state.card_zones['room:'+room.instance_id]||[];
  if(cards.length)node.append(button(`地上物品 (${cards.length})`,()=>showCards('room:'+room.instance_id)));
  if(room.used_by?.length)node.append(el('p','hint',`本局已领取一次性收益：${room.used_by.map(e=>state.entities[e]?.name||'探索者').join('、')}`));
  const actions=el('div','detail-actions');
  if(isPlayer()){
    const entity=myEntity();
    actions.append(permit(button('移动至此',()=>{if(!entity)return;moveToRoom(entity.instance_id,room.instance_id);},'primary'),'move_entity',Boolean(entity&&entity.status!=='dead'&&entity.can_move&&entity.position.room_instance_id!==room.instance_id)));
    actions.append(permit(button('添加标记',()=>tokenForm(room.instance_id)),'add_token'),permit(button('建立连接',()=>setMode({type:'connection',first:room.instance_id,prompt:'选择连接的另一个房间'})),'add_connection'));
    if(!room.virtual&&state.board.tiles[room.tile_instance_id]){
      actions.append(permit(button('移动 / 旋转板块',()=>tileForm(room.tile_instance_id)),'edit_tile'),permit(button('修改房间',()=>roomForm(room.instance_id)),'edit_room'),permit(button('记录一次性收益',()=>benefitForm(room.instance_id)),'room_benefit'));
      const canReturn=catalog.tiles[state.board.tiles[room.tile_instance_id].definition_id].in_exploration_deck;
      const returnButton=permit(button('放回牌堆',()=>confirmAction('房间放回牌堆','请先移走此板块上的棋子、卡牌和标记，并删除相关连接。确认后整块房间回到探索牌堆底。',()=>act('remove_tile',{tile_id:room.tile_instance_id}),'remove_tile')),'remove_tile',canReturn);
      if(!canReturn)returnButton.title='起始房间不属于探索牌堆';
      actions.append(returnButton,permit(button('本局永久移除房间',()=>confirmAction('本局永久移除房间','此操作移除整个房间板块，且不会放回探索牌堆。请先清理板块上的所有棋子、标记、地面卡牌和连接，再按本章确认。',()=>act('permanently_remove_room',{room_instance_id:room.instance_id,confirm:true}),'permanently_remove_room'),'danger'),'permanently_remove_room'));
    }
    if(def.id==='vault')actions.append(permit(button('确认开库成功',()=>confirmAction('领取开库奖励','请先按规则完成知识检定。确认后抽两张物品，并把金库标记为已空。',()=>act('open_vault',{room_instance_id:room.instance_id,confirm_success:true}),'open_vault')),'open_vault',myEntity()?.position.room_instance_id===room.instance_id));
  }
  node.append(actions);
  for(const token of Object.values(state.tokens).filter(t=>t.position.room_instance_id===room.instance_id)){const row=el('div','counter',`${token.label}：${token.value}`);if(isPlayer())row.append(permit(button('调整',()=>editTokenForm(token),'quiet'),'edit_token'));node.append(row);}
  for(const connection of Object.values(state.connections)){if(connection.a.room_instance_id!==room.instance_id&&connection.b.room_instance_id!==room.instance_id)continue;const row=el('div','counter',`${connection.enabled?'':'停用 · '}${connection.label} · ${connection.directed?'单向':'双向'}`);if(isPlayer())row.append(permit(button('设置',()=>editConnectionForm(connection),'quiet'),'edit_connection'));node.append(row);}
}
function entityDetail(node,entity){
  const explorer=entity.kind==='explorer',char=explorer?catalog.characters[entity.character_id]:null,controls=entity.is_controller||entity.shared_monster&&entity.can_control;
  node.append(el('span','eyebrow',explorer?'EXPLORER':entity.shared_monster?'SHARED MONSTER':'HAUNT ENTITY'),el('h2','',entity.name+attachmentSuffix(entity.instance_id)));
  if(attachmentList(entity.instance_id).length)node.append(el('p','attachment-labels','△ '+attachmentText(entity.instance_id)));
  node.append(el('p','hint',`${roomName(entity.position.room_instance_id)}${entity.position.zone_id?' · '+zoneNameLabel(entity.position.zone_id):''} · ${({alive:'存活',stunned:'眩晕',dead:'死亡'})[entity.status]}${entity.status==='dead'?'（物品已掉落在所在房间）':''}`));
  if(explorer&&entity.is_controller&&isPlayer()){
    const row=el('div','detail-actions');
    row.append(permit(button('移动',()=>beginMove(entity),'primary'),'move_entity',Boolean(entity.can_move&&entity.status!=='dead')));
    row.append(permit(button('状态 / 死亡',()=>entityStateForm(entity)),'edit_entity'),permit(button('身体 / 精神伤害',()=>damageForm(entity)),'damage'));
    node.append(row);
  }else if(isPlayer()&&entity.can_move&&!controls){
    const row=el('div','detail-actions');
    row.append(permit(button('移动',()=>beginMove(entity),'primary'),'move_entity'));
    row.append(el('span','hint','朋友局中任何玩家都可以按口头指令移动；属性、伤害和卡牌仍按效果结算。'));
    node.append(row);
  }
  if(!explorer&&controls&&isPlayer()){
    const row=el('div','detail-actions');row.append(permit(button('移动',()=>beginMove(entity),'primary'),'move_entity',entity.can_move));row.append(permit(button('状态',()=>entityStateForm(entity)),'edit_entity'),permit(button('身体 / 精神伤害',()=>damageForm(entity)),'damage'),permit(button('移除',()=>confirmAction('移除棋子','确认移除这个剧本棋子？',()=>act('remove_entity',{entity_id:entity.instance_id}),'remove_entity')),'remove_entity'));node.append(row);
  }
  if(isPlayer()&&(state.haunt.attachment_options?.length||attachmentList(entity.instance_id).length))node.append(permit(button('附着标记',()=>attachmentForm(entity)),'attachment'));
  if(entity.shared_monster){
    const row=el('div','detail-actions'),held=state.card_zones['monster:'+entity.instance_id]||[],pending=state.card_zones['pending_monster:'+entity.instance_id]||[];
    if(isPlayer())row.append(permit(button('抽取卡牌',()=>monsterDrawForm(entity)),'draw_card',entity.can_control&&entity.status!=='dead'));
    row.append(localButton(`持有卡牌 (${held.length})`,()=>showCards('monster:'+entity.instance_id)));
    if(pending.length)row.append(localButton(`等待结算 (${pending.length})`,()=>showCards('pending_monster:'+entity.instance_id)));
    node.append(row);
  }
  for(const[t,label]of Object.entries(traits)){
    const track=el('div','track');const heading=el('div','track-title');const val=entity.traits[t];heading.append(el('span','',label),el('b','',val===null?'无此属性':explorer?String(char.traits[t].track[val]):String(val)));track.append(heading);
    if(explorer){
      const cells=el('div','track-cells');
      char.traits[t].track.forEach((value,index)=>{
        const cell=el('span','track-cell',index===0?'☠':String(value));
        cell.classList.toggle('death',index===0);cell.classList.toggle('start',index===char.traits[t].start_index);cell.classList.toggle('current',index===val);
        cell.title=`第 ${index} 格${index===char.traits[t].start_index?' · 初始格':''}${entity.can_control&&isPlayer()?' · 点击直接调整':''}`;
        if(entity.can_control&&isPlayer()){cell.classList.add('adjustable');cell.onclick=()=>adjustCell(entity,t,index);}
        cells.append(cell);
      });
      track.append(cells);
      if(entity.can_control&&isPlayer())track.append(el('p','detail-hint','点击轨道格直接调整；作祟中点到骷髅格会询问是否确认死亡。'));
    }
    if(controls&&isPlayer()){
      const controls=el('div','track-controls');
      if(!explorer)controls.append(permit(button('调整',()=>traitForm(entity,t)),'adjust_trait'));
      if(val!==null&&val!==0)controls.append(permit(button('此属性检定',()=>attempt(()=>act('roll_dice',{entity_id:entity.instance_id,trait:t,purpose:`${entity.name} · ${label}检定`}))),'roll_dice'));
      if(explorer)controls.append(el('span','','· 初始格'));
      track.append(controls);
    }
    node.append(track);
  }
  if(explorer){const pid=Object.keys(state.players).find(p=>state.players[p].entity_id===entity.instance_id),cards=state.card_zones['player:'+pid]||[];node.append(button(`持有卡牌 (${cards.length})`,()=>showCards('player:'+pid)));}
}
function monsterDrawForm(entity){
  form(entity.name+' · 抽取卡牌',f=>{field(f,'牌种','deck',{options:Object.entries(decks)});f.append(el('p','hint','卡牌由这只共享怪物持有并公开。事件会进入它的等待结算区域，全桌入座玩家均可按卡面结算。'));},data=>act('draw_card',{deck:data.get('deck'),entity_id:entity.instance_id}),'draw_card');
}
function privateMarkersForm(){
  const markers=state.haunt.private_markers;
  if(!isPlayer()||![34,43].includes(state.haunt.number)||!markers)return;
  const box=el('div');box.append(el('p','hint','仅你可见。这里不展示其他人的标记或持有数量。操作不会公开编号，也不会自动更新系统初始身份；后续转变请按本章自行判断。'));
  for(const item of markers.hand||[]){
    const row=el('div','private-marker-row');row.append(el('strong','',item.label||String(item.id)));
    if(markers.can_trade)row.append(permit(button('转交 / 交换',()=>privateMarkerTransferForm(item),'quiet'),'private_marker'));
    box.append(row);
  }
  if(!markers.hand?.length)box.append(el('p','hint','你当前没有持有标记。'));
  if(markers.can_trade)box.append(permit(button('双方各随机交换一枚',()=>privateMarkerTransferForm(null)),'private_marker'));
  else box.append(el('p','hint',state.haunt.number===34?'本章标记只读，不能转移。':state.phase==='finished'?'本局已结束，标记仅供回看。':'你当前没有可转交的标记，仍可接收其他玩家交来的标记。'));
  open('持有标记 · 仅你可见',box);
}
function privateMarkerTransferForm(marker){
  form(marker?'转交或交换自己的标记':'双方随机交换标记',f=>{
    f.append(el('p','hint',marker?`将操作你持有的“${marker.label||marker.id}”。交换时由服务器随机选取对方的一枚标记；不会展示对方的手牌。`:'服务器从双方各随机选择一枚标记交换，不展示对方的手牌。'));
    if(marker)field(f,'操作','operation',{options:[['transfer','转交这一枚'],['exchange','以这一枚交换对方随机一枚']]});
    field(f,'接收或交换对象','other_player_id',{options:playerOptions().filter(([id])=>id!==myId())});
  },async data=>{
    await act('private_marker',{operation:marker?data.get('operation'):'exchange',other_player_id:data.get('other_player_id'),...(marker?{token_id:marker.id}:{})});
    privateMarkersForm();return false;
  },'private_marker');
}
function attachmentForm(entity){
  const box=el('div');box.append(el('p','hint',`${entity.name}的附着状态。仅使用本章提供的标记类型；是否满足条件由玩家按章节确认。`));
  const current=el('div');
  for(const item of attachmentList(entity.instance_id)){
    const row=el('div','counter');row.append(el('span','',item.label),permit(button('移除',()=>confirmAction('移除附着标记',`确认移除${entity.name}的“${item.label}”？`,()=>act('attachment',{operation:'remove',entity_id:entity.instance_id,attachment_id:item.id}),'attachment',()=>attachmentForm(state.entities[entity.instance_id]||entity)),'quiet'),'attachment'));current.append(row);
  }
  if(!current.children.length)current.append(el('p','hint','当前没有附着标记。'));box.append(current);
  const choices=state.haunt.attachment_options||[];
  if(choices.length){
    const select=el('select');for(const item of choices)select.append(option(item.id,item.label));const label=el('label','','本章标记');label.append(select);box.append(label,permit(button('添加附着',()=>attempt(async()=>{await act('attachment',{operation:'add',entity_id:entity.instance_id,kind:select.value});attachmentForm(state.entities[entity.instance_id]||entity);}),'primary'),'attachment'));
  }
  open('附着标记 · '+entity.name,box);
}
function adjustCell(entity,trait,index){
  if(entity.traits[trait]===index)return;
  const commit=(lethal=false)=>act('adjust_trait',{entity_id:entity.instance_id,trait,index,lethal});
  if(state.phase==='haunt'&&index===0&&entity.status!=='dead'){
    const box=el('div');box.append(el('p','','这个属性将降到骷髅格。基础规则视为死亡；本章若有特殊规定，可只调整数值。死亡会掉落持有卡牌并跳过回合。'));
    const row=el('div','modal-footer');row.append(button('取消',close),permit(button('只调整数值',()=>attempt(async()=>{await commit(false);close();}),'adjust_trait'),'adjust_trait'),permit(button('确认死亡',()=>attempt(async()=>{await commit(true);close();}),'danger'),'adjust_trait'));
    box.append(row);open('属性降到骷髅格',box);return;
  }
  attempt(()=>commit(false));
}
function traitForm(entity,trait){form(`${entity.name} · 调整${traits[trait]}`,f=>field(f,'直接属性值（留空表示没有）','value',{type:'number',min:0,max:100,value:entity.traits[trait]??'',required:false}),data=>act('adjust_trait',{entity_id:entity.instance_id,trait,value:data.get('value')===''?null:Number(data.get('value'))}),'adjust_trait');}
function entityStateForm(entity){form('调整棋子状态',f=>{field(f,'存活状态','status',{options:[['alive','存活'],['stunned','眩晕'],['dead','死亡']],value:entity.status});if(entity.kind!=='explorer'){field(f,'名称','name',{value:entity.name,maxLength:60});field(f,'可见性','visibility',{options:entity.shared_monster?[['public','所有玩家可见']]:[['public','所有玩家可见'],['controller','仅控制者可见']],value:entity.visibility});}if(entity.kind==='explorer')f.append(el('p','hint','标记死亡后，持有的卡牌会掉落在当前房间，若正轮到本人则自动跳过回合。'));},data=>act('edit_entity',{entity_id:entity.instance_id,status:data.get('status'),...(entity.kind!=='explorer'?{name:data.get('name'),visibility:data.get('visibility')}:{})}),'edit_entity');}
function damageForm(entity){if(entity.kind!=='explorer'){toast('怪物伤害请按章节通过状态或属性调整结算');return;}form('分配身体或精神伤害',f=>{
  f.append(el('p','hint','伤害按轨道下降格数分配。探索阶段此工具最低降至第 1 格；作祟后可到骷髅格。'));
  const kind=field(f,'伤害类型','kind',{options:[['physical','身体：力量 / 速度'],['mental','精神：理智 / 知识']]});field(f,'伤害总量','amount',{type:'number',min:1,max:100,value:1});const a=field(f,'力量下降格数','a',{type:'number',min:0,max:100,value:1}),b=field(f,'速度下降格数','b',{type:'number',min:0,max:100,value:0});
  kind.onchange=()=>{a.parentNode.firstChild.textContent=kind.value==='physical'?'力量下降格数':'理智下降格数';b.parentNode.firstChild.textContent=kind.value==='physical'?'速度下降格数':'知识下降格数';};
  const lethal=el('input');lethal.type='checkbox';lethal.name='lethal';lethal.checked=true;const wrap=el('label','check-label');wrap.append(lethal,document.createTextNode('作祟中任一属性降到骷髅即确认死亡（本章另有规定时可取消）'));f.append(wrap);
},data=>{const pair=data.get('kind')==='physical'?['might','speed']:['sanity','knowledge'];return act('damage',{entity_id:entity.instance_id,damage_type:data.get('kind'),amount:Number(data.get('amount')),lethal:Boolean(data.get('lethal')),allocation:{[pair[0]]:Number(data.get('a')),[pair[1]]:Number(data.get('b'))}});},'damage');}

/* ------------------------------------------------------------------ cards */
function showCards(zoneFilter){
  zoneFilter=zoneFilter||'settled';
  const box=el('div');const select=el('select');select.append(option('settled','已结算卡牌（最新在前）'),option('pending:'+myId(),`我的等待结算（${(state.card_zones['pending:'+myId()]||[]).length}）`),option('events','事件记录（含已结算）'),option('all','所有已揭示卡牌'));for(const[zone,ids]of Object.entries(state.card_zones))if(zone!=='pending:'+myId()&&zone!=='pending:resolution'&&(ids.length||zone===zoneFilter))select.append(option(zone,zoneLabel(zone,state,catalog)));if(![...select.options].some(item=>item.value===zoneFilter))select.append(option(zoneFilter,zoneLabel(zoneFilter,state,catalog)));select.value=zoneFilter;box.append(select);const grid=el('div','cards-grid');box.append(grid);
  const handlers={transfer:transferForm,discard:id=>confirmAction('本局移出卡牌','该牌将留在本局移出区，不会自动回到牌堆。需要时仍可手动放回。',async()=>{await act('transfer_card',{card_id:id,target_zone:'discard:'+catalog.cards[id].type});},'transfer_card',()=>showCards(select.value)),returnDeck:id=>returnCardForm(id,()=>showCards(select.value)),state:cardStateForm,effect:cardEffectForm,resolve:(id,keep,entityId)=>attempt(async()=>{await act('resolve_event',{card_id:id,keep,...(entityId?{entity_id:entityId}:{})});showCards(keep&&entityId?'active_monster:'+entityId:'settled');})};
  const draw=()=>{
    grid.replaceChildren();
    if(select.value==='settled'){
      for(const id of state.settled_card_ids||[]){const zone=Object.keys(state.card_zones).find(z=>state.card_zones[z].includes(id));grid.append(cardNode(catalog.cards[id],zone,state,catalog,handlers));}
    }else if(select.value==='events'){
      for(const[zone,ids]of Object.entries(state.card_zones)){
        if(zone.startsWith('deck:'))continue;
        for(const id of ids)if(catalog.cards[id]?.type==='event')grid.append(cardNode(catalog.cards[id],zone,state,catalog,handlers));
      }
    }else{
      for(const[zone,ids]of Object.entries(state.card_zones)){if(select.value!=='all'&&select.value!==zone)continue;for(const id of ids)grid.append(cardNode(catalog.cards[id],zone,state,catalog,handlers));}
    }
    if(!grid.children.length)grid.append(el('p','empty',select.value==='settled'?'暂无已结算的卡牌。':select.value==='events'?'还没有已揭示的事件牌。':'此区域暂无卡牌。'));
  };
  select.onchange=draw;draw();open('卡牌与持续效果',box);
}
function returnCardForm(id,after=close){
  confirmAction('放回牌堆 · '+catalog.cards[id].name_zh,'确认将此牌洗回对应牌堆？'+(catalog.cards[id].type==='omen'?'已揭示预兆数会减 1，本牌尚未进行的作祟检定会取消。':''),async()=>{
    await act('return_card',{card_id:id});
    for(const entry of state.log)if(entry.game_id===state.game_id&&(entry.card_draws||[]).some(draw=>draw.card_id===id&&draw.player_id===myId()))dismissedEvents.add(entry.version+':'+id);
    dismissedEvents.add('legacy:'+id);
    localSet('house-draw-popups:'+state.game_id+':'+myId(),JSON.stringify([...dismissedEvents].slice(-400)));
    renderEventPopup();
  },'return_card',after);
}
function transferForm(cardId){form(`转移 · ${catalog.cards[cardId].name_zh}`,f=>{
  const options=[...playerOptions().map(([id,name])=>['player:'+id,name+'持有']),...sharedMonsterEntities().map(entity=>['monster:'+entity.instance_id,entity.name+'持有']),...playerOptions().map(([id,name])=>['active:'+id,name+'的持续效果']),...roomOptions().map(([id,name])=>['room:'+id,name+'地面'])];field(f,'目标区域','target',{options});f.append(el('p','hint','物品获得、失去及转交条件按卡面结算；属性不会自动改变。'));f.append(el('p','hint','卡牌效果强制交换时，可在他人回合直接把牌转给任意玩家、共享怪物或房间。'));
},data=>act('transfer_card',{card_id:cardId,target_zone:data.get('target')}),'transfer_card');}
function cardStateForm(cardId){const current=state.card_states[cardId]||{};form('调整卡牌状态',f=>{const keys=Object.keys(current),options=keys.length?keys.map(k=>[k,({is_on:'开关',is_worn:'佩戴',is_active:'生效',remaining_uses:'剩余次数',marker:'标记'})[k]||'当前状态']):[['note','效果记录']];field(f,'状态项目','key',{options});field(f,'值的类型','type',{options:[['text','文字'],['boolean','是 / 否'],['number','整数']]});field(f,'新值','value',{value:keys.length?String(current[keys[0]]??''):''});f.append(el('p','hint','开关请填“是”或“否”；整数请直接填写数字。'));},data=>{let value=data.get('value');if(data.get('type')==='boolean')value=['是','true','1'].includes(value);else if(data.get('type')==='number'){value=Number(value);if(!Number.isInteger(value))throw new Error('请输入整数');}return act('set_card_state',{card_id:cardId,key:data.get('key'),value});},'set_card_state');}

/* --------------------------------------------------------- card effects UI */
function fmtDeckItem(deck,id){if(deck==='tile')return catalog.rooms[catalog.tiles[id].room_ids[0]].name_zh;return catalog.cards[id].name_zh+' ('+catalog.cards[id].name_en+')';}
function reorderForm(deck='tile',count=3){
  const box=el('div');box.append(el('p','hint','仅你可见。按从上到下的顺序查看顶部，可调整顺序后放回。'));
  const deckSelect=el('select');for(const[k,label]of [...Object.entries(decks),['tile','房间板块']])deckSelect.append(option(k,label));deckSelect.value=deck;
  const countInput=el('input');countInput.type='number';countInput.min='1';countInput.max='20';countInput.value=String(count);
  const row=el('div','form-row');const l1=el('label','', '牌堆');l1.append(deckSelect);const l2=el('label','','查看数量');l2.append(countInput);row.append(l1,l2);box.append(row);
  const footer=el('div','modal-footer');footer.append(button('取消',close),permit(button('秘密查看',()=>attempt(async()=>{await act('deck_tool',{deck:deckSelect.value,operation:'inspect_top',count:Number(countInput.value)});renderReorder(deckSelect.value);})),'deck_tool'));box.append(footer);
  open('秘密查看并重排牌堆顶',box);
}
function renderReorder(deck){
  const peek=state.deck_inspection;
  if(!peek||peek.deck!==deck){toast('没有可用的查看结果',true);return;}
  let ids=[...peek.ids];
  const box=el('div');box.append(el('p','hint',`仅你可见 · 当前顶部 ${ids.length} 张/块。用上下按钮调整顺序，然后放回牌堆顶。`));
  const list=el('ol','reorder-list');
  const draw=()=>{list.replaceChildren();ids.forEach((id,index)=>{const li=el('li');li.append(el('span','',fmtDeckItem(deck,id)));const up=button('↑',()=>{if(index>0){[ids[index-1],ids[index]]=[ids[index],ids[index-1]];draw();}},'quiet'),down=button('↓',()=>{if(index<ids.length-1){[ids[index+1],ids[index]]=[ids[index],ids[index+1]];draw();}},'quiet');up.disabled=index===0;down.disabled=index===ids.length-1;li.append(up,down);list.append(li);});};
  draw();box.append(list);
  const footer=el('div','modal-footer');footer.append(button('取消',close),permit(button('确认顺序',()=>attempt(async()=>{await act('deck_tool',{deck,operation:'reorder_top',card_ids:ids});close();toast('牌堆顶部顺序已保存');})),'deck_tool'));box.append(footer);open('秘密查看结果',box);
}
function cardEffectForm(cardId){
  const box=el('div');
  box.append(el('p','','《'+catalog.cards[cardId].name_zh+'》可以秘密查看牌堆顶部，或查看几张房间牌并选一张放到房间牌堆顶。'));
  const row=el('div','modal-footer');
  row.append(button('查看并重排牌堆顶',()=>reorderForm('tile',3)),button('查看房间并指定置顶',()=>attempt(async()=>{await act('card_effect',{card_id:cardId,operation:'room_peek',count:3});renderRoomChoice(cardId);})),button('取消',close));
  box.append(row);open('卡牌效果 · '+catalog.cards[cardId].name_zh,box);
}
function renderRoomChoice(cardId){
  const peek=state.deck_inspection;
  if(!peek||peek.kind!=='room_choice'){toast('没有可用的房间查看结果',true);return;}
  const box=el('div');box.append(el('p','hint','仅你可见。选择一张放在房间牌堆顶，下一次探索必定抽到它；其余牌会重新洗匀。'));
  const list=el('div','choice-list');
  for(const id of peek.ids){const label=el('button','',`${fmtDeckItem('tile',id)}`);label.onclick=()=>attempt(async()=>{await act('card_effect',{card_id:cardId,operation:'choose_room_top',tile_id:id});close();toast('已放到房间牌堆顶');});list.append(label);}
  box.append(list,el('div','modal-footer',''));
  const footer=box.lastElementChild;footer.append(button('取消',close));open('选择一张房间牌放在牌堆顶',box);
}
function openCardEffectPicker(){
  const zones=['pending:'+myId(),'player:'+myId(),'active:'+myId()];
  const ids=[...new Set(zones.flatMap(zone=>(state.card_zones[zone]||[]).filter(id=>id===OWN_EFFECT_CARD)))];
  if(!ids.length){toast('当前没有可自动执行的卡牌效果；请按卡面手动结算',true);return;}
  const box=el('div');box.append(el('p','hint','这些效果会使用服务器保存的牌堆顺序，刷新不会改变结果。'));
  for(const id of ids){const row=el('div','counter',catalog.cards[id].name_zh);row.append(button('使用效果',()=>cardEffectForm(id),'quiet'));box.append(row);}
  open('卡牌效果',box);
}

/* ----------------------------------------------------------- deck retrieval */
function retrieveForm(){
  const box=el('div');box.append(el('p','hint','按卡牌或房间效果定向检索。确认后把所选牌/房间放到对应牌堆顶，下一次抽取必定命中；牌堆顺序会保存。'));
  const deckSelect=el('select');deckSelect.append(option('item','物品牌'),option('omen','预兆牌'),option('event','事件牌'),option('tile','房间板块'));
  const choice=el('select');
  const update=()=>{
    choice.replaceChildren();
    const deck=deckSelect.value;
    if(deck==='tile'){
      const placed=new Set(Object.values(state.board.tiles).map(t=>t.definition_id));
      if(state.pending.tile)placed.add(state.pending.tile.definition_id);
      const rooms=Object.values(catalog.tiles).filter(t=>t.in_exploration_deck&&!placed.has(t.id));
      for(const tile of rooms)choice.append(option('room:'+tile.id,`${catalog.rooms[tile.room_ids[0]].name_zh}（${tile.allowed_floors.map(f=>floors[f]).join(' / ')}）`));
      for(const tile of Object.values(state.board.tiles)){
        const def=catalog.tiles[tile.definition_id];
        if(def.allowed_floors.length<2)continue;
        for(const floor of def.allowed_floors)choice.append(option(`move:${tile.instance_id}:${floor}`,`${catalog.rooms[def.room_ids[0]].name_zh} · 移到${floors[floor]}`));
      }
      if(!choice.children.length)choice.append(option('','这一层已没有可检索的房间'));
    }else{
      for(const card of Object.values(catalog.cards).filter(c=>c.type===deck).sort((a,b)=>a.name_zh.localeCompare(b.name_zh,'zh')))choice.append(option(card.id,`${card.name_zh} (${card.name_en})`));
    }
  };
  deckSelect.onchange=update;update();
  const l1=el('label','','检索内容');l1.append(deckSelect);const l2=el('label','','具体牌 / 房间');l2.append(choice);box.append(l1,l2);
  const footer=el('div','modal-footer');footer.append(button('取消',close),permit(button('确认定向检索',()=>attempt(async()=>{
    const value=choice.value;
    if(!value)throw new Error('没有可检索的内容');
    if(value.startsWith('move:')){const[,tileId,floor]=value.split(':');await act('deck_tool',{deck:'tile',operation:'move_room',tile_id:tileId,floor});}
    else if(value.startsWith('room:')){await act('deck_tool',{deck:'tile',operation:'search_top',tile_id:value.slice(5)});}
    else await act('deck_tool',{deck:deckSelect.value,operation:'search_top',card_id:value});
    close();toast('已放到牌堆顶，下一次抽取必定命中');
  })),'deck_tool'));box.append(footer);open('定向检索',box);
}

/* --------------------------------------------------------------- activity */
function renderActivity(){
  replaceIfChanged($('log'),JSON.stringify([state.log,state.dice_history]),node=>{
    node.replaceChildren();
    const entries=state.log.map(entry=>({...entry,dice_results:[...(entry.dice_results||[])]}));
    const linked=new Set(entries.flatMap(entry=>entry.dice_results.map(roll=>roll.id)));
    for(const roll of state.dice_history){
      if(linked.has(roll.id))continue;
      const rollTime=Date.parse(roll.time);
      const matching=entries.filter(entry=>['掷骰','作祟检定'].includes(entry.message)&&(!entry.actor||entry.actor===roll.player_id)&&Date.parse(entry.time)>=rollTime&&Date.parse(entry.time)-rollTime<3000).sort((a,b)=>Date.parse(a.time)-Date.parse(b.time))[0];
      if(matching)matching.dice_results.push(roll);
      else entries.push({actor:roll.player_id,message:roll.purpose,time:roll.time,dice_results:[roll]});
    }
    entries.sort((a,b)=>Date.parse(b.time)-Date.parse(a.time)||(b.version||0)-(a.version||0));
    const visibleCards=item=>(item.card_ids||[]).filter(id=>catalog.cards[id]);
    node.classList.toggle('has-card-effects',entries.some(item=>visibleCards(item).length));
    for(const item of entries){
      const li=el('li');li.dataset.version=String(item.version||'');li.append(el('span','',item.actor?ownerName(item.actor):'桌边玩家'),document.createTextNode(` · ${item.message}${item.version?' · v'+item.version:''}`));
      for(const roll of item.dice_results){
        const line=el('div','dice-line');line.dataset.diceId=roll.id;line.append(el('span','muted',roll.purpose));
        for(const value of roll.values)line.append(el('span','die',String(value)));
        line.append(el('b','dice-total',String(roll.total)));
        if(roll.modifier)line.append(el('span','hint',`含修正 ${roll.modifier}`));
        li.append(line);
      }
      if(item.identity_dealt_notice)li.append(el('p','identity-dealt',item.identity_dealt_notice));
      if(item.identity_change)li.append(el('p','identity-change',`公开转变：${item.identity_change.player_name} → ${item.identity_change.label}（敌方）。`));
      if(item.haunt_announcement){
        const a=item.haunt_announcement,notice=el('div','haunt-announcement');
        notice.append(el('strong','',`${a.triggered?'预兆生效':'手动指定作祟'} · 作祟 ${a.number}`),el('p','',`房间：${a.room_name}`),el('p','',`预兆牌：${a.omen_name}`),el('p','',`触发者：${a.revealer_name}`),el('p','',`奸徒：${a.traitor_label}`));li.append(notice);
      }
      const ids=visibleCards(item);
      if(ids.length){const cards=el('div','log-cards');for(const id of ids)if(catalog.cards[id])cards.append(cardNode(catalog.cards[id],null,state,catalog,null,{readOnly:true}));li.append(cards);}
      node.append(li);
    }
  });
}

/* -------------------------------------------------------------- placement */
function placePending(){
  const pending=state.pending.tile;if(!pending||pending.player_id!==myId())return;
  attempt(async()=>{await act('place_tile',{rotation:board.angle});board.angle=0;setMode(null);});
}
function renderPending(){
  const pending=state.pending.tile,node=$('placement-overlay');node.hidden=!pending;if(!pending)return;
  replaceIfChanged(node,JSON.stringify([pending,board.angle,myId()]),n=>{
    const name=catalog.rooms[catalog.tiles[pending.definition_id].room_ids[0]].name_zh;
    const mine=pending.player_id===myId();
    n.append(el('b','',`待放置：${name} · ${board.angle}°`),el('p','hint',mine?'点击地图上的虚线房间可直接放置；抽取结果已保存，刷新不会换牌。':`等待 ${ownerName(pending.player_id)} 放置。抽取结果已保存。`));
    if(mine){
      const row=el('div','placement-actions');
      row.append(button('↶ 90°',()=>{board.angle=(board.angle+270)%360;renderPending();board.draw();}),button('90° ↷',()=>{board.angle=(board.angle+90)%360;renderPending();board.draw();}),permit(button('确认放置',placePending,'primary'),'place_tile'),permit(button('归还牌堆底',()=>confirmAction('归还待放板块','这会把已抽出的板块放回探索牌堆底。仅用于纠错。',()=>act('return_tile'),'return_tile')),'return_tile'));
      n.append(row);
    }
  });
}

/* ------------------------------------------------------------------ tools */
function diceForm(){form('掷骰',f=>{field(f,'用途','purpose',{value:'普通属性检定',maxLength:80});field(f,'骰数','count',{type:'number',min:1,max:100,value:3});field(f,'结果修正','modifier',{type:'number',min:-100,max:100,value:0});f.append(el('p','hint','每枚骰子等概率为 0、1、2。结果由服务器产生并保存，并一直保留在公屏记录中。'));},data=>act('roll_dice',{count:Number(data.get('count')),modifier:Number(data.get('modifier')),purpose:data.get('purpose')}),'roll_dice');}
function tokenForm(defaultRoom){form('添加房间标记',f=>{field(f,'名称','label',{maxLength:60});field(f,'形状','shape',{options:[['circle','圆形'],['square','方形'],['triangle','三角形'],['pentagon','五边形']]});field(f,'颜色','color',{options:Object.keys(colors).map(c=>[c,({red:'红',green:'绿',blue:'蓝',yellow:'黄',purple:'紫',white:'白',orange:'橙',gray:'灰'})[c]]),value:'yellow'});field(f,'数量 / 数值','value',{type:'number',min:-9999,max:9999,value:1});locationFields(f,defaultRoom);},data=>act('add_token',{label:data.get('label'),shape:data.get('shape'),color:data.get('color'),value:Number(data.get('value')),...positionData(data)}),'add_token');}
function editTokenForm(token){form('修改标记',f=>{field(f,'名称','label',{value:token.label,maxLength:60});field(f,'数量 / 数值','value',{type:'number',min:-9999,max:9999,value:token.value});locationFields(f,token.position.room_instance_id);f.append(permit(button('移除此标记',()=>confirmAction('移除标记','确认移除此标记？',()=>act('remove_token',{token_id:token.instance_id}),'remove_token'),'danger'),'remove_token'));},data=>act('edit_token',{token_id:token.instance_id,label:data.get('label'),value:Number(data.get('value')),...positionData(data)}),'edit_token');}
function connectionForm(first,second){form('添加特殊连接',f=>{field(f,'连接名称','label',{value:'秘密通道',maxLength:100});locationFields(f,first,'a','a_zone');locationFields(f,second,'b','b_zone');field(f,'方向','directed',{options:[['false','双向'],['true','从第一房间到第二房间']]});},data=>act('add_connection',{label:data.get('label'),a:positionData(data,'a','a_zone'),b:positionData(data,'b','b_zone'),directed:data.get('directed')==='true'}),'add_connection');}
function editConnectionForm(connection){form('修改连接',f=>{field(f,'名称','label',{value:connection.label,maxLength:100});field(f,'是否启用','enabled',{options:[['true','启用'],['false','停用']],value:String(connection.enabled)});field(f,'方向','directed',{options:[['false','双向'],['true','单向']],value:String(connection.directed)});f.append(permit(button('删除连接',()=>confirmAction('删除连接','确认删除此连接？',()=>act('remove_connection',{connection_id:connection.instance_id}),'remove_connection'),'danger'),'remove_connection'));},data=>act('edit_connection',{connection_id:connection.instance_id,label:data.get('label'),enabled:data.get('enabled')==='true',directed:data.get('directed')==='true'}),'edit_connection');}
function tileForm(tileId){const tile=state.board.tiles[tileId];form('移动或旋转整块板块',f=>{f.append(el('p','hint','组合板块一起旋转；神秘电梯内的棋子、标记和连接随房间一起移动。合法性之外的使用条件由玩家判断。'));field(f,'楼层','floor',{options:catalog.tiles[tile.definition_id].allowed_floors.map(id=>[id,floors[id]]),value:tile.floor});field(f,'横坐标','x',{type:'number',min:-100,max:100,value:tile.x});field(f,'纵坐标','y',{type:'number',min:-100,max:100,value:tile.y});field(f,'顺时针旋转','rotation',{options:[0,90,180,270].map(v=>[String(v),v+'°']),value:String(tile.rotation)});},data=>act('edit_tile',{tile_id:tileId,floor:data.get('floor'),x:Number(data.get('x')),y:Number(data.get('y')),rotation:Number(data.get('rotation'))}),'edit_tile');}
function specialTileForm(){form('特殊摆放探索板块',f=>{
  f.append(el('p','hint','供剧本设置与人工纠错使用，跳过普通探索接门步骤，但仍检查楼层与占格。准备阶段摆放的房间默认不抽发现牌。'));
  const placed=new Set(Object.values(state.board.tiles).map(t=>t.definition_id));if(state.pending.tile)placed.add(state.pending.tile.definition_id);
  field(f,'板块','definition',{options:Object.values(catalog.tiles).filter(t=>t.in_exploration_deck&&!placed.has(t.id)).map(t=>[t.id,catalog.rooms[t.room_ids[0]].name_zh])});
  field(f,'楼层','floor',{options:Object.entries(floors),value:board.floor});field(f,'横坐标','x',{type:'number',min:-100,max:100,value:0});field(f,'纵坐标','y',{type:'number',min:-100,max:100,value:1});field(f,'朝向','rotation',{options:[0,90,180,270].map(v=>[String(v),v+'°'])});
  const wrap=el('label','check-label'),check=el('input');check.type='checkbox';check.name='discovery_draw';wrap.append(check,document.createTextNode('本次按发现新房间处理卡牌符号（仅符合本章或卡牌条件时勾选）'));f.append(wrap);
},data=>act('manual_place_tile',{definition_id:data.get('definition'),floor:data.get('floor'),x:Number(data.get('x')),y:Number(data.get('y')),rotation:Number(data.get('rotation')),discovery_draw:data.get('discovery_draw')==='on'}),'manual_place_tile');}
function removeTileForm(){form('移除探索板块',f=>{field(f,'板块','tile_id',{options:Object.values(state.board.tiles).filter(t=>catalog.tiles[t.definition_id].in_exploration_deck).map(t=>[t.instance_id,`${floors[t.floor]} · ${catalog.rooms[catalog.tiles[t.definition_id].room_ids[0]].name_zh}`])});f.append(el('p','hint','请先转移棋子、地面物品与标记，并删除关联连接。移除后板块回到牌堆底。起始板块不能移除。'));},data=>act('remove_tile',{tile_id:data.get('tile_id')}),'remove_tile');}
function roomForm(roomId){const room=state.board.rooms[roomId],def=catalog.rooms[room.definition_id];form('修正本局房间状态',f=>{
  f.append(el('p','hint','窗边按板块零度朝向保存，会随板块旋转。空白状态项目表示本次只修改窗户。'));
  const windows=room.window_edges_override??def.window_edges;
  for(const[edge,label]of [['north','北墙有窗'],['east','东墙有窗'],['south','南墙有窗'],['west','西墙有窗']]){const wrap=el('label','check-label');const check=el('input');check.type='checkbox';check.name='window';check.value=edge;check.checked=windows.includes(edge);wrap.append(check,document.createTextNode(label));f.append(wrap);}
  field(f,'状态名称（可空）','key',{value:'',required:false,maxLength:60});field(f,'状态值（可空）','value',{value:'',required:false});field(f,'值的类型','type',{options:[['text','文字'],['boolean','是 / 否'],['number','整数']]});
},data=>{const payload={room_instance_id:roomId,window_edges:data.getAll('window')};if(data.get('key')){payload.key=data.get('key');payload.value=data.get('type')==='boolean'?['是','true','1'].includes(data.get('value')):data.get('type')==='number'?Number(data.get('value')):data.get('value');}return act('edit_room',payload);},'edit_room');}
function benefitForm(roomId){form('记录每人每局一次的房间收益',f=>{field(f,'探索者','entity_id',{options:entityOptions().filter(([id])=>state.entities[id].kind==='explorer')});f.append(el('p','hint','这里只记录该探索者已经使用；请另外按房间说明调整属性。'));},data=>act('room_benefit',{room_instance_id:roomId,entity_id:data.get('entity_id')}),'room_benefit');}
function monsterForm(preferredSource){
  if(state.haunt.shared_monsters?.enabled&&state.haunt.shared_monsters.entity_ids.length){toast('本章只保留一个共享怪物，请直接编辑现有棋子',true);return;}
  if(state.haunt.number===43&&!state.haunt.alien_transition?.can_create){toast('请先完成本章转化时机：跳过一次自己的回合，再于下一次自己的回合创建外星人',true);return;}
  form('按当前章节创建剧本棋子',f=>{
  f.append(el('p','hint','请从本章设置部分填写数值。留空表示没有该属性。特殊行动由控制者按章节结算。'));
  const number=state.haunt.number,options=[];
  if((state.haunt.my_identity==='traitor'||state.haunt.shared_monsters?.enabled)&&number!==43)options.push(['traitor_monster',state.haunt.shared_monsters?.enabled?'全桌共享的怪物':'奸徒控制的怪物']);if(number===12)options.push(['twin','对应玩家的邪恶双胞胎']);if(number===42&&state.haunt.my_identity==='survivor')options.push(['statue','英雄激活的雕像']);if(number===43&&state.haunt.my_identity==='traitor'&&state.haunt.alien_transition?.can_create)options.push(['alien','按章节变成外星人（公开转变）']);
  field(f,'来源','source',{options,value:preferredSource||options[0]?.[0]});field(f,'名称','name',{maxLength:60});field(f,'数量','count',{type:'number',min:1,max:number===43||state.haunt.shared_monsters?.enabled?1:20,value:1});
  if(number===12)field(f,'双胞胎对应玩家','counterpart',{options:playerOptions()});
  for(const[t,label]of Object.entries(traits))field(f,label+'（直接数值）',t,{type:'number',min:0,max:100,required:false});
  field(f,'可见性','visibility',{options:number===43||state.haunt.shared_monsters?.enabled?[['public','所有玩家可见']]:[['public','所有玩家可见'],['controller','仅控制者可见']]});locationFields(f);
},data=>act('add_monster',{source:data.get('source'),name:data.get('name'),count:Number(data.get('count')),visibility:data.get('visibility'),counterpart_player_id:data.get('counterpart'),traits:Object.fromEntries(Object.keys(traits).map(t=>[t,data.get(t)===''?null:Number(data.get(t))])),...positionData(data)}),'add_monster');}
function specialForm(){
  const n=state.haunt.number;
  if(n===43){privateMarkersForm();return;}
  const operations={9:['确认我已转变','按本章检定或理智条件确认，你将变为奸徒并取得奸徒章节。','convert_self'],12:['接管对应双胞胎','探索者需先标记死亡；接管已建立的对应双胞胎。','take_twin'],34:['按章节公开我的身份','只在章节允许的条件下公开自己的身份。','reveal_self']};
  const [title,note,operation]=operations[n];confirmAction(title,note,()=>act('haunt_special',{operation,confirm:true}),'haunt_special');
}
function deckForm(){form('牌堆工具',f=>{
  field(f,'牌种','deck',{options:[...Object.entries(decks),['tile','房间板块']]});field(f,'操作','operation',{options:[['inspect_top','按规则秘密查看顶部'],['shuffle','洗牌'],['search_draw','按规则搜索并抽取指定牌'],['return_shuffle','将指定牌洗回牌堆'],['reorder_top','重排顶部（按规则已查看的牌）']]});
  field(f,'秘密查看数量','count',{type:'number',min:1,max:20,value:3});
  if(state.deck_inspection){const peek=state.deck_inspection;const names=peek.ids.map(id=>peek.deck==='tile'?catalog.rooms[catalog.tiles[id].room_ids[0]].name_zh:catalog.cards[id].name_zh);f.append(el('p','hint',`你上次查看的顶部（仅你可见，v${peek.version}）：${names.join(' → ')}。牌堆可能已经变化。`));}
  field(f,'指定卡牌','card',{options:Object.values(catalog.cards).map(c=>[c.id,`${decks[c.type]} · ${c.name_zh} (${c.name_en})`]),required:false});
  field(f,'搜索抽牌接收者','player_id',{options:[...playerOptions(),...sharedMonsterEntities().map(entity=>['monster:'+entity.instance_id,entity.name+'（共享怪物）'])],value:myId()});
  field(f,'重排顺序：填写卡牌中文名，每行一张','top',{multiline:true,required:false});
  f.append(el('p','hint','牌堆未抽出的顺序不会自动展示。重排时，只能填写当前顶部相同一组卡牌。同名牌请填写英文名区分。'));
},data=>{
  const payload={deck:data.get('deck'),operation:data.get('operation'),card_id:data.get('card'),player_id:data.get('player_id'),count:Number(data.get('count'))};
  if(payload.operation==='search_draw'&&payload.player_id.startsWith('monster:')){payload.entity_id=payload.player_id.slice('monster:'.length);delete payload.player_id;}
  if(payload.operation==='reorder_top'){payload.card_ids=data.get('top').split(/\r?\n/).map(s=>s.trim()).filter(Boolean).map(name=>{const candidates=payload.deck==='tile'?Object.values(catalog.tiles).map(t=>({...catalog.rooms[t.room_ids[0]],id:t.id})):Object.values(catalog.cards).filter(c=>c.type===payload.deck);const matches=candidates.filter(c=>c.name_zh===name||c.name_en===name);if(matches.length!==1)throw new Error(`无法唯一识别“${name}”，请填写完整英文名`);return matches[0].id;});}
  return act('deck_tool',payload).then(result=>{if(payload.operation==='inspect_top'){renderReorder(payload.deck);return false;}return result;});
},'deck_tool');}
function counterForm(){form('目标与计数器',f=>{field(f,'名称','name',{maxLength:60});const publicAllowed=state.haunt.subphase==='haunt_setup'||canPerform('turn_action');field(f,'可见性','visibility',{options:publicAllowed?[['public','所有人可见'],['private','仅自己可见']]:[['private','仅自己可见']]});if(!publicAllowed)f.append(el('p','hint','回合外可以更新自己的秘密记录；公开计数器请在本人回合或准备阶段修改。'));field(f,'值的类型','type',{options:[['number','计数'],['text','目标文字']]});field(f,'数值或说明','value',{maxLength:500});},data=>{const value=data.get('type')==='number'?Number(data.get('value')):data.get('value');if(typeof value==='number'&&!Number.isInteger(value))throw new Error('计数必须为整数');return act('set_counter',{name:data.get('name'),visibility:data.get('visibility'),value});},'set_counter');}
function forceHauntForm(){form('纠错：指定作祟',f=>{f.append(el('p','hint','仅供表外预兆来源或人工纠错。剧本开始后不能通过通用表单重分秘密身份。'));field(f,'剧本编号','number',{type:'number',min:1,max:50,value:1});field(f,'揭示者','revealer',{options:playerOptions(),value:myId()});},data=>act('force_haunt',{number:Number(data.get('number')),revealer_player_id:data.get('revealer'),confirm:true}),'force_haunt');}
function turnForm(){form('修正当前回合',f=>{field(f,'当前玩家','player',{options:playerOptions(),value:state.turn.player_id});field(f,'行动阶段','stage',{options:[['explorer','探索者'],['monster','其控制的怪物']],value:state.turn.stage});},data=>act('set_turn',{player_id:data.get('player'),stage:data.get('stage')}),'set_turn');}
function phaseForm(){form('修正游戏阶段',f=>{f.append(el('p','hint','已进入作祟后不能用阶段修正抹除或重分身份。需要重新分发时请新建游戏。'));field(f,'阶段','phase',{options:state.haunt.number?[['haunt','作祟'],['finished','结束']]:[['exploration','探索'],['finished','结束']],value:state.phase});if(state.haunt.number)field(f,'作祟子阶段','subphase',{options:[['haunt_setup','准备'],['active','行动']],value:state.haunt.subphase});},data=>act('set_phase',{phase:data.get('phase'),subphase:data.get('subphase'),confirm:true}),'set_phase');}
function finishForm(){form('按章节宣布胜者',f=>{field(f,'胜方','side',{options:[['survivor','英雄阵营'],['traitor','奸徒阵营'],['individual','个人或多位玩家'],['none','无胜者']]});for(const[pid,label]of playerOptions()){const wrap=el('label','check-label'),check=el('input');check.type='checkbox';check.name='winner';check.value=pid;wrap.append(check,document.createTextNode(label));f.append(wrap);}field(f,'胜负说明','note',{value:'已按当前剧本确认胜负',maxLength:300});},data=>act('finish_game',{confirm:true,winners:data.get('side')==='individual'?data.getAll('winner'):data.get('side')==='none'?[]:[data.get('side')],note:data.get('note')}),'finish_game');}
function confirmAction(title,note,action,permission='turn_action',after){const box=el('div');box.append(el('p','',note));const row=el('div','modal-footer');row.append(button('取消',close),permit(button('确认',()=>attempt(async()=>{await action();close();after?.();}),'danger'),permission));box.append(row);open(title,box);}
function tools(){
  const grid=el('div','tool-grid');const list=[['添加标记',()=>tokenForm(),'add_token'],['添加连接',()=>connectionForm(),'add_connection'],['特殊摆放板块',specialTileForm,'manual_place_tile'],['移除板块',removeTileForm,'remove_tile'],['牌堆工具',deckForm,'deck_tool'],['秘密查看并重排',()=>reorderForm(),'deck_tool'],['目标 / 计数器',counterForm,'set_counter']];
  if(canOfferMonsterCreation())list.push(['创建剧本棋子',()=>monsterForm(),'add_monster']);
  if(myId()===state.host_player_id&&state.phase==='exploration')list.push(['指定作祟（纠错）',forceHauntForm,'force_haunt']);
  if(myId()===state.host_player_id)list.push(['修改回合',turnForm,'set_turn'],['修正游戏阶段',phaseForm,'set_phase'],['宣布胜负',finishForm,'finish_game']);
  const undo=button('撤销最近一步',()=>confirmAction('撤销最近一步','恢复最近一次可撤销操作前的局面。版本继续增加。作祟期间与秘密揭示操作不允许撤销。',()=>act('undo'),'undo'));undo.disabled=!state.can_undo;
  for(const[label,callback,kind]of list)grid.append(permit(button(label,callback),kind));grid.append(permit(undo,'undo',state.can_undo));
  if(myId()===state.host_player_id)grid.append(permit(button('重新开局',()=>confirmAction('新建游戏','当前游戏会结束并进入新大厅，原游戏的迟到操作会被拒绝。请先在本地备份存档。',()=>act('new_game',{confirm:true}),'new_game'),'danger'),'new_game'));
  open('桌面工具 · 按规则手动结算',grid);
}
$('save-confirm').onclick=()=>attempt(async()=>{await act('confirm_save');toast('房主已确认当前局面存档');});
$('close-room').onclick=()=>confirmAction('退出房间并清除存档','房主退出会清除当前对局和存档，所有玩家将回到入口大厅，无法恢复本局。请确认已无需保留这一局。',()=>act('close_room',{confirm:true}),'close_room');
document.querySelectorAll('[data-action]').forEach(b=>b.onclick=()=>{
  const type=b.dataset.action;
  if(type==='cards'){showCards();return;}
  if(type==='safe-house'){const room=safeHouseRoom();if(room)focusRoom(room.instance_id);return;}
  if(!isPlayer()){toast('旁观者只能查看公共桌面',true);return;}
  if(type==='private-markers'){privateMarkersForm();return;}
  if(type.startsWith('draw-')){const deck=type.slice(5);confirmAction('确认抽取'+decks[deck],`将为你抽取一张${decks[deck]}牌，当前剩余 ${state.deck_counts[deck]} 张。`,()=>act('draw_card',{deck}),'draw_card');}
  else if(type==='move')startMove();
  else if(type==='dice')diceForm();
  else if(type==='haunt-check')attempt(()=>act('haunt_check'));
  else if(type==='next-turn')attempt(async()=>{await act('next_turn');setMode(null);});
  else if(type==='retrieve')retrieveForm();
  else if(type==='card-effect')openCardEffectPicker();
  else if(type==='tools')tools();
});
applyLayout();
await attempt(()=>api.bootstrap());
