import {el,button,traits,decks} from './dom.js';
const timing={on_draw:'抽到时',on_gain:'获得时',on_loss:'失去时',on_enter:'进入时',on_exit:'离开时',once_per_own_turn:'自己的回合一次',before_trait_roll:'属性检定前',cross_barrier:'跨越障碍时',after_opened:'打开之后',on_attack:'攻击时',on_defense:'防御时',always:'持续生效',while_carried:'持有时',end_of_turn:'回合结束时'};
export function rulesNode(rules){
  const wrapper=el('div');
  for(const rule of rules||[]){
    const block=el('div','detail-rule');
    block.append(el('span','timing',timing[rule.timing]||'特殊时机，见效果说明'));
    if(rule.summary_zh)block.append(el('p','',rule.summary_zh));
    if(rule.roll){const roll=rule.roll;block.append(el('p','hint',roll.kind==='trait'?`${traits[roll.trait]||'属性'}检定`: `掷 ${roll.dice_count??'指定数量'} 枚骰子`));}
    if(rule.outcomes){
      const table=el('table','result-table');
      for(const result of rule.outcomes){const tr=el('tr');const detail=el('td');if(result.story_zh)detail.append(el('p','card-story',result.story_zh));detail.append(el('p','',result.effect_zh||result.summary_zh||''));tr.append(el('td','',result.max===null?`${result.min} 及以上`:result.min===result.max?String(result.min):`${result.min}–${result.max}`),detail);table.append(tr);}block.append(table);
    }
    if(rule.choices){
      const list=el('ul');
      for(const choice of rule.choices){const li=el('li');for(const [key,value] of Object.entries(choice))if((key.endsWith('_zh')||key==='label')&&typeof value==='string')li.append(el('p','',value));if(choice.rules)li.append(rulesNode(choice.rules));list.append(li);}block.append(list);
    }
    // Show nested Chinese mechanical explanations even when a card uses a specialized schema.
    function extra(value,seen=new Set()){
      if(!value||typeof value!=='object')return;
      if(Array.isArray(value)){for(const v of value)extra(v,seen);return;}
      for(const [key,v] of Object.entries(value)){
        if(['summary_zh','outcomes','choices','rules'].includes(key))continue;
        if(key.endsWith('_zh')&&typeof v==='string'&&!seen.has(v)){seen.add(v);block.append(el('p','hint',v));}
        else if(v&&typeof v==='object')extra(v,seen);
      }
    }
    extra(rule);wrapper.append(block);
  }
  return wrapper;
}

export function zoneLabel(zone,state,catalog){
  const [prefix,id]=zone.split(':');
  if(prefix==='player')return state.players[id]?.nickname+'持有';
  if(prefix==='active')return state.players[id]?.nickname+'的持续效果';
  if(prefix==='monster')return (state.entities[id]?.name||'怪物')+'持有';
  if(prefix==='pending_monster')return (state.entities[id]?.name||'怪物')+' · 等待结算';
  if(prefix==='active_monster')return (state.entities[id]?.name||'怪物')+'的持续效果';
  if(prefix==='room')return catalog.rooms[state.board.rooms[id]?.definition_id]?.name_zh+' · 地面物品';
  if(prefix==='discard')return decks[id]+' · 本局移出（可手动放回牌堆）';
  if(prefix==='pending')return id===state.viewer_player_id?'我的等待结算':'等待结算';
  return '牌堆';
}

export function cardNode(card,zone,state,catalog,handlers,options={}){
  const node=el('article','card');node.style.setProperty('--card-color',({item:'#abbb96',omen:'#b9a1c8',event:'#b29470'})[card.type]);
  node.dataset.cardId=card.id;
  node.append(el('span','eyebrow',decks[card.type]),el('h3','',card.name_zh),el('div','card-en',card.name_en));
  if(zone)node.append(el('div','card-location',zoneLabel(zone,state,catalog)));
  if(card.flavor_zh)node.append(el('p','card-story',card.flavor_zh));
  const tags={weapon:'武器',companion:'同伴',room_marker:'房间标记',ongoing:'持续效果',armor:'护甲'};
  if(card.tags?.length)node.append(el('div','tags',card.tags.map(t=>tags[t]||'特殊效果').join(' · ')));
  node.append(rulesNode(card.rules));
  if(card.notes_zh)node.append(el('p','hint',card.notes_zh));
  const current=options.readOnly?{}:state.card_states[card.id]||{};
  const stateNames={is_on:'开关',is_worn:'佩戴',is_active:'生效',is_used:'已使用',remaining_uses:'剩余次数',marker:'标记',is_open:'打开'};
  for(const [key,value]of Object.entries(current))node.append(el('div','hint',`${stateNames[key]||'状态'}：${typeof value==='boolean'?(value?'是':'否'):value??'未设置'}`));
  if(!options.readOnly&&state.seat_order.includes(state.viewer_player_id)){
    const allowed=state.permissions?.allowed_actions||[];
    const actions=el('div','detail-actions');
    actions.append(button('转交 / 丢下',()=>handlers.transfer(card.id)),button('本局移出',()=>handlers.discard(card.id)),button('状态',()=>handlers.state(card.id)));
    actions.append(el('span','hint','本局移出后不会自动回到牌堆；需要时可手动放回。'));
    actions.append(button('放回牌堆',()=>handlers.returnDeck(card.id)));
    const owned=['pending','player','active'].includes((zone||'').split(':')[0])&&zone?.endsWith(':'+state.viewer_player_id);
    if(card.id==='it_is_meant_to_be'&&owned)actions.append(button('卡牌效果',()=>handlers.effect(card.id)));
    const monsterId=zone?.startsWith('pending_monster:')?zone.slice('pending_monster:'.length):null;
    const sharedPending=monsterId&&state.entities[monsterId]?.shared_monster&&state.entities[monsterId]?.can_control;
    if(zone==='pending:'+state.viewer_player_id||sharedPending)actions.append(button('结算并移出本局',()=>handlers.resolve(card.id,false,monsterId)),button('保留持续效果',()=>handlers.resolve(card.id,true,monsterId)));
    for(const action of actions.querySelectorAll('button')){
      const label=action.textContent;
      const need=label==='卡牌效果'?'card_effect'
        :label==='放回牌堆'?'return_card'
        :(label.startsWith('结算')||label.startsWith('保留'))?'resolve_event'
        :(label==='转交 / 丢下'||label==='本局移出')?'transfer_card':'set_card_state';
      action.dataset.gameAction=need;
      action.disabled=need==='turn_action'?!state.permissions?.can_act:!allowed.includes(need);
      if(action.disabled)action.title='当前不可操作：请等待自己的行动回合';
    }
    node.append(actions);
  }
  return node;
}
