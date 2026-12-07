import {$, floors, colors} from './dom.js';
const NS='http://www.w3.org/2000/svg';
const SIZE=210;
const points={north:[105,7],east:[203,105],south:[105,203],west:[7,105]};
const edges=['north','east','south','west'];
const delta={north:[0,-1],east:[1,0],south:[0,1],west:[-1,0]};
// Room-effect colors: entry checks, exit checks and stay/end-turn effects.
// The room fill, border and left ribbon all use the category color; a room with
// several kinds gets a vertical gradient and a split ribbon.
const SETTLEMENT={
  enter:{fill:'#1d3540',stroke:'#4f93ad',ribbon:'#5aa3bf',label:'进入结算'},
  exit:{fill:'#3a2f20',stroke:'#bd8a4c',ribbon:'#d19a57',label:'离开结算'},
  stay:{fill:'#33263c',stroke:'#9a70b5',ribbon:'#ae86c7',label:'停留结算'},
};
const ENTER_TIMINGS=new Set(['on_enter','first_discovery','subsequent_entry','monster_first_entry',
  'on_enter_or_end_entire_turn_without_moving']);
const STAY_TIMINGS=new Set(['end_own_turn','cross_barrier','once_per_own_turn',
  'on_enter_or_end_entire_turn_without_moving']);
function settlementKinds(definition){
  const timings=new Set((definition.rules||[]).map(rule=>rule.timing));
  const kinds=[];
  if([...timings].some(timing=>ENTER_TIMINGS.has(timing)))kinds.push('enter');
  if(timings.has('on_exit'))kinds.push('exit');
  if([...timings].some(timing=>STAY_TIMINGS.has(timing)))kinds.push('stay');
  return kinds;
}
function settlementGradient(g, room, kinds){
  const id=`room-effect-${room.instance_id}`;
  const defs=svg('defs');
  const gradient=svg('linearGradient',{id,x1:'0%',y1:'0%',x2:'0%',y2:'100%'});
  kinds.forEach((kind,index)=>{
    gradient.append(svg('stop',{offset:`${kinds.length===1?0:(index/(kinds.length-1))*100}%`,
      'stop-color':SETTLEMENT[kind].fill}));
  });
  defs.append(gradient);g.append(defs);
  return `url(#${id})`;
}
function svg(tag, attrs={}, text) { const n=document.createElementNS(NS,tag); for(const [k,v] of Object.entries(attrs)) n.setAttribute(k,String(v)); if(text!==undefined)n.textContent=text;return n; }
function line(parent,x1,y1,x2,y2,cls) { parent.append(svg('line',{x1,y1,x2,y2,class:cls})); }
export class Board {
  constructor(catalog, handlers) {
    this.catalog=catalog;this.handlers=handlers;this.state=null;this.floor='ground';this.zoom=1;this.center=null;
    this.svg=$('board'); this.selection=null;this.angle=0;this.savedKey=null;
    document.querySelectorAll('[data-floor]').forEach(b=>b.onclick=()=>{this.floor=b.dataset.floor;this.center=null;this.zoom=1;this.save();this.draw();});
    $('zoom-in').onclick=()=>this.setZoom(this.zoom*1.25);$('zoom-out').onclick=()=>this.setZoom(this.zoom/1.25);
    $('center-map').onclick=()=>{this.center=null;this.zoom=1;this.save();this.draw();};
    this.svg.addEventListener('wheel',event=>{event.preventDefault();this.setZoom(this.zoom*(event.deltaY<0?1.12:.89));},{passive:false});
    let drag=null;
    this.svg.addEventListener('pointerdown',event=>{if(event.target!==this.svg)return;drag={x:event.clientX,y:event.clientY,center:[...this.actualCenter]};this.svg.setPointerCapture(event.pointerId);});
    this.svg.addEventListener('pointermove',event=>{if(!drag)return;const rect=this.svg.getBoundingClientRect();this.center=[drag.center[0]-(event.clientX-drag.x)*this.box[2]/rect.width,drag.center[1]-(event.clientY-drag.y)*this.box[3]/rect.height];this.draw();});
    this.svg.addEventListener('pointerup',()=>{if(drag){drag=null;this.save();}});
    this.svg.addEventListener('pointercancel',()=>{drag=null;});
    window.addEventListener('resize',()=>this.draw());
  }
  setZoom(value){this.zoom=Math.max(.3,Math.min(4,value));this.save();this.draw();}
  focusRoom(roomId){
    const room=this.state?.board.rooms[roomId];if(!room)return false;
    this.floor=room.floor;this.center=[room.x*SIZE+105,room.y*SIZE+105];this.zoom=Math.max(1.5,this.zoom);this.save();this.draw();return true;
  }
  focusEntity(entityId){
    const entity=this.state?.entities[entityId];
    const room=entity&&this.state.board.rooms[entity.position.room_instance_id];
    if(!room)return false;
    this.floor=room.floor;this.center=[room.x*SIZE+105,room.y*SIZE+105];
    this.zoom=Math.max(1.5,this.zoom);this.save();this.draw();return true;
  }
  save(){try{if(this.savedKey)localStorage.setItem(this.savedKey,JSON.stringify({floor:this.floor,zoom:this.zoom,center:this.center}));}catch{}}
  update(state){
    const key=`house-view:${state.game_id}:${state.viewer_player_id}`;
    if(key!==this.savedKey){this.savedKey=key;this.floor='ground';this.zoom=1;this.center=null;try{const saved=JSON.parse(localStorage.getItem(key)||'null');if(saved&&saved.floor in floors){this.floor=saved.floor;this.zoom=Number(saved.zoom)||1;this.center=saved.center;}}catch{}}
    this.state=state;this.draw();
  }
  floorRemaining(floor){
    const counts=this.state.floor_counts||{};
    return counts[floor]?.total ?? this.state.tile_count;
  }
  draw(){
    if(!this.state)return;
    const rooms=Object.values(this.state.board.rooms).filter(r=>r.floor===this.floor);
    $('map-floor').textContent=floors[this.floor];$('map-count').textContent=`${rooms.length} 个房间 · 本层剩余可探索 ${this.floorRemaining(this.floor)}`;
    document.querySelectorAll('[data-floor]').forEach(b=>b.classList.toggle('active',b.dataset.floor===this.floor));
    $('map-empty').hidden=Boolean(rooms.length);
    // A distant virtual refuge must not shrink the house into an unreadable dot.
    // Its action-bar shortcut focuses it directly when needed.
    const boundsRooms=rooms.filter(room=>!room.virtual),fitRooms=boundsRooms.length?boundsRooms:rooms;
    const xs=fitRooms.map(r=>r.x*SIZE),ys=fitRooms.map(r=>r.y*SIZE);
    let minX=Math.min(0,...xs)-80,maxX=Math.max(SIZE,...xs.map(x=>x+SIZE))+80,minY=Math.min(0,...ys)-80,maxY=Math.max(SIZE,...ys.map(y=>y+SIZE))+80;
    const ratio=Math.max(.7,this.svg.clientWidth/Math.max(this.svg.clientHeight,1));
    let width=maxX-minX,height=maxY-minY;
    if(width/height<ratio)width=height*ratio;else height=width/ratio;
    width/=this.zoom;height/=this.zoom;
    this.actualCenter=this.center||[(minX+maxX)/2,(minY+maxY)/2];
    this.box=[this.actualCenter[0]-width/2,this.actualCenter[1]-height/2,width,height];
    this.svg.setAttribute('viewBox',this.box.join(' '));
    this.svg.replaceChildren();
    for(const connection of Object.values(this.state.connections)){
      if(!connection.enabled)continue;
      const a=this.state.board.rooms[connection.a.room_instance_id],b=this.state.board.rooms[connection.b.room_instance_id];
      if(a&&b&&a.floor===this.floor&&b.floor===this.floor){
        const x1=a.x*SIZE+105,y1=a.y*SIZE+105,x2=b.x*SIZE+105,y2=b.y*SIZE+105;
        line(this.svg,x1,y1,x2,y2,'map-connection');
      }
    }
    for(const room of rooms)this.drawRoom(room);
    this.drawPending();
  }
  drawRoom(room){
    const def=this.catalog.rooms[room.definition_id];
    const kinds=settlementKinds(def);
    const g=svg('g',{transform:`translate(${room.x*SIZE},${room.y*SIZE})`,class:`room ${this.selection===room.instance_id?'selected':''} ${kinds.length?'settlement':''} ${room.virtual?'virtual-room':''}`,tabindex:'0',role:'button','aria-label':def.name_zh});
    if(kinds.length)g.dataset.settlement=kinds.join(' ');
    if(kinds.length)g.append(svg('title',{},'特殊效果：'+kinds.map(kind=>SETTLEMENT[kind].label).join(' / ')));
    const body=svg('rect',{x:7,y:7,width:196,height:196,rx:3,class:'room-body'});
    if(kinds.length){
      const fill=settlementGradient(g,room,kinds);
      body.setAttribute('style',`fill:${fill};stroke:${this.selection===room.instance_id?'var(--accent)':SETTLEMENT[kinds[0]].stroke};stroke-width:${this.selection===room.instance_id?4:3}`);
    }
    g.append(body);
    g.onclick=()=>this.handlers.room(room.instance_id);
    g.onkeydown=event=>{if(event.key==='Enter')this.handlers.room(room.instance_id);};
    if(kinds.length){
      const height=196/kinds.length;
      kinds.forEach((kind,index)=>g.append(svg('rect',{x:7,y:7+index*height,width:8,height,fill:SETTLEMENT[kind].ribbon,opacity:.92})));
    }
    for(const edge of room.doors||[]){const [x,y]=points[edge];const horizontal=edge==='north'||edge==='south';line(g,x-(horizontal?17:0),y-(horizontal?0:17),x+(horizontal?17:0),y+(horizontal?0:17),'door');}
    for(const edge of room.blocked_doors||[]){const [x,y]=points[edge];line(g,x-6,y-6,x+6,y+6,'window-blocked');line(g,x+6,y-6,x-6,y+6,'window-blocked');}
    for(const edge of room.windows||[]){
      const [x,y]=points[edge],h=edge==='north'||edge==='south',active=room.outward_windows.includes(edge);
      for(const offset of [-3,3])line(g,x-(h?16:0)+(h?0:offset),y-(h?0:16)+(h?offset:0),x+(h?16:0)+(h?0:offset),y+(h?0:16)+(h?offset:0),active?'window':'window-blocked');
      if(!active)line(g,x-10,y-10,x+10,y+10,'window-blocked');
    }
    if(def.zones?.length){
      const first=def.zones[0]; const rotated=first.door_edges.map(e=>edges[(edges.indexOf(e)+room.rotation/90)%4]);
      const vertical=rotated.some(e=>e==='east'||e==='west');
      line(g,vertical?105:18,vertical?18:105,vertical?105:192,vertical?192:105,'barrier');
    }
    g.append(svg('text',{x:105,y:64,'text-anchor':'middle',class:'room-name'},def.name_zh));
    g.append(svg('text',{x:105,y:86,'text-anchor':'middle',class:'room-subtitle'},def.name_en));
    const reward=def.discovery_draw;
    if(reward){const label={event:'事件',omen:'预兆',item:'物品'}[reward.deck];g.append(svg('text',{x:105,y:110,'text-anchor':'middle',class:'room-symbol'},room.discovery_claimed?'发现牌已处理':`${label}待抽 ${room.discovery_remaining}`));}
    else if(room.virtual)g.append(svg('text',{x:105,y:110,'text-anchor':'middle',class:'room-symbol'},'安全区域 · 不在探索牌堆'));
    else if(def.rules?.length)g.append(svg('text',{x:105,y:110,'text-anchor':'middle',class:'room-symbol'},'特殊房间 · 查看规则'));
    const ground=(this.state.card_zones['room:'+room.instance_id]||[]).length;
    if(ground)g.append(svg('text',{x:105,y:130,'text-anchor':'middle',class:'room-label'},`地上物品 ${ground}`));
    const tokens=Object.values(this.state.tokens).filter(t=>t.position.room_instance_id===room.instance_id);
    for(const[tokenIndex,token]of tokens.slice(0,4).entries()){
      const x=36+tokenIndex*24,y=146,fill=colors[token.color]||colors.yellow;
      if(token.shape==='square')g.append(svg('rect',{x:x-5,y:y-5,width:10,height:10,fill}));
      else if(token.shape==='triangle')g.append(svg('polygon',{points:`${x},${y-6} ${x-6},${y+4} ${x+6},${y+4}`,fill}));
      else if(token.shape==='pentagon')g.append(svg('polygon',{points:`${x},${y-7} ${x+7},${y-2} ${x+4},${y+6} ${x-4},${y+6} ${x-7},${y-2}`,fill}));
      else g.append(svg('circle',{cx:x,cy:y,r:6,fill}));
      g.append(svg('text',{x,y:y+3,'text-anchor':'middle',fill:'#172019','font-size':8},String(token.value)));
    }
    if(tokens.length>4)g.append(svg('text',{x:190,y:150,'text-anchor':'end',class:'token-text'},`+${tokens.length-4}`));
    const occupants=Object.values(this.state.entities).filter(e=>e.position.room_instance_id===room.instance_id);
    const zoneCounts={};
    const stripY=182, radius=11;
    const spacing=occupants.length>1?Math.min(27,160/(occupants.length-1)):0;
    const startX=105-spacing*(occupants.length-1)/2;
    occupants.forEach((entity,index)=>{
      let x=startX+spacing*index,y=stripY;
      if(def.zones?.length&&entity.position.zone_id){
        const zone=def.zones.find(z=>z.id===entity.position.zone_id);
        const base=zone.door_edges[0]||edges[(edges.indexOf(def.zones[0].door_edges[0])+2)%4];
        const edge=edges[(edges.indexOf(base)+room.rotation/90)%4];
        const indexInZone=zoneCounts[zone.id]||0;zoneCounts[zone.id]=indexInZone+1;
        const anchors={north:[105,52],south:[105,158],east:[166,130],west:[44,130]};
        [x,y]=anchors[edge];x+=(indexInZone%3-1)*22;y+=Math.floor(indexInZone/3)*20;
      }
      const pawn=svg('g',{transform:`translate(${x},${y})`,class:`pawn ${this.selection===entity.instance_id?'selected':''}`,tabindex:'0',role:'button','aria-label':entity.name});
      const attached=this.state.attachments?.[entity.instance_id]||[];
      if(attached.length)pawn.append(svg('title',{},entity.name+' · '+attached.map(item=>item.label).join('、')));
      pawn.append(svg('circle',{r:radius,fill:colors[entity.color]||colors.gray,opacity:entity.status==='dead'?.35:1}));
      let label=entity.kind==='explorer'?String(this.state.players[Object.keys(this.state.players).find(pid=>this.state.players[pid].entity_id===entity.instance_id)]?.seat_no||'人'):entity.name.slice(0,1);
      if(entity.status==='stunned')label='晕';if(entity.status==='dead')label='†';
      pawn.append(svg('text',{x:0,y:3,'text-anchor':'middle'},label));
      if(attached.length)pawn.append(svg('text',{x:11,y:-9,'text-anchor':'middle',class:'attachment-indicator'},'△'));
      pawn.onclick=event=>{event.stopPropagation();this.handlers.entity(entity.instance_id);};
      pawn.onkeydown=event=>{if(event.key==='Enter'){event.stopPropagation();this.handlers.entity(entity.instance_id);}};
      g.append(pawn);
    });
    for(const connection of Object.values(this.state.connections)){
      const a=connection.a.room_instance_id,b=connection.b.room_instance_id;
      if(connection.enabled&&(a===room.instance_id||b===room.instance_id)){
        const other=this.state.board.rooms[a===room.instance_id?b:a];
        if(other&&other.floor!==this.floor)g.append(svg('text',{x:105,y:30,'text-anchor':'middle',class:'connection-label'},`${connection.directed?'→':'↔'} ${floors[other.floor]}`));
      }
    }
    const floorAvailable=this.floorRemaining(this.floor)>0;
    for(const edge of room.open_doors||[]){
      if(!floorAvailable)continue; // P2: no explorable rooms left on this floor, hide every plus.
      const viewer=this.state.players[this.state.viewer_player_id];
      const explorer=this.state.entities[viewer?.entity_id];
      const selected=this.state.entities[this.selection];
      const monsterTurn=[11,47].includes(this.state.haunt.number)&&this.state.turn.player_id===this.state.viewer_player_id&&this.state.turn.stage==='monster';
      const exploring=monsterTurn&&selected?.kind==='monster'&&selected.can_control?selected:explorer;
      const canExplore=this.state.permissions?.allowed_actions.includes('draw_tile')&&exploring&&exploring.status!=='dead'&&exploring.position.room_instance_id===room.instance_id&&(this.state.turn.stage==='explorer'||exploring.kind==='monster');
      const [x,y]=points[edge]; const [dx,dy]=delta[edge];
      const door=svg('g',{transform:`translate(${x+dx*15},${y+dy*15})`,tabindex:canExplore?'0':'-1',role:'button','aria-disabled':String(!canExplore),opacity:canExplore?1:.35,'aria-label':`从${def.name_zh}向${{north:'北',east:'东',south:'南',west:'西'}[edge]}探索`});
      door.append(svg('rect',{x:-11,y:-11,width:22,height:22,rx:2,class:'door-open'}));
      door.append(svg('text',{x:0,y:5,'text-anchor':'middle',class:'door-plus'},'+'));
      door.onclick=event=>{event.stopPropagation();if(canExplore)this.handlers.door(room.instance_id,edge);};
      door.onkeydown=event=>{if(event.key==='Enter'){event.stopPropagation();if(canExplore)this.handlers.door(room.instance_id,edge);}};
      g.append(door);
    }
    this.svg.append(g);
  }
  drawPending(){
    const pending=this.state.pending.tile;if(!pending)return;
    const source=this.state.board.rooms[pending.source_room_id];if(source.floor!==this.floor)return;
    const [dx,dy]=delta[pending.edge],def=this.catalog.tiles[pending.definition_id];
    const room=this.catalog.rooms[def.room_ids[0]];
    const mine=pending.player_id===this.state.viewer_player_id;
    const g=svg('g',{transform:`translate(${(source.x+dx)*SIZE},${(source.y+dy)*SIZE})`,opacity:.8,class:mine?'placement-preview':''});
    g.append(svg('rect',{x:7,y:7,width:196,height:196,rx:3,fill:'#3e4030',stroke:'#d1af70','stroke-dasharray':'7 5','stroke-width':2}));
    g.append(svg('text',{x:105,y:82,'text-anchor':'middle',class:'room-name'},room.name_zh));
    g.append(svg('text',{x:105,y:108,'text-anchor':'middle',class:'room-label'},`待放置 · ${this.angle}°`));
    if(mine)g.append(svg('text',{x:105,y:132,'text-anchor':'middle',class:'room-symbol'},'点击这里放置'));
    for(const edge of room.doors){const e=edges[(edges.indexOf(edge)+this.angle/90)%4],[x,y]=points[e],h=e==='north'||e==='south';line(g,x-(h?18:0),y-(h?0:18),x+(h?18:0),y+(h?0:18),'door');}
    if(mine)g.onclick=event=>{event.stopPropagation();this.handlers.place?.();};
    this.svg.append(g);
  }
}
