// Adapted for the native offset 360-degree CSIRO grid.
import GeoJSONReader from 'jsts/org/locationtech/jts/io/GeoJSONReader.js';
import InteriorPointArea from 'jsts/org/locationtech/jts/algorithm/InteriorPointArea.js';
import IsValidOp from 'jsts/org/locationtech/jts/operation/valid/IsValidOp.js';
import {wkbToGeojson} from 'hyparquet/src/wkb.js';

const reader = new GeoJSONReader();

export function originalPoint(raw) {
  const bytes = raw instanceof Uint8Array ? raw : new Uint8Array(raw);
  const geometry = wkbToGeojson({view:new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength),offset:0});
  if(!['Polygon','MultiPolygon'].includes(geometry.type))return null;
  const geom=reader.read(geometry), env=geom.getEnvelopeInternal();
  if(env.getMaxX()-env.getMinX()>180 || geom.isEmpty() || !IsValidOp.isValid(geom))return null;
  const p=InteriorPointArea.getInteriorPoint(geom);
  return p && Number.isFinite(p.x) && Number.isFinite(p.y) && Math.abs(p.x)<=180 && Math.abs(p.y)<=90 ? [p.x,p.y] : null;
}

export function nativeCell(x,y,grid) {
  const col=Math.floor(((((x-grid.x)%360)+360)%360)/grid.dx),row=Math.floor((y-grid.y)/grid.dy);
  return col>=0&&col<grid.width&&row>=0&&row<grid.height ? row*grid.width+col : -1;
}
