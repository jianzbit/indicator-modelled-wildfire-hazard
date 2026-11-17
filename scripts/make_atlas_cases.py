"""Create GEOS references for the browser's full-geometry point engine."""
import base64,json
from pathlib import Path
import numpy as np,pyarrow.parquet as pq,shapely
from shapely.geometry import Polygon,MultiPolygon,Point
from run_singapore import sample
ROOT=Path(__file__).resolve().parents[1]
D=ROOT/'data/atlas-wildfire-site'
sg=pq.read_table(ROOT/'results/singapore_points.parquet',columns=['id'])
selected={sg['id'][int(i)].as_py() for i in np.linspace(0,len(sg)-1,5000,dtype=int)}
cases=[]
def add(raw):
 g=shapely.from_wkb(raw)
 good=g.is_valid and not g.is_empty and g.geom_type in ['Polygon','MultiPolygon'] and g.bounds[2]-g.bounds[0]<=180
 p=g.representative_point() if good else None
 if p is not None and not(-180<=p.x<=180 and -90<=p.y<=90):p=None
 if p is not None:
  _,_,_,r,c=sample([p.x],[p.y],[ROOT/f'data/source/csiro_wf_max_fwi_rp{rp}.tif' for rp in [2,10,30]])
  cell=int(r[0])*720+int(c[0]) if 0<=r[0]<267 and 0<=c[0]<720 else -1
 else:cell=None
 cases.append({'wkb':base64.b64encode(raw).decode(),'point':[p.x,p.y] if p else None,'cell':cell})
source=pq.ParquetFile(ROOT/'data/source/singapore-region-buildings.parquet')
for batch in source.iter_batches(columns=['id','geometry'],batch_size=16384):
 for ident,raw in zip(batch['id'].to_pylist(),batch['geometry'].to_pylist()):
  if ident in selected:add(raw)
for g in [Polygon([(0,0),(1,0),(1,1),(0,1)]),Polygon([(0,0),(3,0),(3,1),(1,1),(1,2),(3,2),(3,3),(0,3)]),Polygon([(0,0),(4,0),(4,4),(0,4)],holes=[[(1,1),(1,3),(3,3),(3,1)]]),MultiPolygon([Polygon([(0,0),(2,0),(2,1),(0,1)]),Polygon([(5,0),(6,0),(6,10),(5,10)])]),Polygon([(0,0),(1,1),(0,1),(1,0)]),Point(1,2),Polygon([(179.8,1),(179.9,1),(179.9,2),(179.8,2)]),Polygon([(-179.9,1),(-179.8,1),(-179.8,2),(-179.9,2)]),Polygon([(179,0),(-179,0),(-179,1),(179,1)]),Polygon([(0,91),(1,91),(1,92),(0,92)])]:add(g.wkb)
points=[]
for x,y in [(179.9,1),(-180,1),(180,1),(179.6875,0),(-180.3125,0),(-179.8125,0),(0,75.25),(0,-58.25),(0,76),(0,-59)]:
 _,_,_,r,c=sample([x],[y],[ROOT/f'data/source/csiro_wf_max_fwi_rp{rp}.tif' for rp in [2,10,30]])
 cell=int(r[0])*720+int(c[0]) if 0<=r[0]<267 and 0<=c[0]<720 else -1
 points.append({'x':x,'y':y,'cell':cell})
(D/'engine-cases.json').write_text(json.dumps({'cases':cases,'grid_cases':points},separators=(',',':')))
print('GEOS references:',len(cases),'geometry cases and',len(points),'offset-grid/seam cases')
