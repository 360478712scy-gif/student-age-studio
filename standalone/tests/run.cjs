'use strict';
// Runs the Node tests of the editor, several at a time:
//   node standalone/tests/run.cjs [part of a name …]
// Tests that drive a browser need PLAYWRIGHT_MODULE (path of the installed playwright package) and are
// skipped without it; CHROME_PATH picks another browser than the one playwright brings.
const fs=require('node:fs'),os=require('node:os'),path=require('node:path'),{execFile}=require('node:child_process');
const root=path.join(__dirname,'../..'),own=new Set(['run.cjs','app-parts.cjs','editor-server.cjs']),wanted=process.argv.slice(2);
const files=['standalone/tests','qa/tests'].flatMap(dir=>fs.readdirSync(path.join(root,dir)).filter(name=>name.endsWith('.cjs')&&!own.has(name)).sort().map(name=>dir+'/'+name)).filter(file=>!wanted.length||wanted.some(part=>file.includes(part)));
const skipped=[],failed=[],queue=[];let done=0;
for(const file of files){const text=fs.readFileSync(path.join(root,file),'utf8');(text.includes('PLAYWRIGHT_MODULE')&&!process.env.PLAYWRIGHT_MODULE?skipped:queue).push(file);}
if(!files.length){console.error('No test matches '+wanted.join(', '));process.exit(1);}
const total=queue.length;
function next(){
 const file=queue.shift();if(!file)return;const start=Date.now();
 execFile(process.execPath,['--expose-gc',file],{cwd:root,timeout:process.env.CI?600000:180000,maxBuffer:32*1024*1024},(error,out,err)=>{
  done++;console.log((error?'✗ ':'✓ ')+file+'  '+((Date.now()-start)/1000).toFixed(1)+' s');if(error){failed.push(file);console.log((out+err).trim().split('\n').slice(-30).join('\n'));}
  if(done===total)finish();else next();
 });
}
function finish(){if(skipped.length)console.log('Skipped: '+skipped.join(', '));console.log(failed.length?failed.length+' of '+total+' failed: '+failed.join(', '):total+' passed');process.exitCode=failed.length?1:0;}
if(!total)finish();for(let i=0;i<Math.min(process.env.CI?2:4,os.cpus().length,total);i++)next();
