// Adapted from the owner-private extreme-heat atlas for CSIRO fire-weather data.
import {Map as GLMap,NavigationControl,ScaleControl,AttributionControl,Popup,addProtocol,setWorkerUrl,setWorkerCount} from 'maplibre-gl';
import {Protocol} from 'pmtiles';

const data=JSON.parse(document.getElementById('atlas-data').textContent);
const byCountry=new Map(data.countries.map(c=>[c.iso3,c]));
const labels=['High','Medium','Low','Very low','Unknown'],colors=['#b3262e','#e89427','#287da5','#b5c2bb','#7d63a4'];
const classNames={high:'High',medium:'Medium',low:'Low',very_low:'Very low',unknown:'Unknown',medium_high:'Medium + high'};
const bandLimits=['RP2 FWI >30','Otherwise RP10 >20','Otherwise RP30 >15','Qualified remainder','Unqualified support'];
const scenarioNames={composite:'Composite · RP2 / 10 / 30','2':'2-year FWI','10':'10-year FWI','30':'30-year FWI'};
const number=new Intl.NumberFormat('en-US'),displayNames=new Intl.DisplayNames(['en'],{type:'region'});
const $=id=>document.getElementById(id),esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const state={country:'WORLD',rp:'composite',hazard:'high',metric:'share',pointClass:-1,layers:{country:true,heat:true,buildings:true,points:true,basemap:location.protocol!=='file:'}};
const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
let heat,reasons,sgpBuffer,sgpView,sgpFeatures=null,pointWorker,queryId=0,queryBusy=false,pendingSelection=null;
const fwiValues={};
let remotePoints=new Map(),lastReceipt=null,lastBounds=null,lastQueryKey='',queryTimer,inspectSequence=0,selectedRecord=null,mapReady=false,valuesPromise,recordPopup;
const worldFeatures=window.topojson.feature(data.world,data.world.objects.features);
for(const f of worldFeatures.features){f.properties.id=data.display_id_aliases[f.properties.id]||f.properties.id;f.id=f.properties.id;}


function countryName(c){if(!c)return 'Global';if(c.standard_code===false)return c.name;try{return displayNames.of(c.alpha2)||c.name;}catch{return c.name;}}
function toast(text){$('toast').textContent=text;$('toast').hidden=false;clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('toast').hidden=true,4000);}
function status(text){$('load-status').textContent=text;}
function percent(value,total){if(!(total>0))return'—';const p=value/total*100;return p>0&&p<.01?'<0.01%':`${p.toFixed(2)}%`;}
function scenarioCounts(record){return record.counts;}
function selectedCount(record){if(!record||!(record.total>0))return null;const c=scenarioCounts(record);return state.hazard==='medium_high'?c.high+c.medium:c[state.hazard];}
function globalRecord(){return{iso3:'WORLD',total:data.source_unique_records,counts:data.global_class_counts,assessed:data.source_unique_records-data.global_class_counts.unknown};}
function activeCountry(){return state.country==='WORLD'?globalRecord():byCountry.get(state.country);}
function scenarioTitle(){return scenarioNames[state.rp];}
function bandTitle(key){return classNames[key]+(key==='unknown'?'':' fire-weather');}
function cellAt(x,y){const nx=data.grid.x+(((x-data.grid.x)%360)+360)%360,col=Math.floor((nx-data.grid.x)/data.grid.dx),row=Math.floor((y-data.grid.y)/data.grid.dy);return col>=0&&col<data.grid.width&&row>=0&&row<data.grid.height?row*data.grid.width+col:-1;}
function cellBounds(cell){const row=Math.floor(cell/data.grid.width),col=cell%data.grid.width;return[data.grid.x+col*data.grid.dx,data.grid.y+(row+1)*data.grid.dy,data.grid.x+(col+1)*data.grid.dx,data.grid.y+row*data.grid.dy];}
function cellFeature(cell,shift=0){const[w,s,e,n]=cellBounds(cell),value=state.rp==='composite'?null:fwiValues[state.rp]?.[cell];return{type:'Feature',properties:{cell,c:heat[cell],v:Number.isFinite(value)?value:null},geometry:{type:'Polygon',coordinates:[[[w+shift,s],[e+shift,s],[e+shift,n],[w+shift,n],[w+shift,s]]]}};}
const fwiColorStops=[[0,'#dbe9e3'],[15,'#8ab8be'],[20,'#e0ca85'],[30,'#df9a49'],[50,'#bc5140'],[80,'#7b2434']];
function rgbFor(cell,scenario){if(heat[cell]===4)return [125,99,164];if(scenario==='composite'){const c=colors[heat[cell]];return [1,3,5].map(i=>parseInt(c.slice(i,i+2),16));}const value=fwiValues[scenario][cell];let j=fwiColorStops.findIndex(x=>x[0]>=value);if(j<0)j=fwiColorStops.length-1;const hi=fwiColorStops[j],lo=fwiColorStops[Math.max(0,j-1)],t=hi[0]===lo[0]?0:Math.max(0,Math.min(1,(value-lo[0])/(hi[0]-lo[0])));return [1,3,5].map(i=>Math.round(parseInt(lo[1].slice(i,i+2),16)*(1-t)+parseInt(hi[1].slice(i,i+2),16)*t));}
function gridColorExpression(){return state.rp==='composite'?classColors:['case',['==',['get','c'],4],colors[4],['interpolate',['linear'],['coalesce',['get','v'],0],...fwiColorStops.flat()]];}
function empty(){return{type:'FeatureCollection',features:[]};}
async function ungzip(bytes){if(bytes[0]!==31||bytes[1]!==139)return bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength);return new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();}
function from64(text){const decoded=atob(text),b=new Uint8Array(decoded.length);for(let i=0;i<decoded.length;i++)b[i]=decoded.charCodeAt(i);return b;}
const coreReady=Promise.all([ungzip(from64(data.heat_payload)),ungzip(from64(data.reason_payload)),ungzip(from64(data.sgp_payload)),...[2,10,30].map(rp=>ungzip(from64(data.fwi_payloads[rp])))]).then(([h,r,s,...fwi])=>{
  heat=new Uint8Array(h);reasons=new Uint8Array(r);sgpBuffer=s;sgpView=new DataView(s);
  [2,10,30].forEach((key,i)=>{fwiValues[key]=new Float32Array(fwi[i]);if(fwiValues[key].length!==data.grid.width*data.grid.height)throw new Error('FWI source length mismatch');});
  if(heat.length!==data.grid.width*data.grid.height||sgpBuffer.byteLength!==data.sgp_count*36)throw new Error('Embedded data integrity check failed');
});

const pmProtocol=new Protocol();addProtocol('pmtiles',pmProtocol.tile);
setWorkerCount(2);setWorkerUrl(URL.createObjectURL(new Blob([window.ATLAS_MAP_WORKER],{type:'text/javascript'})));
addProtocol('heat',async(params,controller)=>{
  await coreReady;
  const [scenario,...tile]=params.url.replace('heat://','').split('/'),[z,tx,ty]=tile.map(Number),grid=heat,size=256,world=2**z*size;
  const canvas=new OffscreenCanvas(size,size),ctx=canvas.getContext('2d'),image=ctx.createImageData(size,size);
  const rgb=colors.map(c=>[parseInt(c.slice(1,3),16),parseInt(c.slice(3,5),16),parseInt(c.slice(5,7),16)]);
  const cols=new Int32Array(size);for(let x=0;x<size;x++){const lon=(tx*size+x+.5)/world*360-180;cols[x]=Math.floor(((((lon-data.grid.x)%360)+360)%360)/data.grid.dx);}
  for(let y=0;y<size;y++){
    const lat=Math.atan(Math.sinh(Math.PI*(1-2*(ty*size+y+.5)/world)))*180/Math.PI,row=Math.floor((lat-data.grid.y)/data.grid.dy);
    for(let x=0;x<size;x++)if(row>=0&&row<data.grid.height&&cols[x]>=0&&cols[x]<data.grid.width){const cell=row*data.grid.width+cols[x],c=grid[cell],color=rgbFor(cell,scenario),p=(y*size+x)*4;image.data[p]=color[0];image.data[p+1]=color[1];image.data[p+2]=color[2];image.data[p+3]=c===4?((x+y)%8<2?100:35):105;}
  }
  if(controller.signal.aborted)throw new DOMException('Cancelled','AbortError');
  ctx.putImageData(image,0,0);return{data:await(await canvas.convertToBlob({type:'image/png'})).arrayBuffer()};
});

const onlineBasemap=location.protocol!=='file:';
const map=new GLMap({container:'map',style:onlineBasemap?data.basemap_style:{version:8,sources:{},layers:[{id:'paper',type:'background',paint:{'background-color':'#e8eee7'}}]},center:[15,22],zoom:1.1,minZoom:0,maxZoom:22,dragRotate:false,pitchWithRotate:false,renderWorldCopies:true,attributionControl:false,hash:false,canvasContextAttributes:{preserveDrawingBuffer:true}});
map.touchZoomRotate.disableRotation();map.addControl(new NavigationControl({showCompass:false}),'top-right');map.addControl(new ScaleControl({maxWidth:120,unit:'metric'}),'bottom-left');map.addControl(new AttributionControl({compact:true,customAttribution:'<a href="https://openfreemap.org/" target="_blank">OpenFreeMap</a> · <a href="https://openmaptiles.org/" target="_blank">© OpenMapTiles</a> · <a href="https://www.openstreetmap.org/copyright" target="_blank">© OpenStreetMap</a> · <a href="https://docs.overturemaps.org/attribution/" target="_blank">© Overture</a> · World Bank / CSIRO'}),'bottom-right');
window.atlasDebug={map,state,get remotePoints(){return remotePoints},get heat(){return heat},get fwiValues(){return fwiValues},get selectedRecord(){return selectedRecord},get lastReceipt(){return lastReceipt}};

function countryValue(c){const count=selectedCount(c);return count===null||(c.assessed===0&&state.hazard!=='unknown')?null:state.metric==='share'?100*count/c.total:Math.log10(count+1);}
function countryLocatorData(){const shown=new Set(worldFeatures.features.map(f=>f.properties.id));return{type:'FeatureCollection',features:data.countries.filter(c=>!shown.has(c.iso3)&&c.locator).map(c=>({type:'Feature',properties:{id:c.iso3,v:countryValue(c),hasData:c.total>0&&(c.assessed>0||state.hazard==='unknown')},geometry:{type:'Point',coordinates:c.locator}}))};}
function countryData(){for(const f of worldFeatures.features){const c=byCountry.get(f.properties.id);f.properties.hasData=!!c&&c.total>0&&(c.assessed>0||state.hazard==='unknown');f.properties.v=c?countryValue(c):null;}if(mapReady)map.getSource('country-locators')?.setData(countryLocatorData());return worldFeatures;}
const countryColors=['interpolate',['linear'],['coalesce',['get','v'],0],0,'#f3eddf',state.metric==='share'?25:2.5,'#e6c68c',state.metric==='share'?50:5,'#dca454',state.metric==='share'?75:7.5,'#c77c3e',state.metric==='share'?100:9.5,'#aa4c30'];
function colorExpression(){return['interpolate',['linear'],['coalesce',['get','v'],0],0,'#f3eddf',state.metric==='share'?25:2.5,'#e6c68c',state.metric==='share'?50:5,'#dca454',state.metric==='share'?75:7.5,'#c77c3e',state.metric==='share'?100:9.5,'#aa4c30'];}
const classColors=['match',['get','c'],0,colors[0],1,colors[1],2,colors[2],3,colors[3],colors[4]];

function updateSummary(){const record=activeCountry(),count=selectedCount(record),name=state.country==='WORLD'?'Global, including unassigned':countryName(record);
  $('rp-select').value=state.rp;$('rp-map-select').value=state.rp;
  $('scenario-note').textContent=state.rp==='composite'?'Official source combination: RP2 >30; otherwise RP10 >20; otherwise RP30 >15.':'Raw FWI grid only · '+(100/Number(state.rp)).toFixed(2).replace(/\.?0+$/,'')+'% annual exceedance of this weather return level. Country totals and point classes remain composite.';
  $('band-label').textContent='Composite class';
  for(const option of $('hazard-select').options)option.textContent=bandTitle(option.value);
  $('summary-title').textContent=name;$('summary-status').textContent=record.total===0?'No mapped inventory':record.assessed===0?'Unknown FWI support':'Composite totals';
  $('summary-value').textContent=count===null||(record.assessed===0&&state.hazard!=='unknown')?'—':state.metric==='share'?percent(count,record.total):number.format(count);
  $('summary-context').textContent=record.total===0?'No mapped inventory is available for this source country feature.':record.assessed===0&&state.hazard!=='unknown'?`${number.format(record.total)} mapped points; all have unknown FWI support. A classified share is unavailable.`:`${bandTitle(state.hazard)} · ${number.format(count)} of ${number.format(record.total)} mapped points · ${percent(record.assessed,record.total)} classified. Unknown stays in the denominator.`;
  $('class-stack').replaceChildren();$('class-table').replaceChildren();
  for(let i=0;i<5;i++){
    const c=record.counts[data.classes[i]],span=document.createElement('span');span.style.background=colors[i];span.style.flex=c||0;$('class-stack').append(span);
    const row=document.createElement('button');row.type='button';row.className='class-row';row.setAttribute('aria-pressed',String(state.hazard===data.classes[i]));row.title=`Filter original points by ${labels[i]} composite fire-weather class`;row.innerHTML=`<span class="class-label"><i class="swatch" style="background:${colors[i]}"></i><span>${labels[i]}<small>${bandLimits[i]}</small></span></span><span class="count">${number.format(c)}</span><span class="share">${percent(c,record.total)}</span>`;row.addEventListener('click',()=>{state.hazard=data.classes[i];state.pointClass=i;$('hazard-select').value=state.hazard;refreshExposure();});$('class-table').append(row);
  }
  $('map-title').textContent=state.country==='WORLD'?'Buildings & fire-weather conditions':`${countryName(record)} · Fire-weather screening`;
  $('map-kicker').textContent=`${state.country==='WORLD'?'GLOBAL ATLAS':state.country} / ${scenarioTitle()} / 1981–2016`;
}
function updateLegend(){const detailed=map.getZoom()>=5;
  if(!detailed){$('legend').innerHTML=`<div class="legend-title">Composite · ${bandTitle(state.hazard)} · ${state.metric==='share'?'share of mapped points':'count (log scale)'}</div><div class="gradient"></div><div class="gradient-labels"><span>${state.metric==='share'?'0%':'0'}</span><span>${state.metric==='share'?'50%':'100k'}</span><span>${state.metric==='share'?'100%':'1B+'}</span></div><div class="legend-note">Unknown points stay in the denominator. Grey/hatch: no result or no qualified support. Zoom in for the selected FWI grid.</div>`;
  }else{
    const raw=state.rp!=='composite';
    $('legend').innerHTML=`<div class="legend-title">${raw?scenarioNames[state.rp]+' · continuous FWI, dimensionless':'Composite fire-weather classes'} · native 0.5° cells</div>${raw?'<div class="fwi-gradient"></div><div class="gradient-labels"><span>0</span><span>15</span><span>30</span><span>50</span><span>80+</span></div>':''}<div class="legend-categories"><button class="legend-filter ${state.pointClass===-1?'active':''}" data-class="-1" aria-pressed="${state.pointClass===-1}">All points</button><button class="legend-filter ${state.pointClass===-2?'active':''}" data-class="-2" aria-pressed="${state.pointClass===-2}">Medium + high</button>${labels.map((name,i)=>`<button class="legend-filter ${state.pointClass===i?'active':''}" data-class="${i}" aria-pressed="${state.pointClass===i}" title="${bandLimits[i]}"><i class="swatch" style="background:${colors[i]}"></i>${name}</button>`).join('')}</div><div class="legend-note">Points use composite classes in every view. Grid context stays visible. Grey footprints are previews. Weather screening, not a predicted burn footprint.</div>`;
    $('legend').querySelectorAll('[data-class]').forEach(b=>b.addEventListener('click',()=>{state.pointClass=Number(b.dataset.class);updatePoints();updateLegend();saveView();}));
  }
}

function layer(id,visible){if(map.getLayer(id))map.setLayoutProperty(id,'visibility',visible?'visible':'none');}
function updateLayers(){if(!mapReady)return;
  for(const id of ['country-fill','country-missing','country-locators'])layer(id,state.layers.country);
  for(const id of ['heat-raster','heat-fill','heat-unknown','heat-outline'])layer(id,state.layers.heat);
  for(const id of ['building-fill','building-line'])layer(id,state.layers.buildings);
  layer('points',state.layers.points);if(onlineBasemap)for(const id of data.basemap_layer_ids)layer(id,state.layers.basemap);
  if(map.getZoom()<5)updateLegend();
}
function worldBounds(){const b=map.getBounds();return[Math.max(-180,b.getWest()),Math.max(-85.0511,b.getSouth()),Math.min(180,b.getEast()),Math.min(85.0511,b.getNorth())];}
function intersects(a,b){return a[0]<=b[2]&&a[2]>=b[0]&&a[1]<=b[3]&&a[3]>=b[1];}
function within(bounds,x,y){return x>=bounds[0]&&x<bounds[2]&&y>=bounds[1]&&y<bounds[3];}
function windowArea(bounds){return Math.max(0,(bounds[2]-bounds[0])*111.32*Math.cos((bounds[1]+bounds[3])/2*Math.PI/180)*(bounds[3]-bounds[1])*111.32);}
function buildSGP(){if(sgpFeatures)return;sgpFeatures=[];for(let i=0;i<data.sgp_count;i++){const o=i*36,x=sgpView.getFloat64(o+16,true),y=sgpView.getFloat64(o+24,true),cell=sgpView.getInt32(o+32,true);sgpFeatures.push({type:'Feature',id:i+1,properties:{n:i,c:heat[cell],cell,kind:'sgp'},geometry:{type:'Point',coordinates:[x,y]}});}}
function sgpId(n){const bytes=new Uint8Array(sgpBuffer,n*36,16),s=[...bytes].map(b=>b.toString(16).padStart(2,'0')).join('');return`${s.slice(0,8)}-${s.slice(8,12)}-${s.slice(12,16)}-${s.slice(16,20)}-${s.slice(20)}`;}
function updatePoints(){if(!mapReady||!heat)return;const bounds=worldBounds(),features=[];let original=0;const sgpIds=new Set(),dedup=remotePoints.size&&lastBounds&&intersects(lastBounds,[103.60,1.15,104.42,1.48]);
  const included=c=>state.pointClass===-1||(state.pointClass===-2?c<=1:c===state.pointClass);
  if(map.getZoom()>=9&&intersects(bounds,[103.60,1.15,104.42,1.48])){buildSGP();for(const f of sgpFeatures){const[x,y]=f.geometry.coordinates;if(within(bounds,x,y)){original++;if(dedup)sgpIds.add(sgpId(f.properties.n));if(included(f.properties.c))features.push(f);}}}
  for(const p of remotePoints.values())if(within(bounds,p.x,p.y)){
    if(sgpIds.has(p.id))continue;
    original++;const cell=cellAt(p.x,p.y),c=cell>=0?heat[cell]:4;if(!included(c))continue;
    features.push({type:'Feature',id:p.id,properties:{id:p.id,kind:'remote',cell,c},geometry:{type:'Point',coordinates:[p.x,p.y]}});
  }
  map.getSource('points').setData({type:'FeatureCollection',features});
  const text=map.getZoom()<9?'Global total: 2,533,842,612 unique building records':`Original points in view: ${number.format(original)}${state.pointClass!==-1?` · Filtered: ${number.format(features.length)} (${state.pointClass===-2?'Medium + high':labels[state.pointClass]})`:''} · ${scenarioNames[state.rp]} · Window counts are not national totals`;
  $('viewport-status').textContent=text;document.body.dataset.visiblePoints=String(features.length);window.atlasDebug.visibleFeatures=features;
}
function updateHeatCells(){if(!mapReady||!heat)return;const bounds=worldBounds(),features=[];
  if(map.getZoom()>=7){let c0=Math.max(0,Math.floor((bounds[0]-data.grid.x)/data.grid.dx)),c1=Math.min(data.grid.width-1,Math.floor((bounds[2]-data.grid.x)/data.grid.dx)),r0=Math.max(0,Math.floor((bounds[3]-data.grid.y)/data.grid.dy)),r1=Math.min(data.grid.height-1,Math.floor((bounds[1]-data.grid.y)/data.grid.dy));
    if((c1-c0+1)*(r1-r0+1)<=2500)for(let r=r0;r<=r1;r++)for(let c=c0;c<=c1;c++)features.push(cellFeature(r*data.grid.width+c));
    if(bounds[2]>data.grid.x+360)for(let r=r0;r<=r1;r++)features.push(cellFeature(r*data.grid.width,360));
  }
  map.getSource('heat-cells').setData({type:'FeatureCollection',features});
}

function heatPoint(p){return cellAt(p.x,p.y);}
async function valuesForCell(cell){await coreReady;return [2,10,30].map(rp=>fwiValues[rp][cell]);}
function reasonText(cell){if(cell<0)return 'Outside native raster extent';return ['Qualified support','Ambiguous zero support','Return-level inversion','Non-finite source value','Negative or NoData','Declared NoData','Outside raster extent'][reasons[cell]]||'Unknown';}
function selectedCell(cell){map.getSource('selected-cell').setData(cell<0?empty():{type:'FeatureCollection',features:[cellFeature(cell)]});}
function recordDisplay(record){const seq=++inspectSequence;selectedRecord=record;$('clear-selection').hidden=false;$('export-record').hidden=false;const cell=record.cell,c=cell>=0?heat[cell]:4;
  $('inspector-title').textContent=record.id?'Original building point':'Native fire-weather cell';
  $('inspector-body').innerHTML=`<div class="record-kind">${record.id?'ORIGINAL BUILDING POINT':'NATIVE FIRE-WEATHER CELL'}</div>${record.id?`<div class="record-id">${esc(record.id)}</div>`:''}<div class="record-meta"><div><strong>${scenarioTitle()}</strong></div><div>Composite class <strong>${labels[c]} fire-weather</strong> · ${reasonText(cell)}</div>${record.x!==undefined?`<div>Longitude <strong>${record.x.toFixed(8)}</strong> · Latitude <strong>${record.y.toFixed(8)}</strong></div>`:''}<div>Native cell <strong>${cell<0?'Outside extent':cell}</strong></div>${record.id?`<div>${record.kind==='sgp'?'Complete retained Singapore frame':'Original GeoParquet window point'} · Unclipped polygon</div>`:''}</div><div class="record-values" id="record-values">Reading original FWI…</div>`;
  selectedCell(cell);if(record.x!==undefined)map.getSource('selected-point').setData({type:'FeatureCollection',features:[{type:'Feature',properties:{},geometry:{type:'Point',coordinates:[record.x,record.y]}}]});else map.getSource('selected-point').setData(empty());
  recordPopup?.remove();
  if($('atlas').classList.contains('presentation')||$('atlas').classList.contains('panel-hidden')){
    const node=document.createElement('div');node.className='point-popup';node.innerHTML=`<strong>${labels[c]} · ${scenarioNames[state.rp]}</strong>${record.id?`<div class="record-id">${esc(record.id)}</div>`:`<div>Native cell ${cell}</div>`}`;
    const more=document.createElement('button');more.textContent='View source record';more.addEventListener('click',()=>{$('atlas').classList.remove('panel-hidden','presentation');$('panel-button').setAttribute('aria-expanded','true');$('present-button').setAttribute('aria-pressed','false');$('present-button').textContent='Present';map.resize();$('inspector').scrollIntoView({block:'nearest',behavior:'smooth'});recordPopup.remove();});node.append(more);
    const anchor=record.x!==undefined?[record.x,record.y]:record.viewpoint||map.getCenter();recordPopup=new Popup({offset:12,maxWidth:'280px'}).setLngLat(anchor).setDOMContent(node).addTo(map);
  }else $('inspector').scrollIntoView({block:'nearest',behavior:reduced?'auto':'smooth'});
  if(cell<0)$('record-values').textContent='No native FWI value outside the delivered raster extent.';
  if(cell>=0)valuesForCell(cell).then(values=>{if(seq!==inspectSequence)return;selectedRecord.fwi=values;$('record-values').innerHTML=values.map((v,i)=>`<div class="${state.rp===String([2,10,30][i])?'active-scenario':''}"><span>${[2,10,30][i]}-year${state.rp===String([2,10,30][i])?' · selected':''}</span><strong>${Number.isFinite(v)?`${v.toFixed(2)} FWI`:'NoData'}</strong></div>`).join('');}).catch(error=>{if(seq===inspectSequence)$('record-values').textContent=`Source values are not loaded; class still comes from the pinned native grid. ${error.message}`;});
}
function inspectFeature(f){if(f.properties.kind==='sgp'){const n=Number(f.properties.n),o=n*36;recordDisplay({id:sgpId(n),x:sgpView.getFloat64(o+16,true),y:sgpView.getFloat64(o+24,true),cell:sgpView.getInt32(o+32,true),point_number:n+1,kind:'sgp',release:data.release});}
  else{const p=remotePoints.get(f.properties.id);if(p)recordDisplay({...p,cell:heatPoint(p),kind:'remote',release:data.release,query_receipt:lastReceipt});}}
function createPointWorker(){if(pointWorker)return;pointWorker=new Worker(URL.createObjectURL(new Blob([window.ATLAS_POINT_WORKER],{type:'text/javascript'})));pointWorker.onmessage=e=>{const message=e.data;if(message.id!==queryId)return;
  if(message.type==='progress'){status(message.message);return;}queryBusy=false;
  if(message.type==='error'){pendingSelection=null;lastQueryKey='';status(`Original points are not loaded: ${message.message}. Zoom further to retry.`);return;}
  remotePoints=new Map(message.points.map(p=>[p.id,p]));lastReceipt=message.receipt;lastBounds=message.bounds;updatePoints();status(`Loaded original window points: ${number.format(message.points.length)} · ${(message.receipt.transferred/1048576).toFixed(1)}MB · ${message.receipt.seconds.toFixed(1)}s (not a national count)`);
  if(pendingSelection){const p=remotePoints.get(pendingSelection);pendingSelection=null;if(p){recordDisplay({...p,cell:heatPoint(p),kind:'remote',release:data.release,query_receipt:lastReceipt});}else status('The original point for this footprint was not retrieved. A tile centre was not substituted.');}
};pointWorker.onerror=e=>{queryBusy=false;status(`Original-point reader error: ${e.message}`);};}
function requestOriginals(bounds,selectedId=null){if(!mapReady||!state.layers.points)return;const key=bounds.map(v=>v.toFixed(5)).join(',');if(key===lastQueryKey&&!selectedId)return;lastQueryKey=key;createPointWorker();queryBusy=true;pendingSelection=selectedId;queryId++;pointWorker.postMessage({id:queryId,bounds,selectedId,files:data.fragments});status('Reading original building geometry for this window…');}
function scheduleOriginals(){clearTimeout(queryTimer);if(!mapReady||!state.layers.points||pendingSelection)return;const bounds=worldBounds();
  if(map.getZoom()<15||windowArea(bounds)>16){if(!queryBusy)status(map.getZoom()<7?'Choose any country; zoom to a neighbourhood to load original building points.':'Zoom to a neighbourhood (window ≤16 km²) to load original points automatically.');return;}
  if(lastBounds&&bounds[0]>=lastBounds[0]&&bounds[1]>=lastBounds[1]&&bounds[2]<=lastBounds[2]&&bounds[3]<=lastBounds[3])return;
  // Complete Singapore points are already available; source-native reads remain
  // available near its borders and throughout every other country.
  if(state.country==='SGP'&&bounds[0]>=103.68&&bounds[2]<=103.99&&bounds[1]>=1.25&&bounds[3]<=1.43){status('All Singapore original points are retained; no remote reread is needed.');return;}
  queryTimer=setTimeout(()=>requestOriginals(bounds),850);
}
function updateCameraInfo(){const c=map.getCenter();$('coordinates').textContent=`${c.lng.toFixed(5)}°, ${c.lat.toFixed(5)}° · z${map.getZoom().toFixed(1)}`;}
function cityOptions(){const select=$('city-select');select.replaceChildren();const first=document.createElement('option');first.value='';first.textContent='Choose a city';select.append(first);data.cities.forEach((c,i)=>{if(state.country!=='WORLD'&&c.country!==state.country)return;const o=document.createElement('option');o.value=String(i);o.textContent=`${c.english} · ${countryName(byCountry.get(c.country))}`;select.append(o);});}
function showWorld(duration=850){map.fitBounds([[-175,-57],[180,82]],{padding:{top:80,bottom:80,left:innerWidth>760&&!$('atlas').classList.contains('panel-hidden')?365:20,right:45},maxZoom:1.3,duration:reduced?0:duration});}
function clearSelection(){inspectSequence++;selectedRecord=null;pendingSelection=null;if(mapReady){map.getSource('selected-cell').setData(empty());map.getSource('selected-point').setData(empty());}$('inspector-title').textContent='Select a feature';$('inspector-body').textContent='Select a country, original building point or native fire-weather cell.';$('clear-selection').hidden=true;$('export-record').hidden=true;recordPopup?.remove();}
function selectCountry(iso,move=true){if(iso!==state.country){clearSelection();pointWorker?.terminate();pointWorker=null;queryBusy=false;queryId++;remotePoints=new Map();lastReceipt=null;lastBounds=null;lastQueryKey='';}state.country=iso;state.pointClass=-1;$('country-select').value=iso;cityOptions();updateSummary();if(mapReady){map.getSource('countries').setData(countryData());updateLegend();if(move){if(iso==='WORLD')showWorld();else{const c=byCountry.get(iso);if(c.bounds){let[w,s,e,n]=c.bounds;if(e-w<.03){w-=.025;e+=.025;}if(n-s<.03){s-=.025;n+=.025;}map.fitBounds([[w,s],[e,n]],{padding:{top:100,bottom:90,left:innerWidth>760&&!$('atlas').classList.contains('panel-hidden')?370:35,right:70},maxZoom:13,duration:reduced?0:1000});}}}}saveView();}
function refreshExposure(){updateSummary();if(mapReady){map.getSource('countries').setData(countryData());map.setPaintProperty('country-fill','fill-color',['case',['get','hasData'],colorExpression(),'#c4cec2']);map.setPaintProperty('country-locators','circle-color',colorExpression());updateHeatCells();updatePoints();updateLegend();}saveView();}
async function selectScenario(rp){if(!scenarioNames[rp])return;state.rp=rp;await coreReady;if(mapReady){map.getSource('heat-raster').setTiles([`heat://${rp}/{z}/{x}/{y}`]);map.setPaintProperty('heat-fill','fill-color',gridColorExpression());}refreshExposure();if(selectedRecord)recordDisplay({...selectedRecord});}
function saveView(){if(!mapReady)return;const c=map.getCenter(),params=new URLSearchParams({view:`${c.lng.toFixed(5)},${c.lat.toFixed(5)},${map.getZoom().toFixed(2)}`,country:state.country,rp:state.rp,hazard:state.hazard,metric:state.metric,points:String(state.pointClass)});try{history.replaceState(null,'','#'+params.toString());}catch{} }
function restoreView(){const params=new URLSearchParams(location.hash.slice(1)),country=params.get('country');if(country==='WORLD'||byCountry.has(country))state.country=country;if(scenarioNames[params.get('rp')])state.rp=params.get('rp');if(classNames[params.get('hazard')])state.hazard=params.get('hazard');if(['share','count'].includes(params.get('metric')))state.metric=params.get('metric');const filter=Number(params.get('points'));if(params.has('points')&&Number.isInteger(filter)&&filter>=-2&&filter<=4)state.pointClass=filter;$('country-select').value=state.country;$('rp-select').value=state.rp;$('hazard-select').value=state.hazard;$('metric-select').value=state.metric;cityOptions();const raw=(params.get('view')||'').split(',').map(Number);if(raw.length===3&&raw.every(Number.isFinite)&&Math.abs(raw[0])<=180&&Math.abs(raw[1])<=85&&raw[2]>=0&&raw[2]<=22)map.jumpTo({center:raw.slice(0,2),zoom:raw[2]});else showWorld(0);}

map.on('load',async()=>{
  await coreReady;
  restoreView();
  map.addSource('countries',{type:'geojson',data:countryData()});
  map.addLayer({id:'country-fill',type:'fill',source:'countries',paint:{'fill-color':['case',['get','hasData'],colorExpression(),'#c4cec2'],'fill-opacity':['interpolate',['linear'],['zoom'],5,.83,7,0]}});
  const pattern=new Uint8Array(8*8*4);for(let y=0;y<8;y++)for(let x=0;x<8;x++)if((x+y)%8<2){const p=(y*8+x)*4;pattern[p]=117;pattern[p+1]=125;pattern[p+2]=116;pattern[p+3]=120;}map.addImage('unknown-hatch',{width:8,height:8,data:pattern});
  map.addLayer({id:'country-missing',type:'fill',source:'countries',maxzoom:7,filter:['==',['get','hasData'],false],paint:{'fill-pattern':'unknown-hatch','fill-opacity':.8}});
  map.addLayer({id:'country-borders',type:'line',source:'countries',paint:{'line-color':'#768973','line-opacity':['interpolate',['linear'],['zoom'],2,.5,8,.18],'line-width':.6}});
  map.addSource('country-locators',{type:'geojson',data:countryLocatorData()});map.addLayer({id:'country-locators',type:'circle',source:'country-locators',maxzoom:7,paint:{'circle-color':colorExpression(),'circle-radius':4,'circle-stroke-color':'#fff','circle-stroke-width':1}});
  map.addSource('heat-raster',{type:'raster',tiles:[`heat://${state.rp}/{z}/{x}/{y}`],tileSize:256,minzoom:5,maxzoom:6});map.addLayer({id:'heat-raster',type:'raster',source:'heat-raster',minzoom:5,maxzoom:7,paint:{'raster-resampling':'nearest','raster-fade-duration':0,'raster-opacity':.7}});
  map.addSource('heat-cells',{type:'geojson',data:empty()});map.addLayer({id:'heat-fill',type:'fill',source:'heat-cells',minzoom:7,paint:{'fill-color':gridColorExpression(),'fill-opacity':.23}});map.addLayer({id:'heat-unknown',type:'fill',source:'heat-cells',minzoom:7,filter:['==',['get','c'],4],paint:{'fill-pattern':'unknown-hatch','fill-opacity':.65}});map.addLayer({id:'heat-outline',type:'line',source:'heat-cells',minzoom:7,paint:{'line-color':'#6d7c69','line-width':.7,'line-opacity':.35}});
  map.addSource('buildings',{type:'vector',url:`pmtiles://${data.tile_url}`,maxzoom:14});map.addLayer({id:'building-fill',type:'fill',source:'buildings','source-layer':'building',minzoom:10,paint:{'fill-color':'#71877b','fill-opacity':['interpolate',['linear'],['zoom'],10,.12,15,.28]}});map.addLayer({id:'building-line',type:'line',source:'buildings','source-layer':'building',minzoom:14,paint:{'line-color':'#5e7067','line-width':.55,'line-opacity':.6}});
  map.addSource('planning',{type:'geojson',data:data.sgp_basemap});map.addLayer({id:'planning-lines',type:'line',source:'planning',minzoom:10,paint:{'line-color':'#718771','line-width':.6,'line-opacity':.18}});
  map.addSource('points',{type:'geojson',data:empty(),maxzoom:19,tolerance:0});map.addLayer({id:'points',type:'circle',source:'points',minzoom:9,paint:{'circle-color':classColors,'circle-radius':['interpolate',['linear'],['zoom'],9,.7,13,2.2,17,4,22,6],'circle-opacity':.95,'circle-stroke-width':['interpolate',['linear'],['zoom'],9,0,15,.3],'circle-stroke-color':'#fff'}});
  map.addSource('selected-cell',{type:'geojson',data:empty()});map.addLayer({id:'selected-cell',type:'line',source:'selected-cell',paint:{'line-color':'#365944','line-width':2,'line-dasharray':[4,2]}});
  map.addSource('selected-point',{type:'geojson',data:empty()});map.addLayer({id:'selected-point',type:'circle',source:'selected-point',paint:{'circle-radius':8,'circle-color':'#fff','circle-opacity':.05,'circle-stroke-color':'#284b37','circle-stroke-width':2}});
  mapReady=true;document.querySelectorAll('#atlas button,#atlas select,#atlas input').forEach(el=>el.disabled=false);if(!onlineBasemap)$('layer-basemap').disabled=true;updateSummary();updateLayers();updateLegend();updateHeatCells();updatePoints();updateCameraInfo();scheduleOriginals();saveView();document.body.dataset.ready='true';
});
window.addEventListener('hashchange',()=>{if(!mapReady)return;status('Opening saved view…');clearSelection();pointWorker?.terminate();pointWorker=null;queryBusy=false;queryId++;remotePoints=new Map();lastBounds=null;lastReceipt=null;lastQueryKey='';restoreView();selectScenario(state.rp);scheduleOriginals();});
map.on('moveend',()=>{if(!mapReady)return;updateHeatCells();updatePoints();updateLegend();updateCameraInfo();scheduleOriginals();saveView();});
map.on('mousemove',event=>{if(!mapReady)return;const layers=map.getZoom()<7?['country-fill','country-locators']:['points','building-fill'];const hit=map.queryRenderedFeatures(event.point,{layers});map.getCanvas().style.cursor=hit.length?'pointer':'';});
map.on('click',event=>{if(!mapReady)return;
  if(map.getZoom()<7){const hit=map.queryRenderedFeatures(event.point,{layers:['country-fill','country-locators']})[0],iso=hit?.properties.id;if(byCountry.has(iso)){selectCountry(iso);return;}}
  const point=map.queryRenderedFeatures([[event.point.x-6,event.point.y-6],[event.point.x+6,event.point.y+6]],{layers:['points']})[0];if(point){inspectFeature(point);return;}
  const building=map.queryRenderedFeatures(event.point,{layers:['building-fill']})[0];if(building?.properties.id){const id=building.properties.id;inspectSequence++;$('inspector-title').textContent='Building footprint · checking original point';$('inspector-body').innerHTML=`<div class="record-id">${esc(id)}</div><div>Reading the original unclipped polygon; a tile centre is not used.</div>`;const x=event.lngLat.lng,y=event.lngLat.lat;requestOriginals([x-.002,y-.002,x+.002,y+.002],id);return;}
  const cell=cellAt(event.lngLat.lng,event.lngLat.lat);recordDisplay({cell,kind:'heat-cell',viewpoint:[event.lngLat.lng,event.lngLat.lat],release:data.release});
});
let tileErrors=0;map.on('error',event=>{const message=event.error?.message||String(event.error||'');if(message.includes('tile.openstreetmap')&&++tileErrors>=4&&state.layers.basemap){state.layers.basemap=false;$('layer-basemap').checked=false;updateLayers();toast('Street basemap unavailable. Embedded boundaries, fire-weather cells and calculation points remain available.');}else if(message.includes('pmtiles')||message.includes('overturemaps-extras'))status('External footprint previews are unavailable. Original window points can still be requested.');else if(message)console.warn('Map:',message);});

data.countries.slice().sort((a,b)=>countryName(a).localeCompare(countryName(b),'en')).forEach(c=>{const o=document.createElement('option');o.value=c.iso3;o.textContent=`${countryName(c)} · ${c.iso3}`;$('country-select').append(o);});
$('country-select').addEventListener('change',()=>selectCountry($('country-select').value));
$('city-select').addEventListener('change',()=>{const selected=$('city-select').value;if(selected==='')return;const city=data.cities[Number(selected)];selectCountry(city.country,false);$('city-select').value=selected;map.easeTo({center:city.point,zoom:16.6,duration:reduced?0:1000});});
$('rp-select').addEventListener('change',()=>selectScenario($('rp-select').value));
$('rp-map-select').addEventListener('change',()=>selectScenario($('rp-map-select').value));
for(const[id,key]of[['hazard-select','hazard'],['metric-select','metric']])$(id).addEventListener('change',()=>{state[key]=$(id).value;if(key==='hazard')state.pointClass=state.hazard==='medium_high'?-2:data.classes.indexOf(state.hazard);refreshExposure();});
for(const key of Object.keys(state.layers)){const input=$('layer-'+key);input.checked=state.layers[key];if(key==='basemap'&&!onlineBasemap)input.disabled=true;input.addEventListener('change',()=>{state.layers[key]=input.checked;updateLayers();scheduleOriginals();});}
$('world-button').addEventListener('click',()=>selectCountry('WORLD'));$('sgp-button').addEventListener('click',()=>selectCountry('SGP'));
$('present-button').addEventListener('click',()=>{const active=$('atlas').classList.toggle('presentation');$('present-button').setAttribute('aria-pressed',String(active));$('present-button').textContent=active?'Exit presentation':'Present';map.resize();});
$('panel-button').addEventListener('click',()=>{const hide=$('atlas').classList.toggle('panel-hidden');$('panel-button').setAttribute('aria-expanded',String(!hide));map.resize();});
$('fullscreen-button').addEventListener('click',async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await $('atlas').requestFullscreen();}catch{toast('Use your browser full-screen shortcut. Presentation mode is enabled.');$('atlas').classList.add('presentation');map.resize();}});
document.addEventListener('fullscreenchange',()=>{map.resize();$('fullscreen-button').textContent=document.fullscreenElement?'Exit full screen':'Full screen';});
$('share-button').addEventListener('click',async()=>{saveView();try{await navigator.clipboard.writeText(location.href);toast('Local view link copied. Open it on this computer while the server is running.');}catch{toast('The view is saved in the address bar; copy its URL.');}});
$('methods-button').addEventListener('click',()=>$('methods-dialog').showModal());$('close-methods').addEventListener('click',()=>$('methods-dialog').close());
$('clear-selection').addEventListener('click',clearSelection);
$('export-record').addEventListener('click',()=>{if(!selectedRecord)return;const band=selectedRecord.cell>=0?data.classes[heat[selectedRecord.cell]]:'unknown';const record={...selectedRecord,displayed_grid:state.rp,displayed_return_period_years:state.rp==='composite'?null:Number(state.rp),weather_return_level_annual_exceedance:state.rp==='composite'?null:1/Number(state.rp),classification_type:'CSIRO_source_integrated_composite_fire_weather',fire_weather_class:band,unknown_reason:band==='unknown'?reasonText(selectedRecord.cell):null,qualification_status:reasonText(selectedRecord.cell),fwi_units:'dimensionless',fwi_baseline:'1981-2016',fwi_return_levels:selectedRecord.cell<0?null:Object.fromEntries([2,10,30].map(rp=>[rp,fwiValues[rp][selectedRecord.cell]])),data_commit:data.data_commit,qualification:'Composite building counts and point classes remain unchanged in raw RP views. FWI is dimensionless. The native grid is 0.5 degrees. This is historical fire-weather screening, not a predicted wildfire footprint or building damage probability.'};const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(record,null,2)],{type:'application/json'}));a.download=`fire-weather-${state.rp}-${record.id||record.cell}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);});

document.addEventListener('keydown',event=>{if(event.key==='Escape'&&$('atlas').classList.contains('presentation')){$('atlas').classList.remove('presentation');$('present-button').setAttribute('aria-pressed','false');$('present-button').textContent='Present';map.resize();}});
if(innerWidth<=760){$('atlas').classList.add('panel-hidden');$('panel-button').setAttribute('aria-expanded','false');}
updateSummary();document.querySelectorAll('#atlas button,#atlas select,#atlas input').forEach(el=>el.disabled=true);coreReady.catch(error=>{status(error.message);console.error(error);});
