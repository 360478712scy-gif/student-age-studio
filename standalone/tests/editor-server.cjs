'use strict';
// A real editor server for browser tests: a small made-up mod, own settings, own cache, no game.
const fs=require('node:fs'),os=require('node:os'),path=require('node:path'),{spawn}=require('node:child_process');
const root=path.join(__dirname,'..');
async function launch(tables={}){
 const temp=fs.mkdtempSync(path.join(os.tmpdir(),'studio-flow-')),zh=path.join(temp,'Mods/Test/Cfgs/zh-cn'),ready=path.join(temp,'ready.json');let log='';
 const write=(file,value)=>{fs.mkdirSync(path.dirname(file),{recursive:true});fs.writeFileSync(file,JSON.stringify(value));};
 write(path.join(temp,'Mods/Test/manifest.json'),{name:'流程验证'});write(path.join(temp,'User/display-settings.json'),{onboardingComplete:true,autoSave:false,cachePath:path.join(temp,'Cache')});fs.mkdirSync(path.join(temp,'Cache'));
 for(const [name,rows]of Object.entries(tables))write(path.join(zh,name+'.json'),rows);
 const server=spawn(process.env.STUDIO_PYTHON||(process.platform==='win32'?'python':'python3'),['-B',path.join(root,'server.py'),'--mods',path.join(temp,'Mods'),'--workshop',path.join(temp,'Workshop'),'--game',path.join(temp,'Game'),'--ready-file',ready],{env:{...process.env,STUDIO_USER_DATA_ROOT:path.join(temp,'User'),STUDIO_CACHE_ROOT:path.join(temp,'Cache'),STUDIO_BACKUP_ROOT:path.join(temp,'Backups')},stdio:['ignore','ignore','pipe']});
 server.stderr.on('data',text=>log+=text);
 const stop=async()=>{if(server.exitCode===null){const gone=new Promise(r=>server.once('exit',r));server.kill();await gone;}fs.rmSync(temp,{recursive:true,force:true,maxRetries:5,retryDelay:200});};
 for(let i=0;!fs.existsSync(ready);i++){if(server.exitCode!==null||i>600){await stop();throw Error('The server did not start: '+log);}await new Promise(r=>setTimeout(r,50));}
 const url=JSON.parse(fs.readFileSync(ready,'utf8')).url,address=new URL(url),headers={'X-Studio-Token':address.hash.slice(1),'Content-Type':'application/json'};
 const api=async(route,body)=>{const r=await fetch(address.origin+'/api/'+route,{method:body?'POST':'GET',headers,body:body?JSON.stringify(body):undefined}),v=await r.json();if(!r.ok)throw Error(route+': '+v.error);return v;};
 return {url,api,stop,folder:zh,read:name=>JSON.parse(fs.readFileSync(path.join(zh,name+'.json'),'utf8')),get log(){return log;}};
}
const entered=page=>page.waitForFunction(()=>window.STUDIO_BOOTSTRAPPING===false&&window.STUDIO_CURRENT_PROJECT?.()&&document.getElementById('studio-onboarding')?.hidden,null,{timeout:60000});
module.exports={launch,entered};
