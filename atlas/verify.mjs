import {build} from './node_modules/esbuild/lib/main.js';
import {readFile,writeFile,mkdir} from 'node:fs/promises';
import {gunzipSync} from 'node:zlib';
import {createHash} from 'node:crypto';
import path from 'node:path';
import {pathToFileURL,fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..'),site=path.join(root,'data/atlas-wildfire-site');
await build({entryPoints:[path.join(root,'atlas/src/point-engine.js')],bundle:true,platform:'node',format:'esm',outfile:path.join(site,'point-engine.mjs')});
const {originalPoint,nativeCell}=await import(pathToFileURL(path.join(site,'point-engine.mjs')).href);
const data=JSON.parse(await readFile(path.join(site,'atlas-data.json'),'utf8'));
const input=JSON.parse(await readFile(path.join(site,'engine-cases.json'),'utf8'));
let coordinates=0,cells=0,invalid=0,maxDelta=0;
for(const c of input.cases){const p=originalPoint(new Uint8Array(Buffer.from(c.wkb,'base64')));if(c.point===null){if(p!==null)invalid++;continue;}if(!p){invalid++;continue;}const delta=Math.max(Math.abs(p[0]-c.point[0]),Math.abs(p[1]-c.point[1]));maxDelta=Math.max(maxDelta,delta);if(delta>1e-12)coordinates++;if(nativeCell(p[0],p[1],data.grid)!==c.cell)cells++;}
for(const c of input.grid_cases)if(nativeCell(c.x,c.y,data.grid)!==c.cell)cells++;
const unpack=x=>gunzipSync(Buffer.from(x,'base64'));
const classes=unpack(data.heat_payload),reasons=unpack(data.reason_payload);
const fwi=[2,10,30].map(rp=>{const b=unpack(data.fwi_payloads[rp]);return new Float32Array(b.buffer,b.byteOffset,b.byteLength/4)});
function classify(a,b,c){if(![a,b,c].every(x=>Number.isFinite(x)&&x>0)||a>b||b>c)return 4;return a>30?0:b>20?1:c>15?2:3;}
let nativeMismatch=0;for(let i=0;i<classes.length;i++)if(classify(fwi[0][i],fwi[1][i],fwi[2][i])!==classes[i])nativeMismatch++;
const pbuf=unpack(data.sgp_payload),pv=new DataView(pbuf.buffer,pbuf.byteOffset,pbuf.byteLength),sgCounts=[0,0,0,0,0],ids=new Set();let sgCellMismatch=0;
for(let n=0;n<data.sgp_count;n++){const o=n*36,x=pv.getFloat64(o+16,true),y=pv.getFloat64(o+24,true),cell=pv.getInt32(o+32,true);ids.add(pbuf.subarray(o,o+16).toString('hex'));if(nativeCell(x,y,data.grid)!==cell)sgCellMismatch++;sgCounts[classes[cell]]++;}
const sg=data.countries.find(c=>c.iso3==='SGP'),sgMatch=sgCounts.every((n,i)=>n===sg.counts[data.classes[i]]);
const totalByClass=data.classes.map(k=>data.countries.reduce((n,c)=>n+c.counts[k],0)+data.diagnostic_countries.reduce((n,c)=>n+Number(c[k]),0));
const countryMatch=totalByClass.every((n,i)=>n===data.global_class_counts[data.classes[i]])&&totalByClass.reduce((a,b)=>a+b,0)===data.source_unique_records;
const edges=[[30,30,30,1],[20,20,20,2],[15,15,15,3],[30.01,31,32,0],[10,20.01,25,1],[10,15,15.01,2],[0,10,20,4],[20,19,25,4]];
const edgeMismatch=edges.filter(([a,b,c,k])=>classify(a,b,c)!==k).length;
const result={status:coordinates||cells||invalid||nativeMismatch||sgCellMismatch||!sgMatch||!countryMatch||ids.size!==data.sgp_count||edgeMismatch?'failed':'passed',geometry_reference:'Shapely/GEOS on retained original Singapore geometries and synthetic edge cases',geometry_cases:input.cases.length,coordinate_mismatches_at_1e12:coordinates,maximum_coordinate_difference_degrees:maxDelta,native_cell_and_seam_mismatches:cells,unsupported_geometry_mismatches:invalid,native_FWI_cells_compared:classes.length,native_class_mismatches:nativeMismatch,singapore_records_checked:data.sgp_count,singapore_unique_IDs:ids.size,singapore_cell_mismatches:sgCellMismatch,singapore_composite_counts_match:sgMatch,all_country_and_diagnostic_totals_match:countryMatch,strict_threshold_edge_mismatches:edgeMismatch,atlas_data_sha256:createHash('sha256').update(await readFile(path.join(site,'atlas-data.json'))).digest('hex'),scope:'Computational/data presentation checks, not independent wildfire-risk validation.'};
await writeFile(path.join(root,'review/atlas/engine-payload-audit.json'),JSON.stringify(result,null,2)+'\n');console.log(JSON.stringify(result,null,2));if(result.status!=='passed')process.exit(1);
