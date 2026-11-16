"""Independently replay complete atlas viewport frames with DuckDB and GEOS."""
import argparse,json
from pathlib import Path
import duckdb,numpy as np,shapely,rasterio
CLASSES=("high","medium","low","very_low","unknown")
ROOT=Path(__file__).resolve().parents[1]
args=argparse.ArgumentParser();args.add_argument('--extension-directory',type=Path);args=args.parse_args()
D=ROOT/'data/atlas-wildfire-site'
queries=json.loads((D/'live-queries.json').read_text());data=json.loads((D/'atlas-data.json').read_text())
con=duckdb.connect()
if args.extension_directory:con.execute('SET extension_directory=?',[str(args.extension_directory)])
con.execute('LOAD httpfs');con.execute('SET enable_geoparquet_conversion=false');con.execute("SET memory_limit='1GB'");con.execute('SET threads=2')
checks=[]
arrays=[]
for rp in [2,10,30]:
 with rasterio.open(ROOT/f'data/source/csiro_wf_max_fwi_rp{rp}.tif') as ds:arrays.append(ds.read(1));transform=ds.transform

for q in queries:
 w,s,e,n=q['bounds'];pad=.0001
 files=[v for v in data['fragments'] if v['bbox'][0]<=e+pad and v['bbox'][2]>=w-pad and v['bbox'][1]<=n+pad and v['bbox'][3]>=s-pad]
 rows=con.execute('SELECT id,geometry FROM read_parquet(?) WHERE bbox.xmin<=? AND bbox.xmax>=? AND bbox.ymin<=? AND bbox.ymax>=?',[[v['url'] for v in files],e+pad,w-pad,n+pad,s-pad]).fetchall()
 expected={}
 for ident,raw in rows:
  g=shapely.from_wkb(raw)
  if g.is_empty or not g.is_valid or g.geom_type not in ['Polygon','MultiPolygon'] or g.bounds[2]-g.bounds[0]>180:continue
  p=g.representative_point()
  if w<=p.x<e and s<=p.y<n:expected[ident]=(p.x,p.y)
 actual={p['id']:p for p in q['points']};assert actual.keys()==expected.keys(),q['city']+' full ID frame mismatch'
 delta=0
 ids=list(expected);xy=np.array([expected[i] for i in ids]);xx=(xy[:,0]-transform.c)%360+transform.c
 rr,cc=rasterio.transform.rowcol(transform,xx,xy[:,1]);rr,cc=np.asarray(rr),np.asarray(cc)
 values=np.column_stack([a[rr,cc] for a in arrays]);labels=[]
 for a,b,c in values:
  labels.append("unknown" if not(np.isfinite([a,b,c]).all() and a>0 and b>0 and c>0 and a<=b<=c) else "high" if a>30 else "medium" if b>20 else "low" if c>15 else "very_low")
 for j,ident in enumerate(ids):
  p=actual[ident];x,y=expected[ident];delta=max(delta,abs(x-p['x']),abs(y-p['y']));assert p['cell']==int(rr[j])*720+int(cc[j]) and p['class']==CLASSES.index(labels[j])
 assert delta<=1e-12
 checks.append({'city':q['city'],'source_fragments':[v['id'] for v in files],'original_points':len(ids),'all_IDs_match':True,'all_native_cells_and_composite_classes_match':True,'maximum_coordinate_difference_degrees':delta,'worker_receipt':q['receipt']})
 print(q['city'],len(ids),'original points match',flush=True)
(ROOT/'review/atlas/live-window-validation.json').write_text(json.dumps({'status':'passed','reference':'Independent DuckDB range/predicate reads, Shapely/GEOS unclipped point-on-surface and retained original CSIRO rasters','queries':checks,'scope':'Complete small viewport frames, not national recomputation or physical wildfire-risk validation.'},indent=2)+'\n')
