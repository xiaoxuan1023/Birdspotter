"""BirdSpotter feature 1. Python standard library only."""
import argparse
import csv
from contextlib import closing
import datetime as dt
import gzip
import heapq
from itertools import groupby
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
import time

REQUIRED = ['COMMON NAME', 'SCIENTIFIC NAME', 'OBSERVATION COUNT', 'STATE CODE',
            'LOCALITY', 'LOCALITY ID', 'LATITUDE', 'LONGITUDE', 'OBSERVATION DATE',
            'SAMPLING EVENT IDENTIFIER', 'ALL SPECIES REPORTED', 'GROUP IDENTIFIER']


def connect_read(path):
    con = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)
    con.row_factory = sqlite3.Row
    return con


def build(source, output, limit=None, batch_size=50000):
    """Disk-backed exact deduplication; bounded Python batches and SQLite cache.

    EOF validates the gzip CRC. A limited build is visibly marked as a sample.
    An existing output is never overwritten. Failed working files are retained.
    """
    source, output = Path(source), Path(output)
    if limit is not None and limit < 1:
        raise ValueError('limit must be positive')
    if batch_size < 1:
        raise ValueError('batch_size must be positive')
    output.parent.mkdir(parents=True, exist_ok=True)
    working = Path(str(output) + '.building')
    if output.exists() or working.exists():
        raise FileExistsError(f'Output or working file already exists: {output}')
    original = source.stat()
    started = time.time()
    con = sqlite3.connect(working)
    try:
        con.executescript('''
          PRAGMA journal_mode=DELETE;
          PRAGMA synchronous=NORMAL;
          PRAGMA cache_size=-65536;
          PRAGMA temp_store=FILE;
          CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
          CREATE TABLE birds(id INTEGER PRIMARY KEY, common TEXT NOT NULL,
            scientific TEXT NOT NULL UNIQUE);
          CREATE TABLE hotspots(id INTEGER PRIMARY KEY, locality_id TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL, state TEXT NOT NULL, latitude REAL, longitude REAL);
          CREATE TABLE events(id INTEGER PRIMARY KEY, hotspot INTEGER NOT NULL,
            event_key TEXT NOT NULL, date TEXT NOT NULL, month INTEGER NOT NULL, date_conflict INTEGER NOT NULL DEFAULT 0,
            UNIQUE(hotspot,event_key));
          CREATE TABLE detections(bird INTEGER NOT NULL, event INTEGER NOT NULL,
            PRIMARY KEY(bird,event)) WITHOUT ROWID;
        ''')
        # Small dimension caches grow with species/hotspots, never observations.
        birds, hotspots = {}, {}
        event_batch, rows = {}, []
        stats = dict(rows_read=0, complete_rows=0, incomplete_rows=0, out_of_scope=0)

        def flush():
            if not rows:
                return
            with con:
                for (hotspot, key), (date, month, conflict) in event_batch.items():
                    con.execute('INSERT OR IGNORE INTO events(hotspot,event_key,date,month) VALUES(?,?,?,?)',
                                (hotspot, key, date, month))
                    event_id, old_date = con.execute(
                        'SELECT id,date FROM events WHERE hotspot=? AND event_key=?',
                        (hotspot, key)).fetchone()
                    if old_date != date or conflict:
                        canonical = min(old_date, date)
                        con.execute('UPDATE events SET date=?,month=?,date_conflict=1 WHERE id=?',
                                    (canonical, int(canonical[5:7]), event_id))
                    event_batch[(hotspot, key)] = event_id
                con.executemany('INSERT OR IGNORE INTO detections VALUES(?,?)',
                                ((bird, event_batch[(hotspot, key)]) for bird, hotspot, key in rows))
            event_batch.clear()
            rows.clear()
            print(json.dumps(dict(stats, elapsed_seconds=round(time.time()-started))), flush=True)

        opener = gzip.open if source.suffix == '.gz' else open
        with opener(source, 'rt', encoding='utf-8-sig', newline='') as stream:
            reader = csv.DictReader(stream, delimiter='\t')
            missing = set(REQUIRED) - set(reader.fieldnames or [])
            if missing:
                raise ValueError(f'Missing columns: {sorted(missing)}')
            for row in reader:
                stats['rows_read'] += 1
                try:
                    date = dt.date.fromisoformat(row['OBSERVATION DATE'])
                    # Also accept raw EBD input, applying the original project scope.
                    scope = (2023 <= date.year <= 2025 and row['STATE CODE'].startswith('US-')
                             and row.get('COUNTRY CODE', 'US') == 'US'
                             and row.get('CATEGORY', 'species') == 'species'
                             and row.get('LOCALITY TYPE', 'H') == 'H'
                             and row.get('APPROVED', '1') == '1')
                    if not scope:
                        stats['out_of_scope'] += 1
                    elif row['ALL SPECIES REPORTED'] != '1':
                        if row['ALL SPECIES REPORTED'] != '0':
                            raise ValueError('ALL SPECIES REPORTED must be 0 or 1')
                        stats['incomplete_rows'] += 1
                    else:
                        common, scientific = row['COMMON NAME'].strip(), row['SCIENTIFIC NAME'].strip()
                        loc, event = row['LOCALITY ID'].strip(), row['SAMPLING EVENT IDENTIFIER'].strip()
                        group = (row['GROUP IDENTIFIER'] or '').strip()
                        if not all([common, scientific, loc, event, row['LOCALITY']]):
                            raise ValueError('Missing species, locality, or checklist identifier')
                        count = row['OBSERVATION COUNT'].strip()
                        if count != 'X' and (not count.isdigit() or int(count) < 1):
                            raise ValueError('Observation count must be positive or X')
                        lat, lon = float(row['LATITUDE']), float(row['LONGITUDE'])
                        if not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
                            raise ValueError('Invalid coordinates')
                        if scientific not in birds:
                            cur = con.execute('INSERT INTO birds(common,scientific) VALUES(?,?)', (common, scientific))
                            birds[scientific] = cur.lastrowid
                        if loc not in hotspots:
                            cur = con.execute('INSERT INTO hotspots(locality_id,name,state,latitude,longitude) VALUES(?,?,?,?,?)',
                                              (loc, row['LOCALITY'], row['STATE CODE'], lat, lon))
                            hotspots[loc] = cur.lastrowid
                        bid, hid = birds[scientific], hotspots[loc]
                        key = 'G:' + group if group else 'S:' + event
                        canonical, conflict = date.isoformat(), 0
                        if (hid, key) in event_batch:
                            previous, _, previous_conflict = event_batch[(hid, key)]
                            conflict = int(previous_conflict or previous != canonical)
                            canonical = min(previous, canonical)
                        event_batch[(hid, key)] = (canonical, int(canonical[5:7]), conflict)
                        rows.append((bid, hid, key))
                        stats['complete_rows'] += 1
                        if len(rows) >= batch_size:
                            flush()
                except (ValueError, TypeError, AttributeError) as exc:
                    raise ValueError(f'Invalid input at data row {stats["rows_read"]}: {exc}') from exc
                if limit is not None and stats['rows_read'] >= limit:
                    break
        flush()
        current = source.stat()
        if (original.st_size, original.st_mtime_ns) != (current.st_size, current.st_mtime_ns):
            raise ValueError('Source changed while being read')
        print('Building monthly and all-month aggregates...', flush=True)
        con.executescript('''
          CREATE INDEX events_hotspot_month ON events(hotspot,month);
          CREATE TABLE effort AS SELECT hotspot,month,COUNT(*) AS checklists
            FROM events GROUP BY hotspot,month;
          INSERT INTO effort SELECT hotspot,0,COUNT(*) FROM events GROUP BY hotspot;
          CREATE UNIQUE INDEX effort_lookup ON effort(hotspot,month);
          CREATE TABLE sightings AS SELECT d.bird,e.hotspot,e.month,COUNT(*) AS seen
            FROM detections d JOIN events e ON e.id=d.event GROUP BY d.bird,e.hotspot,e.month;
          INSERT INTO sightings SELECT bird,hotspot,0,SUM(seen) FROM sightings GROUP BY bird,hotspot;
          CREATE UNIQUE INDEX sightings_lookup ON sightings(bird,month,hotspot);
          CREATE INDEX birds_common ON birds(common COLLATE NOCASE);
        ''')
        stats.update(species=len(birds), hotspots=len(hotspots),
                     unique_complete_checklists=con.execute('SELECT COUNT(*) FROM events').fetchone()[0],
                     unique_detections=con.execute('SELECT COUNT(*) FROM detections').fetchone()[0],
                     date_conflict_groups=con.execute('SELECT COUNT(*) FROM events WHERE date_conflict=1').fetchone()[0])
        metadata = dict(status='ready', sample=limit is not None, limit=limit, stats=stats,
                        date_conflict_policy='Earliest observed date per hotspot/shared group; all detections in that group use this canonical month.',
                        source=str(source.resolve()), source_bytes=original.st_size,
                        gzip_verified=source.suffix == '.gz' and limit is None,
                        elapsed_seconds=round(time.time()-started),
                        scope='US public hotspots, 2023–2025, approved species records',
                        scope_columns_present=[c for c in ['CATEGORY','LOCALITY TYPE','APPROVED','COUNTRY CODE'] if c in reader.fieldnames],
                        denominator='Unique complete shared-checklist groups represented in the filtered source; excludes empty and filtered-out checklists.')
        con.executemany('INSERT INTO metadata VALUES(?,?)', ((k,json.dumps(v)) for k,v in metadata.items()))
        con.commit()
        if con.execute('SELECT COUNT(*) FROM sightings s JOIN effort e USING(hotspot,month) WHERE s.seen>e.checklists').fetchone()[0]:
            raise ValueError('Detection counts exceed denominator')
        # Reuse freed pages; avoid VACUUM's second full-size copy on large input.
        con.executescript('DROP TABLE detections; DROP TABLE events; ANALYZE;')
        con.close()
        os.rename(working, output)
        print(json.dumps(metadata, ensure_ascii=False, indent=2), flush=True)
        return metadata
    except BaseException:
        con.close()
        raise


def metadata(db):
    with closing(connect_read(db)) as con:
        return {r['key']: json.loads(r['value']) for r in con.execute('SELECT * FROM metadata')}


def search_birds(db, query):
    with closing(connect_read(db)) as con:
        # Literal substring search; %, _ and apostrophes have no special meaning.
        return [dict(r) for r in con.execute('''SELECT common,scientific FROM birds
          WHERE instr(lower(common),lower(?))>0 OR instr(lower(scientific),lower(?))>0
          ORDER BY common LIMIT 50''', (query,query))]


def rank_key(row):
    return (-row.get('coverage', 1), -row['score'], -row['seen'], row['locality_id'])


class _HeapItem:
    """Reverse ranking order: the worst retained candidate is at the root."""
    __slots__ = ('key', 'row')

    def __init__(self, row):
        self.key, self.row = rank_key(row), row

    def __lt__(self, other):
        return self.key > other.key


def select_top(candidates, top=10, algorithm='heap'):
    """Consume an iterable. Sort retains H rows; heap retains at most K."""
    if not 1 <= top <= 100:
        raise ValueError('top: 1–100')
    if algorithm == 'sort':
        return sorted(candidates, key=rank_key)[:top]
    if algorithm != 'heap':
        raise ValueError('algorithm must be sort or heap')
    heap = []
    for row in candidates:
        item = _HeapItem(row)
        if len(heap) < top:
            heapq.heappush(heap, item)
        elif item.key < heap[0].key:
            heapq.heapreplace(heap, item)
    return sorted((item.row for item in heap), key=rank_key)


def candidates(db, bird, month=0, state='', minimum=20):
    """Stream scored candidates from SQLite without retaining every hotspot."""
    if not 0 <= month <= 12 or minimum < 1:
        raise ValueError('month: 0–12; minimum: >=1')
    state = state.upper().strip()
    if state and not state.startswith('US-'):
        state = 'US-' + state
    with closing(connect_read(db)) as con:
        matches = con.execute('SELECT id FROM birds WHERE common=? COLLATE NOCASE OR scientific=? COLLATE NOCASE', (bird,bird)).fetchall()
        if not matches:
            raise ValueError('Bird not found. Search by common or scientific name first.')
        if len(matches) != 1:
            raise ValueError('Ambiguous common name; use the scientific name.')
        cursor = con.execute('''
          SELECT h.locality_id,h.name,h.state,h.latitude,h.longitude,s.seen,e.checklists,
            1.0*s.seen/e.checklists AS frequency FROM sightings s
          JOIN effort e ON e.hotspot=s.hotspot AND e.month=s.month
          JOIN hotspots h ON h.id=s.hotspot
          WHERE s.bird=? AND s.month=? AND e.checklists>=? AND (?='' OR h.state=?)
        ''', (matches[0]['id'],month,minimum,state,state))
        try:
            for record in cursor:
                r = dict(record)
                # Descriptive ranking, not calibrated future probability.
                p, n, z = r['frequency'], r['checklists'], 1.96
                r['score'] = (p+z*z/(2*n)-z*math.sqrt(p*(1-p)/n+z*z/(4*n*n)))/(1+z*z/n)
                r['ebird_url'] = 'https://ebird.org/hotspot/' + r['locality_id']
                yield r
        finally:
            cursor.close()


def recommend(db, bird, month=0, state='', minimum=20, top=10, algorithm='heap'):
    stream = candidates(db,bird,month,state,minimum)
    try:
        return select_top(stream,top,algorithm)
    finally:
        stream.close()


def multi_candidates(db, birds, month=0, state='', minimum=20, require_all=False):
    """Stream each hotspot's target coverage and average per-target Wilson score.

    SQLite orders target detections by hotspot; Python keeps at most one group
    (up to twenty species), then the Top-K selector keeps at most K hotspots.
    """
    if not 0 <= month <= 12 or minimum < 1:
        raise ValueError('month: 0–12; minimum: >=1')
    if isinstance(birds,str):birds=[birds]
    if not birds or len(birds)>20:raise ValueError('Choose 1–20 target species')
    state=state.strip().upper()
    if state and not state.startswith('US-'):state='US-'+state
    with closing(connect_read(db)) as con:
        targets={}
        for name in birds:
            rows=con.execute('SELECT * FROM birds WHERE common=? COLLATE NOCASE OR scientific=? COLLATE NOCASE',(name,name)).fetchall()
            if len(rows)!=1:raise ValueError('Unknown or ambiguous species: '+name)
            targets[rows[0]['id']]=dict(rows[0])
        ordered=sorted(targets.values(),key=lambda r:r['scientific'])
        marks=','.join('?' for _ in ordered)
        query=f'''SELECT s.bird,s.hotspot,s.seen,e.checklists,h.locality_id,h.name,h.state,h.latitude,h.longitude
          FROM sightings s JOIN effort e ON e.hotspot=s.hotspot AND e.month=s.month
          JOIN hotspots h ON h.id=s.hotspot WHERE s.bird IN ({marks}) AND s.month=? AND e.checklists>=?'''
        params=[r['id'] for r in ordered]+[month,minimum]
        if state:query+=' AND h.state=?';params.append(state)
        query+=' ORDER BY s.hotspot,s.bird'
        con.execute('PRAGMA temp_store=FILE')
        cursor=con.execute(query,params)
        try:
            for _,group in groupby(cursor,key=lambda r:r['hotspot']):
                rows=list(group);first=rows[0];observed={r['bird']:r['seen'] for r in rows}
                if require_all and len(observed)!=len(ordered):continue
                n=first['checklists'];details=[];scores=[]
                for target in ordered:
                    count=observed.get(target['id'],0);p=count/n;z=1.96
                    score=(p+z*z/(2*n)-z*math.sqrt(p*(1-p)/n+z*z/(4*n*n)))/(1+z*z/n) if count else 0.0
                    scores.append(score)
                    details.append(dict(common=target['common'],scientific=target['scientific'],seen=count,frequency=p))
                item={k:first[k] for k in ['locality_id','name','state','latitude','longitude','checklists']}
                item.update(seen=sum(observed.values()),frequency=sum(observed.values())/(n*len(ordered)),
                            score=math.fsum(scores)/len(ordered),coverage=len(observed),target_count=len(ordered),
                            bird_details=details,ebird_url='https://ebird.org/hotspot/'+first['locality_id'])
                yield item
        finally:cursor.close()


def recommend_multi(db,birds,month=0,state='',minimum=20,top=10,algorithm='heap',require_all=False):
    stream=multi_candidates(db,birds,month,state,minimum,require_all)
    try:return select_top(stream,top,algorithm)
    finally:stream.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('build'); p.add_argument('--input',required=True); p.add_argument('--db',required=True)
    p.add_argument('--limit', type=int); p.add_argument('--batch-size',type=int,default=50000)
    p = sub.add_parser('search'); p.add_argument('query'); p.add_argument('--db',required=True)
    p = sub.add_parser('recommend'); p.add_argument('bird',nargs='+'); p.add_argument('--db',required=True)
    p.add_argument('--month',type=int,default=0); p.add_argument('--state',default='')
    p.add_argument('--minimum',type=int,default=20); p.add_argument('--top',type=int,default=10)
    p.add_argument('--algorithm',choices=['sort','heap'],default='heap')
    p.add_argument('--require-all',action='store_true')
    p = sub.add_parser('info'); p.add_argument('--db',required=True)
    args = parser.parse_args()
    try:
        if args.command == 'build':
            build(args.input,args.db,args.limit,args.batch_size)
            return
        if args.command == 'search': result = search_birds(args.db,args.query)
        elif args.command == 'info': result = metadata(args.db)
        else:
            function=recommend if len(args.bird)==1 else recommend_multi
            target=args.bird[0] if len(args.bird)==1 else args.bird
            options={'require_all':args.require_all} if len(args.bird)>1 else {}
            result = dict(metadata=metadata(args.db), algorithm=args.algorithm,
                          results=function(args.db,target,args.month,args.state,args.minimum,args.top,args.algorithm,**options))
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (ValueError,OSError,sqlite3.Error) as exc:
        parser.exit(1, f'Error: {exc}\n')

if __name__ == '__main__':
    main()
