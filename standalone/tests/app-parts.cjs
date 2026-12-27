'use strict';
// Take top-level functions, constants and window.X=… assignments out of app.js by name. Tests name what they need and
// do not depend on what happens to stand before or after it in the file.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
function reader(file){
 const lines=fs.readFileSync(path.join(__dirname,'..',file),'utf8').split('\n');
 const one=name=>{
  const word=name.replaceAll('.','\\.'),start=lines.findIndex(line=>new RegExp('^(?:async )?function '+word+'\\(|^(?:const|let) '+word+'\\b|^'+word+'=').test(line));
  if(start<0)throw Error(file+' has no top-level '+name);
  for(let end=start;end<Math.min(lines.length,start+600);end++){const text=lines.slice(start,end+1).join('\n');try{new vm.Script(text);return text;}catch(error){if(!(error instanceof SyntaxError))throw error;}}
  throw Error('cannot find the end of '+name);
 };
 return (...names)=>names.map(one).join('\n')+'\n';
}
module.exports={reader,app:reader('app.js')};
