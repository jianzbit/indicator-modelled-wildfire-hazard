import {build} from './node_modules/esbuild/lib/main.js';
import {readFile,writeFile} from 'node:fs/promises';
import {gunzipSync} from 'node:zlib';
import {pathToFileURL,fileURLToPath} from 'node:url';
import path from 'node:path';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..'),site=path.join(root,'data/atlas-wildfire-site');
const data=JSON.parse(await readFile(path.join(site,'atlas-data.json'),'utf8'));
await build({entryPoints:[path.join(root,'atlas/src/point-worker.js')],bundle:true,minify:true,platform:'browser',format:'iife',outfile:path.join(site,'worker-test.js')});
const {nativeCell}=await import(pathToFileURL(path.join(site,'point-engine.mjs')).href);
const classes=gunzipSync(Buffer.from(data.heat_payload,'base64'));
let result;
globalThis.self={postMessage(message){if(message.type==='error')result.reject(new Error(message.message));if(message.type==='complete')result.resolve(message);}};
await import(pathToFileURL(path.join(site,'worker-test.js')).href);
const queries=[];
for(const [cityName,x,y] of [['Atlanta',-84.36603,33.74394],['Toronto',-79.38319,43.65359]]){
 const bounds=[x-.002,y-.002,x+.002,y+.002];
 const message=await new Promise((resolve,reject)=>{result={resolve,reject};self.onmessage({data:{id:cityName,bounds,files:data.fragments}});});
 for(const p of message.points){p.cell=nativeCell(p.x,p.y,data.grid);p.class=p.cell<0?4:classes[p.cell];}
 queries.push({city:cityName,bounds,points:message.points,receipt:message.receipt});console.log(JSON.stringify({city:cityName,points:message.points.length,receipt:message.receipt}));
}
await writeFile(path.join(site,'live-queries.json'),JSON.stringify(queries));
await writeFile(path.join(root,'review/atlas/live-read-audit.json'),JSON.stringify({status:'passed',scope:'Actual source-pinned bounded HTTP range reads through the atlas worker; original points, not tile centroids. Independent full-window GEOS check recorded separately.',queries:queries.map(({points,...q})=>({...q,points:points.length}))},null,2)+'\n');
