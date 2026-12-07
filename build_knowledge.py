"""Build exact co-occurrence graphs and state/month profiles from the reduced EBD."""
import argparse
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time
from birdspotter import connect_read, metadata


def build_knowledge(source, output, limit=0, binary=None, national_db=None):
    source,output=Path(source).resolve(),Path(output).resolve()
    output.parent.mkdir(parents=True,exist_ok=True)
    staging=Path(str(output)+'.building');shards=Path(str(output)+'.shards')
    if any(p.exists() for p in [output,staging,shards]):
        raise FileExistsError('Output or working files already exist')
    if limit<0:raise ValueError('limit must be nonnegative')
    if shutil.disk_usage(output.parent).free<20*1024**3:
        raise OSError('At least 20 GiB free disk required')
    original=source.stat();started=time.time()
    if binary is None:
        compiler=shutil.which('clang++') or shutil.which('g++')
        if not compiler:raise OSError('A C++17 compiler is required for the knowledge build')
        binary=output.parent/'birdspotter-native'
        subprocess.run([compiler,'-std=c++17','-O3',str(Path(__file__).with_name('aggregate_native.cpp')),
                        '-lsqlite3','-lz','-o',str(binary)],check=True)
    subprocess.run([str(binary),str(source),str(staging),str(shards),str(limit),'knowledge'],check=True)
    current=source.stat()
    if (current.st_size,current.st_mtime_ns)!=(original.st_size,original.st_mtime_ns):
        raise ValueError('Source changed while reading')
    stats=json.loads(Path(str(staging)+'.stats.json').read_text())
    native_elapsed=stats.pop('elapsed_seconds')
    con=sqlite3.connect(staging)
    con.execute('PRAGMA cache_size=-65536')
    try:
        validations={}
        validations['invalid_edges']=con.execute('''SELECT COUNT(*) FROM edges e
          JOIN marginals a ON a.split=e.split AND a.bird=e.a
          JOIN marginals b ON b.split=e.split AND b.bird=e.b
          WHERE e.a>=e.b OR e.shared<1 OR e.shared>MIN(a.checklists,b.checklists)
             OR ABS(e.weight-1.0*e.shared/(a.checklists+b.checklists-e.shared))>1e-12''').fetchone()[0]
        validations['invalid_profiles']=con.execute('''SELECT COUNT(*) FROM profiles p
          JOIN bins b ON b.split=p.split AND b.id=p.bin WHERE p.seen<1 OR p.seen>b.checklists
          OR ABS(p.frequency-1.0*p.seen/b.checklists)>1e-12''').fetchone()[0]
        validations['invalid_norms']=con.execute('''SELECT COUNT(*) FROM (SELECT split,bird,SUM(value*value) AS n
          FROM profiles GROUP BY split,bird HAVING ABS(n-1.0)>1e-10)''').fetchone()[0]
        validations['marginal_profile_mismatch']=con.execute('''SELECT COUNT(*) FROM marginals m
          LEFT JOIN (SELECT split,bird,SUM(seen) n FROM profiles GROUP BY split,bird) p
          ON p.split=m.split AND p.bird=m.bird WHERE p.n IS NULL OR p.n<>m.checklists''').fetchone()[0]
        for split,total in [('full',stats['unique_complete_checklists']),('train',stats['train_checklists']),('test',stats['test_checklists'])]:
            n=con.execute('SELECT COALESCE(SUM(checklists),0) FROM bins WHERE split=?',(split,)).fetchone()[0]
            validations[split+'_effort_mismatch']=int(n!=total)
        n=con.execute("SELECT COALESCE(SUM(checklists),0) FROM marginals WHERE split='full'").fetchone()[0]
        validations['detection_total_mismatch']=int(n!=stats['unique_detections'])
        validations['sqlite_quick_check']=con.execute('PRAGMA quick_check').fetchone()[0]
        if any(v for k,v in validations.items() if k!='sqlite_quick_check') or validations['sqlite_quick_check']!='ok':
            raise ValueError(f'Knowledge validation failed: {validations}')
        if national_db and not limit:
            national=metadata(national_db)
            for key in ['rows_read','complete_rows','incomplete_rows','species','hotspots',
                        'unique_complete_checklists','unique_detections','date_conflict_groups']:
                if stats[key]!=national['stats'][key]:raise ValueError('National source mismatch: '+key)
            other=connect_read(national_db)
            try:
                birds=[tuple(r) for r in other.execute('SELECT id,common,scientific FROM birds ORDER BY id')]
                if birds!=con.execute('SELECT * FROM birds ORDER BY id').fetchall():raise ValueError('Bird IDs do not match')
                counts=[tuple(r) for r in other.execute('SELECT bird,SUM(seen) FROM sightings WHERE month=0 GROUP BY bird ORDER BY bird')]
                if counts!=con.execute("SELECT bird,checklists FROM marginals WHERE split='full' ORDER BY bird").fetchall():
                    raise ValueError('National marginal counts do not match')
                validations['national_counts_match']=True
            finally:other.close()
        meta=dict(status='ready',schema_kind='bird_knowledge',schema_version=1,sample=bool(limit),
                  source=source.name,source_bytes=original.st_size,gzip_verified=not bool(limit),stats=stats,
                  splits={'full':'2023–2025','train':'2023–2024','test':'2025'},
                  temporal_rule='Groups crossing the 2024/2025 boundary are excluded from train and test, retained in full.',
                  date_conflict_policy='Earliest observed date per hotspot/checklist group.',
                  sampling='2025 groups with >=4 species and stable hash modulo 512 equal to zero; capped at 10000.',
                  graph_weight='Jaccard = shared/(marginal_a+marginal_b-shared)',
                  profile='State × month encounter frequency, L2 normalized for cosine similarity.',
                  native_elapsed_seconds=native_elapsed,elapsed_seconds=round(time.time()-started),validation=validations)
        con.executemany('INSERT INTO metadata VALUES(?,?)',((k,json.dumps(v,ensure_ascii=False)) for k,v in meta.items()))
        con.commit()
    finally:con.close()
    staging.rename(output);Path(str(staging)+'.stats.json').unlink()
    print(json.dumps(meta,ensure_ascii=False,indent=2),flush=True)
    return meta


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',required=True);p.add_argument('--db',required=True)
    p.add_argument('--national-db');p.add_argument('--limit',type=int,default=0);p.add_argument('--binary')
    a=p.parse_args();build_knowledge(a.input,a.db,a.limit,a.binary,a.national_db)
