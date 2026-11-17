import {asyncBufferFromUrl,parquetMetadataAsync,parquetReadObjects} from 'hyparquet';
import {compressors} from 'hyparquet-compressors';
import {originalPoint} from './point-engine.js';

let controller;
const metadataCache=new Map();
self.onmessage=async event=>{
  controller?.abort();controller=new AbortController();
  const {id,bounds,files,selectedId}=event.data, signal=controller.signal;
  const started=performance.now();let transferred=0,candidates=0,invalid=0;
  try{
    const pad=.0001,[w,s,e,n]=bounds;
    const chosen=files.filter(f=>f.bbox[0]<=e+pad&&f.bbox[2]>=w-pad&&f.bbox[1]<=n+pad&&f.bbox[3]>=s-pad);
    if(chosen.length>12)throw new Error('Zoom further; the window intersects too many source fragments');
    const records=new Map();
    for(const item of chosen){
      self.postMessage({id,type:'progress',message:`Reading original fragment ${item.id} (${chosen.indexOf(item)+1}/${chosen.length})`});
      const customFetch=async(url,init)=>{
        if(signal.aborted)throw new DOMException('Cancelled','AbortError');
        const r=await fetch(url,{...init,signal});
        const etag=r.headers.get('etag')?.replaceAll('\"','');if(item.etag&&etag&&etag!==item.etag)throw new Error('Source identity changed; the pinned release was not substituted');
        if(init?.headers?.get('Range')&&r.status!==206)throw new Error('Source did not honour a range read; full-file download was stopped');
        transferred+=Number(r.headers.get('content-length')||0);
        if(transferred>96*1024*1024)throw new Error('Window reads exceeded 96 MB; zoom further and retry');
        return r;
      };
      const file=await asyncBufferFromUrl({url:item.url,byteLength:item.bytes,fetch:customFetch});
      let metadata=metadataCache.get(item.id);
      if(!metadata){metadata=await parquetMetadataAsync(file,{geoparquet:false});metadataCache.set(item.id,metadata);if(metadataCache.size>16)metadataCache.delete(metadataCache.keys().next().value);}
      if(Number(metadata.num_rows)!==item.rows)throw new Error('Fragment row count differs from the pinned manifest');
      const rows=await parquetReadObjects({file,metadata,columns:['id','geometry'],compressors,utf8:false,geoparquet:false,
        parsers:{geometryFromBytes:b=>b},
        filter:{'bbox.xmin':{$lte:e+pad},'bbox.xmax':{$gte:w-pad},'bbox.ymin':{$lte:n+pad},'bbox.ymax':{$gte:s-pad}}});
      candidates+=rows.length;
      if(candidates>250000)throw new Error('Too many candidate buildings; use a smaller window');
      for(const row of rows){
        const p=originalPoint(row.geometry);
        if(!p){invalid++;continue;}
        if(row.id!==selectedId&&!(p[0]>=w&&p[0]<e&&p[1]>=s&&p[1]<n))continue;
        const prior=records.get(row.id);
        if(prior&&(prior.x!==p[0]||prior.y!==p[1]))throw new Error('Conflicting source ID; duplicate records were not adopted');
        records.set(row.id,{id:row.id,x:p[0],y:p[1],fragment:item.id});
      }
      if(signal.aborted)throw new DOMException('Cancelled','AbortError');
    }
    self.postMessage({id,type:'complete',points:[...records.values()],bounds,selectedId,
      receipt:{release:'2026-10-21.0',fragments:chosen.map(f=>f.id),candidates,invalid,transferred,seconds:(performance.now()-started)/1000,selection:'original unclipped polygon point-on-surface in half-open viewport; no sampling',country_assignment:'viewport-only; not recomputed national statistics'}});
  }catch(error){if(error.name!=='AbortError')self.postMessage({id,type:'error',message:error.message});}
};
