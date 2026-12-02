export const $ = id => document.getElementById(id);
export const traits = {might:'力量', speed:'速度', knowledge:'知识', sanity:'理智'};
export const floors = {upper:'楼上', ground:'一层', basement:'地下室'};
export const decks = {item:'物品', omen:'预兆', event:'事件'};
export const colors = {red:'#cb8273', green:'#94b78c', blue:'#80a9c6', yellow:'#d1b668', purple:'#b299c5', white:'#ddd7c4', orange:'#c7a276', gray:'#a4aaa3'};
export function el(tag, className, text) { const node=document.createElement(tag); if(className) node.className=className; if(text!==undefined) node.textContent=text; return node; }
export function button(label, handler, className='') { const node=el('button',className,label); node.type='button'; node.addEventListener('click',handler); return node; }
export function replaceIfChanged(node, signature, draw) { if(node.dataset.signature===signature) return; node.dataset.signature=signature; node.replaceChildren(); draw(node); }
export function option(value, label) { const node=el('option','',label); node.value=value; return node; }
export function field(form, label, name, config={}) {
  const wrap=el('label','',label); let input;
  if(config.options) { input=el('select'); for(const [v,t] of config.options) input.append(option(v,t)); }
  else input=el(config.multiline?'textarea':'input');
  input.name=name;
  if(config.type) input.type=config.type;
  for(const key of ['min','max','step','maxLength','placeholder']) if(config[key]!==undefined) input[key]=config[key];
  if(config.value!==undefined) input.value=config.value;
  input.required=config.required!==false;
  wrap.append(input); form.append(wrap); return input;
}
