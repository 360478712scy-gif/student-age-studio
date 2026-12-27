/* Shared offline Chinese, English, pinyin and initial-letter matching. */
(()=>{
'use strict';
const cache=new Map(),known=new Map();let dictionary=window.STUDIO_PINYIN||{},asked=false;
/* 拼音字典较大，第一次点进搜索框时才读 */
globalThis.document?.addEventListener('focusin',e=>{if(asked||!e.target.matches?.('input[type=search],[data-find]')||!window.Desk?.need)return;asked=true;window.Desk.need('pinyin').then(()=>{if(window.STUDIO_PINYIN){dictionary=window.STUDIO_PINYIN;cache.clear();}}).catch(()=>{});});
const normalize=value=>String(value??'').normalize('NFKC').toLocaleLowerCase().replace(/ü/g,'v').normalize('NFD').replace(/[\u0300-\u036f]/g,'');
const compact=value=>value.replace(/[\s_\-'’]+/g,'');
function prepare(text){if(cache.has(text))return cache.get(text);const tokens=[...text].map(c=>dictionary[c]||[c]),value={tokens,full:tokens.map(v=>v[0]).join(''),initials:tokens.map(v=>v[0][0]||'').join('')};cache.set(text,value);if(cache.size>20000)cache.delete(cache.keys().next().value);return value;}
/* 同一批名称每敲一个字就要比一遍：规范化过的名称和正在查的词都记着 */
function plain(value){const text=String(value??'');let found=known.get(text);if(found===undefined){found=normalize(text);if(text.length<200){if(known.size>40000)known.clear();known.set(text,found);}}return found;}
let asking=null,asked_='',roman_='';function ask(query){if(query!==asking){asking=query;asked_=normalize(query).trim();const text=compact(asked_);roman_=/^[a-z0-9]+$/.test(text)?text:'';}return asked_;}
function alternatives(query,tokens,initials){let active=new Set();for(const variants of tokens){const next=new Set();active.add(0);for(const offset of active)for(const pronunciation of variants){const part=initials?pronunciation[0]:pronunciation;if(!part)continue;const tail=query.slice(offset);if(part.startsWith(tail))return true;if(tail.startsWith(part))next.add(offset+part.length);}active=next;}return false;}
function matches(query,...values){query=ask(query);if(!query)return true;const roman=roman_,texts=[];for(const v of values)for(const one of Array.isArray(v)?v:[v])if(one!=null){const text=plain(one);if(text.includes(query))return true;texts.push(text);}if(!roman)return false;return texts.some(text=>{const value=prepare(compact(text));return value.full.includes(roman)||value.initials.includes(roman)||alternatives(roman,value.tokens,false)||alternatives(roman,value.tokens,true);});}
window.StudentAgeSearch={matches};
})();
