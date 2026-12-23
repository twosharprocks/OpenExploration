"""Choose well-conditioned initial pairs at opposite ends of a photo window."""
import sqlite3
from .refine_evidence import require

def choose(database,views,windows,angles=(16,12,10)):
    """Run on a local scratch match database. Check geometry before requesting mapping."""
    import pycolmap as pc
    con=sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True)
    try:
        names={a:b for a,b in con.execute('SELECT image_id,name FROM images') if b in views}
        rows=[(a,b,n) for a,b,n in con.execute(
            'SELECT pair_id/2147483647,pair_id%2147483647,rows FROM two_view_geometries WHERE rows>=100 ORDER BY rows DESC,pair_id')
            if a in names and b in names]
    finally:con.close()
    db=pc.Database.open(database)
    try:
        cache=pc.DatabaseCache.create(db,pc.DatabaseCacheOptions(min_num_matches=15,image_names=set(names.values())))
    finally:db.close()
    engine=pc.IncrementalMapper(cache)
    rec=pc.Reconstruction()
    engine.begin_reconstruction(rec)
    result={}
    try:
        for key,(lo,hi) in windows.items():
            require(lo<=hi,'Invalid window')
            for angle in angles:
                opts=pc.IncrementalMapperOptions(init_min_tri_angle=float(angle))
                for a,b,n in rows:
                    pair=[names[a],names[b]]
                    if not all(lo<=views[k]['time']<=hi for k in pair):continue
                    if engine.estimate_initial_two_view_geometry(opts,a,b) is not None:
                        result[key]=dict(seed=pair,angle=angle,matches=n)
                        break
                if key in result:break
    finally:engine.end_reconstruction(True)
    return result
