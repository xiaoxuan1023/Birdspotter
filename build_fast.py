"""Optional native external-hash aggregation for the reduced 14-column TSV.gz.

Requires a C++17 compiler, zlib and SQLite development libraries. The web app,
queries, and standard streaming builder still need only Python's standard library.
"""
import argparse
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time


def build_fast(source, output, limit=0, binary=None):
    source,output=Path(source).resolve(),Path(output).resolve()
    output.parent.mkdir(parents=True,exist_ok=True)
    staging=Path(str(output)+'.building')
    shards=Path(str(output)+'.shards')
    if output.exists() or staging.exists() or shards.exists():
        raise FileExistsError('Output, staging database or shard directory already exists')
    original=source.stat()
    started=time.time()
    if shutil.disk_usage(output.parent).free < 20*1024**3:
        raise OSError('At least 20 GiB free disk required for this national build')
    if binary is None:
        binary=output.parent/'birdspotter-native'
        compiler=shutil.which('clang++') or shutil.which('g++')
        if not compiler:raise OSError('C++ compiler unavailable; use birdspotter.py build instead')
        subprocess.run([compiler,'-std=c++17','-O3',str(Path(__file__).with_name('aggregate_native.cpp')),
                        '-lsqlite3','-lz','-o',str(binary)],check=True)
    subprocess.run([str(binary),str(source),str(staging),str(shards),str(limit)],check=True)
    current=source.stat()
    if (original.st_size,original.st_mtime_ns)!=(current.st_size,current.st_mtime_ns):
        raise ValueError('Source changed while reading')
    stats=json.loads(Path(str(staging)+'.stats.json').read_text())
    native_seconds=stats.pop('elapsed_seconds')
    con=sqlite3.connect(staging)
    try:
        checks={
            'sightings_exceed_effort':'''SELECT COUNT(*) FROM sightings s JOIN effort e USING(hotspot,month) WHERE s.seen>e.checklists OR s.seen<1''',
            'missing_effort':'''SELECT COUNT(*) FROM sightings s LEFT JOIN effort e USING(hotspot,month) WHERE e.hotspot IS NULL''',
            'effort_month_sum':'''SELECT COUNT(*) FROM (SELECT hotspot,SUM(CASE WHEN month=0 THEN -checklists ELSE checklists END) AS delta FROM effort GROUP BY hotspot HAVING delta<>0)''',
            'sighting_month_sum':'''SELECT COUNT(*) FROM (SELECT bird,hotspot,SUM(CASE WHEN month=0 THEN -seen ELSE seen END) AS delta FROM sightings GROUP BY bird,hotspot HAVING delta<>0)''',
        }
        validation={key:con.execute(sql).fetchone()[0] for key,sql in checks.items()}
        validation['sqlite_quick_check']=con.execute('PRAGMA quick_check').fetchone()[0]
        if any(validation[k] for k in checks) or validation['sqlite_quick_check']!='ok':
            raise ValueError(f'Aggregate validation failed: {validation}')
        if con.execute('SELECT SUM(checklists) FROM effort WHERE month=0').fetchone()[0]!=stats['unique_complete_checklists']:
            raise ValueError('Checklist total mismatch')
        if con.execute('SELECT SUM(seen) FROM sightings WHERE month=0').fetchone()[0]!=stats['unique_detections']:
            raise ValueError('Detection total mismatch')
        meta=dict(status='ready',sample=bool(limit),limit=limit or None,stats=stats,
                  engine='external hash partition + per-partition sort/dedup + SQLite aggregates',
                  source=str(source),source_bytes=original.st_size,source_mtime_ns=original.st_mtime_ns,
                  gzip_verified=not bool(limit),scope_columns_present=[],
                  scope='US public hotspots, 2023–2025, approved species records; reduced upstream-filtered TSV',
                  date_conflict_policy='Earliest observed date per hotspot/shared group; all detections in that group use this canonical month.',
                  denominator='Unique complete shared-checklist groups represented in the filtered source; excludes empty and filtered-out checklists.',
                  native_elapsed_seconds=native_seconds,elapsed_seconds=round(time.time()-started),validation=validation)
        con.executemany('INSERT INTO metadata VALUES(?,?)',((k,json.dumps(v)) for k,v in meta.items()))
        con.commit()
    finally:
        con.close()
    staging.rename(output)
    Path(str(staging)+'.stats.json').unlink()
    print(json.dumps(meta,ensure_ascii=False,indent=2),flush=True)
    return meta


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',required=True);p.add_argument('--db',required=True)
    p.add_argument('--limit',type=int,default=0);p.add_argument('--binary')
    a=p.parse_args()
    if a.limit<0:p.error('limit must be >=0')
    build_fast(a.input,a.db,a.limit,a.binary)
