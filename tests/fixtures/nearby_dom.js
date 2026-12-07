// Small DOM contract for the reversible disclosure controller. Layout and
// accessibility are checked separately in a real browser; no package is needed.
class Element {
  constructor(tag) { this.tagName=tag.toUpperCase(); this.childNodes=[]; this.parentNode=null; this.attributes=new Map(); this.style={}; this.listeners={}; this.colSpan=1; }
  get children(){return this.childNodes.filter(n=>n instanceof Element);}
  get firstElementChild(){return this.children[0]||null;}
  get parentElement(){return this.parentNode instanceof Element ? this.parentNode : null;}
  get id(){return this.getAttribute('id')||'';} set id(v){this.setAttribute('id',v);}
  get className(){return this.getAttribute('class')||'';} set className(v){this.setAttribute('class',v);}
  get classList(){return {contains:v=>this.className.split(' ').includes(v)};}
  get isConnected(){return document.documentElement.contains(this);}
  get cells(){return this.children.filter(n=>['TD','TH'].includes(n.tagName));}
  get tHead(){return this.children.find(n=>n.tagName==='THEAD')||null;}
  getAttribute(k){return this.attributes.has(k)?this.attributes.get(k):null;}
  setAttribute(k,v){this.attributes.set(k,String(v));}
  removeAttribute(k){this.attributes.delete(k);}
  hasAttribute(k){return this.attributes.has(k);}
  append(...nodes){for(const node of nodes){node.remove();node.parentNode=this;this.childNodes.push(node);}}
  before(node){const parent=this.parentNode,index=parent.childNodes.indexOf(this);node.remove();node.parentNode=parent;parent.childNodes.splice(index,0,node);}
  after(node){const parent=this.parentNode,index=parent.childNodes.indexOf(this);node.remove();node.parentNode=parent;parent.childNodes.splice(index+1,0,node);}
  replaceWith(node){this.before(node);this.remove();}
  remove(){if(this.parentNode){const parent=this.parentNode;parent.childNodes.splice(parent.childNodes.indexOf(this),1);this.parentNode=null;}}
  contains(node){return this===node||this.childNodes.some(n=>n.contains(node));}
  matches(selector){return selector.split(',').some(raw=>{const s=raw.trim();if(s.startsWith('.'))return this.classList.contains(s.slice(1));if(s.startsWith('['))return this.hasAttribute(s.slice(1,-1));if(s==='a[href^="#"]')return this.tagName==='A'&&(this.getAttribute('href')||'').startsWith('#');return this.tagName===s.toUpperCase();});}
  closest(selector){for(let n=this;n;n=n.parentElement)if(n instanceof Element&&n.matches(selector))return n;return null;}
  querySelectorAll(selector){return this.children.flatMap(n=>[...(n.matches(selector)?[n]:[]),...n.querySelectorAll(selector)]);}
  cloneNode(deep){const n=new Element(this.tagName);n.attributes=new Map(this.attributes);if(deep)for(const child of this.children)n.append(child.cloneNode(true));return n;}
  focus(){document.activeElement=this;}
  getBoundingClientRect(){return {top:100};}
  addEventListener(name,fn){(this.listeners[name]??=[]).push(fn);}
}
class HTMLDetailsElement extends Element {constructor(){super('details');this.open=false;}}
class CommentNode extends Element {constructor(){super('#comment');}}
const document={
  documentElement:new Element('html'),listeners:{},
  createElement:tag=>tag==='details'?new HTMLDetailsElement():new Element(tag),
  createComment:()=>new CommentNode(),
  getElementById(id){return [this.documentElement,...this.documentElement.querySelectorAll('[id]')].find(n=>n.id===id)||null;},
  addEventListener(name,fn){(this.listeners[name]??=[]).push(fn);},
};
const window={scrollBy(){throw new Error('No layout change should request a page jump in this fixture');}};
const text=(tag,value)=>{const n=document.createElement(tag);n.textContent=value;return n;};
const button=(value,fn)=>{const n=text('button',value);n.addEventListener('click',fn);return n;};
const body=document.createElement('body');document.documentElement.append(body);document.activeElement=body;
const add=(tag,parent=body,id='')=>{const n=document.createElement(tag);if(id)n.id=id;parent.append(n);return n;};
const link=(parent,id,href)=>{const n=add('a',parent,id);n.setAttribute('href',href);n.textContent=id;return n;};
const click=(target,extra={})=>{const e={target,button:0,defaultPrevented:false,preventDefault(){this.defaultPrevented=true;},...extra};for(const fn of document.listeners.click||[])fn(e);return e;};
const escape=()=>{const e={key:'Escape',preventDefault(){}};for(const fn of document.listeners.keydown||[])fn(e);};
const panels=()=>body.querySelectorAll('.nearby-panel').length;
const assert=(condition,message)=>{if(!condition)throw new Error(message);};
