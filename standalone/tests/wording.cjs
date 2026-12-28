'use strict';
// Nobody reads an English error in the editor. One place puts them into Chinese, the same way as the service does, and every place of the
// interface that shows the text of an error goes through it.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const root=path.join(__dirname,'..'),read=name=>fs.readFileSync(path.join(root,name),'utf8'),sent=[],heard={};
const LABEL=vm.runInNewContext('('+/const LABEL = (\{[\s\S]*?\});/.exec(read('desk-pick.js'))[1]+')'),window={STUDIO_TOKEN:'t',Desk:{tableLabel:(t,other)=>LABEL[t]||other},addEventListener:(name,run)=>{heard[name]=run;}},first=()=>sent.splice(0).map(s=>s.text.split('\n')[0]);
vm.runInNewContext(read('desk-words.js'),{window,location:{pathname:'/'},fetch:(url,o)=>{sent.push(JSON.parse(o.body));return Promise.resolve();},JSON,String,Set});
const {STUDIO_WORDS:words,STUDIO_KEEP:keep,STUDIO_TELL:tell,STUDIO_ANSWER:answer}=window,PLAIN='操作未完成，请重试。详细原因已写入错误日志。',named=(name,message,more)=>Object.assign(Error(message),{name,stack:undefined},more);
for(const [text,said] of JSON.parse(read('tests/wording-cases.json')))assert.equal(words(text),said,text);
const fault=Object.assign(new TypeError('enter is not a function'),{stack:'TypeError: enter is not a function\n    at go (navigation.js:1)'});
assert.match(words(fault),/^[^A-Za-z]+$/);
// What is not shown is kept, once.
keep(fault,'here');keep(fault,'here');keep(Error('请先打开一个模组。'));heard.unhandledrejection({reason:Object.assign(Error('x is undefined'),{stack:'x is undefined'})});
assert.deepEqual(first(),['TypeError: enter is not a function','x is undefined']);
// Saying and keeping in one. An error without a word of Chinese is never shown, whatever it looks like; its cause is named where it is known.
for(const [error,said,other] of [[named('Error','weird'),PLAIN],[named('Error','503'),PLAIN],[named('Error','EvtCfg.json'),PLAIN],[named('NotAllowedError',''),'没有访问权限，请检查系统设置后重试。'],[named('OverconstrainedError',''),'无法使用麦克风。','无法使用麦克风。'],
 [named('InvalidStateError','The source image could not be decoded.'),'文件格式不受支持，无法读取。'],[named('SyntaxError',"Expected ',' or '}' after property value in JSON at position 17 (line 3 column 5)"),'内容格式有误（第 3 行第 5 列），无法读取。'],
 // A browser repeats the piece of the text it stumbled over: Chinese inside of an English sentence.
 [named('SyntaxError','Unexpected token \'天\', ...""name": 天台}" is not valid JSON'),'内容格式有误，无法读取。'],
 // “Not found” in a fault of the code itself says nothing about files.
 [named('NotFoundError',"Failed to execute 'removeChild' on 'Node': The node to be removed is not a child of this node."),PLAIN],[named('Error','图片尺寸过大。'),'图片尺寸过大。'],['已保存。','已保存。'],['','尚未登录','尚未登录'],[null,PLAIN],
 // The window itself reaches only the service of the editor; what the service writes speaks of the network.
 [named('TypeError','Load failed'),'无法连接编辑器的本地服务，请重新打开拾光工坊。'],['Load failed','无法连接，请检查网络后重试。']])assert.equal(tell(error,other),said);
assert.deepEqual(first(),['Error: weird','Error: 503','Error: EvtCfg.json','NotAllowedError: ','OverconstrainedError: ','InvalidStateError: The source image could not be decoded.',"SyntaxError: Expected ',' or '}' after property value in JSON at position 17 (line 3 column 5)",'SyntaxError: Unexpected token \'天\', ...""name": 天台}" is not valid JSON',"NotFoundError: Failed to execute 'removeChild' on 'Node': The node to be removed is not a child of this node.",'TypeError: Load failed','Load failed']);
// Safari writes only the places into a stack. What was cancelled on purpose is no fault.
tell(named('TypeError',"undefined is not an object (evaluating 'a.b')",{stack:'go@http://127.0.0.1/pack/core.js:1:2'}));assert.equal(sent[0].text,"TypeError: undefined is not an object (evaluating 'a.b')\ngo@http://127.0.0.1/pack/core.js:1:2");sent.length=0;
assert.equal(tell(named('AbortError','The user aborted a request.')),'操作已取消。');assert.equal(sent.length,0);
// The question of the browser about an empty or wrong field, and what it forgets once the author writes on.
for(const [flaw,said] of [['valueMissing','此项为必填内容。'],['tooLong','内容超出字数上限。'],['rangeOverflow','数值超出可用范围。'],['typeMismatch','内容格式有误。'],['patternMismatch','内容格式有误。']]){
 const field={validity:{[flaw]:true},setCustomValidity(text){this.said=text;this.validity.customError=!!text;}};heard.invalid({target:field});assert.equal(field.said,said);heard.input({target:field});assert.equal(field.said,'');
}

/* ── The scripts ── What stands around every word of a script: strings, comments and regular expressions are stepped over, the holes of
   templates are code. `open` lists the brackets around the word: the call a bracket belongs to, whether it is a block of statements, and
   the name under which an error is caught in it. */
function scan(text,see){
 const open=[],caught=new Map(),TIGHT=/^(?:return|typeof|case|in|of|do|else|void|delete|throw|new|await|yield)$/,name=c=>/[\w$]/.test(c||'');let i=0,line=1,before='',chain='';
 const step=n=>{for(;n-->0;i++)if(text[i]==='\n')line++;};
 while(i<text.length){
  const c=text[i],rest=text.slice(i,i+80);
  if(open.at(-1)?.kind==='`'){if(c==='\\')step(2);else if(c==='`'){open.pop();before='x';chain='';i++;}else if(rest.startsWith('${')){open.push({kind:'${'});before='(';i+=2;}else step(1);continue;}
  if(/\s/.test(c)){step(1);continue;}
  if(rest.startsWith('//')){while(i<text.length&&text[i]!=='\n')i++;continue;}
  if(rest.startsWith('/*')){step(text.indexOf('*/',i)+2-i);continue;}
  if(c==='"'||c==="'"){let n=1;while(i+n<text.length&&text[i+n]!==c)n+=text[i+n]==='\\'?2:1;step(n+1);before='x';chain='';continue;}
  if(c==='`'){open.push({kind:'`'});i++;continue;}
  if(c==='/'&&(TIGHT.test(before)||!/[\w$)\]}]$/.test(before))){let n=1,set=false;while(i+n<text.length&&(text[i+n]!=='/'||set)){if(text[i+n]==='\\')n++;else if(text[i+n]==='[')set=true;else if(text[i+n]===']')set=false;n++;}step(n+1);while(name(text[i]))i++;before='x';chain='';continue;}
  if(name(c)){
   let n=1;while(name(text[i+n]))n++;const word=text.slice(i,i+n),dot=before==='.',m=word==='catch'&&!dot&&/^catch\s*\((\w+)\)\s*\{/.exec(rest);if(m)caught.set(i+m[0].length-1,m[1]);
   chain=dot&&chain?chain+'.'+word:word;see({word,dot,line,open,before:text.slice(Math.max(0,i-40),i).trimEnd(),after:text.slice(i+n,i+n+40).trimStart(),piece:text.slice(Math.max(0,i-80),i+n+30).replace(/\s+/g,' ')});before=word;step(n);continue;
  }
  if(rest.startsWith('?.')&&!/\d/.test(text[i+2])){before='.';i+=2;continue;}
  if((c==='+'||c==='-')&&text[i+1]===c&&/[\w$)\]]$/.test(before)){i+=2;continue;}
  if(c==='(')open.push({kind:c,call:chain,fault:/(?:^|\.)catch$/.test(chain)&&/^\(\s*(?:async\s*)?\(?\s*(\w+)\s*\)?\s*=>/.exec(rest)?.[1]});
  else if(c==='{')open.push({kind:c,block:/^(?:|=>|[;{})]|else|try|finally|do)$/.test(before),fault:caught.get(i)});else if(c==='[')open.push({kind:c});else if(/[)\]}]/.test(c))open.pop();
  before=rest.startsWith('=>')?'=>':c;if(before==='=>')i++;if(c!=='.')chain='';i++;
 }
 assert.equal(open.length,0,'brackets');
}
/* These put a text into Chinese themselves, or show it to nobody; what is thrown again is shown by somebody else. */
const SAFE=/^(?:window\.)?STUDIO_(?:TELL|WORDS|KEEP|REPORT_ERROR|NOTIFY|TOAST)$|^(?:D\.|window\.Desk\.)?(?:toast|fail)$|^Error$|^console\.|(?:^|\.)test$/;
const native=text=>text.split('\n').flatMap((l,k)=>[...(l.match(/<input\b[^>]*\btype="?file\b[^>]*>/g)||[]).filter(tag=>!/ hidden\b/.test(tag)).map(tag=>[k+1,tag+' shows the button of the browser']),.../\bwindow\.(?:alert|confirm|prompt)\(|(?<![\w.$])(?:alert|prompt)\(/.test(l)?[[k+1,'a window of the browser']]:[]]);
function shown(text){
 const out=native(text);
 scan(text,({word,dot,line,open,before,after,piece})=>{
  let i=open.length;while(i-->0&&!open[i].block)if(open[i].kind==='('&&SAFE.test(open[i].call))return;
  const near=open.at(-1),bare=!dot&&!/^(?:\.|\?\.|\(|\[|=>)/.test(after)&&open.some(o=>o.fault===word);
  if(dot&&word==='message'&&!/^(?:[!=]==?|=(?!=)|\??\.(?:includes|startsWith|endsWith|match)\()/.test(after)||word==='statusText'
   ||bare&&(near?.kind==='${'||near?.kind==='('&&/^(?:String|esc|h)$/.test(near.call)||/\+$/.test(before)||/^\+/.test(after)||/(?:textContent|innerHTML|innerText|title)\s*=$/.test(before)))out.push([line,piece]);
 });
 return out;
}
// The check itself: what it has to find, and what it has to leave alone.
for(const bad of ["try{}catch(e){box.textContent=e.message;}","run().catch(e=>say(e.message,true));","run().catch((e)=>{note=`失败：${e}`;});","try{}catch(error){say('失败：'+error);}","try{}catch(x){a.innerHTML=esc(x);}","if(!r.ok)say(r.statusText);","show(job.error?.message||'')","const a=x/2,b=/[/]['\"`]/;say(e.message)","`<input type=\"file\" accept=\"a\">`","if(alert('x'))go();"])assert.equal(shown(bad).length,1,bad);
for(const good of ["try{}catch(e){box.textContent=window.STUDIO_TELL(e);}","run().catch(fail)","try{}catch(e){if(e.message==='x'||e.message.includes('y'))throw e;fail(e);}","throw Error(v.error||v.message)","toast('修改尚未应用：'+e.message)","console.warn(`${e.message}`)","`<input type=\"file\" hidden>`","// say(e.message)\n'e.message'"])assert.deepEqual(shown(good),[],good);
// Whose text nobody sees. Every entry has to be there still.
const NOBODY=[
 ['app.js','window.Desk.troubles||=[]','the assistant is told the original'],
 ['desk-fx.js','fallBack(e.message)','goes to the console with the reason why the page draws by itself'],['desk-fx.js','fallBack(e?.message)','the same'],
 ['desk-stage.js',"post({ t: 'noform', msg:",'a worker reports to desk-fx.js, which only takes note of it'],['desk-stage.js',"post({ t: 'dive-none', msg:",'the same, to desk-dive.js'],['desk-stage.js',"post({ t: 'oops', msg:",'the same, written to the console'],['desk-stage.js','const fail = why =>','the same: the picture is shown without its light'],
 ['live-portrait-worker.js','this.fail(String(error?.message || error))','a worker reports to live-portrait.js, which shows the still picture instead'],
 ['preview-ui.js','r.reason?.message||r.reason','goes to the console'],
],left=new Set(NOBODY),found=[];
for(const file of fs.readdirSync(root).filter(name=>name.endsWith('.js')&&!['desk-words.js','search-pinyin.js'].includes(name)))for(const [line,what] of shown(read(file))){const known=NOBODY.filter(([f,piece])=>f===file&&what.includes(piece));if(known.length)known.forEach(k=>left.delete(k));else found.push(`${file}:${line}: ${what}`);}
assert.deepEqual(found,[],'Texts of errors that are shown without window.STUDIO_TELL or window.STUDIO_WORDS:\n'+found.join('\n')+'\n');assert.deepEqual([...left],[],'exceptions that are no longer needed');
assert.deepEqual(native(read('index.html')),[]);
assert.equal(JSON.parse(read('desk-packs.json')).core.js[0],'desk-words.js','the words come first of all');

(async()=>{
 // An answer that is not what the service writes: the cause is named, the original kept. A broken line stays what it is.
 await assert.rejects(answer({url:'/api/x',json:async()=>{throw named('SyntaxError','Unexpected token \'<\', "<!doctype "... is not valid JSON');}}),{message:'本地服务返回了无法读取的结果。'});assert.match(first()[0],/^SyntaxError: Unexpected token/);
 await assert.rejects(answer({json:async()=>{throw named('TypeError','network error');}}),{message:'network error'});assert.deepEqual(await answer({json:async()=>({a:1})}),{a:1});
 console.log('wording: ok');
})().catch(error=>{console.error(error);process.exitCode=1;});
