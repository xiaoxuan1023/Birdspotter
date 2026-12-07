"""Small-input reference implementation for independent tests and offline demos.

This intentionally stops after 10,000 rows; use build_knowledge.py nationally.
"""
from collections import Counter
import csv
import datetime as dt
import gzip
import hashlib
import itertools
import json
import math
from pathlib import Path
import sqlite3


def build_reference(source,output,synthetic=False):
    source,output=Path(source),Path(output);working=Path(str(output)+'.building')
    if output.exists() or working.exists():raise FileExistsError('Reference output exists')
    birds={};hotspots={};events={};stats=dict(rows_read=0,complete_rows=0,incomplete_rows=0,out_of_scope=0)
    opener=gzip.open if source.suffix=='.gz' else open
    with opener(source,'rt',newline='',encoding='utf-8-sig') as f:
        for row in csv.DictReader(f,delimiter='\t'):
            stats['rows_read']+=1
            if stats['rows_read']>10000:raise ValueError('Reference builder supports at most 10,000 rows')
            date=dt.date.fromisoformat(row['OBSERVATION DATE'])
            if not 2023<=date.year<=2025 or not row['STATE CODE'].startswith('US-'):
                stats['out_of_scope']+=1;continue
            if row['ALL SPECIES REPORTED']=='0':stats['incomplete_rows']+=1;continue
            if row['ALL SPECIES REPORTED']!='1':raise ValueError('Invalid complete flag')
            count=row['OBSERVATION COUNT']
            if count!='X' and (not count.isdigit() or int(count)<1):raise ValueError('Invalid count')
            sci=row['SCIENTIFIC NAME'];birds.setdefault(sci,dict(id=len(birds)+1,common=row['COMMON NAME'],scientific=sci))
            location=row['LOCALITY ID'];hotspots.setdefault(location,row['STATE CODE'])
            group=(row.get('GROUP IDENTIFIER') or '').strip()
            key=(location,'G:'+group if group else 'S:'+row['SAMPLING EVENT IDENTIFIER'])
            event=events.setdefault(key,dict(birds=set(),dates=set(),state=hotspots[location],token=repr(key)))
            event['birds'].add(birds[sci]['id']);event['dates'].add(date);stats['complete_rows']+=1
    marginal=Counter();pairs=Counter();effort=Counter();profiles=Counter();split_events=Counter();evaluation=[]
    conflicts=boundary=0
    for event in events.values():
        first,last=min(event['dates']),max(event['dates']);conflicts+=first!=last
        crosses=(first.year<2025)!=(last.year<2025);boundary+=crosses
        splits=['full']+([] if crosses else ['train' if first.year<2025 else 'test'])
        ids=sorted(event['birds'])
        for split in splits:
            split_events[split]+=1;effort[split,event['state'],first.month]+=1
            for bird in ids:marginal[split,bird]+=1;profiles[split,bird,event['state'],first.month]+=1
            if split in ['full','train']:
                for a,b in itertools.combinations(ids,2):pairs[split,a,b]+=1
        if 'test' in splits and len(ids)>=4:
            token=str(int.from_bytes(hashlib.sha256(event['token'].encode()).digest()[:8],'big'))
            evaluation.append((event['state'],first.month,token,json.dumps(ids)))
    stats.update(species=len(birds),hotspots=len(hotspots),unique_complete_checklists=len(events),
                 unique_detections=sum(len(e['birds']) for e in events.values()),date_conflict_groups=conflicts,
                 temporal_boundary_conflicts=boundary,train_checklists=split_events['train'],test_checklists=split_events['test'],
                 graph_edges=sum(split=='full' for split,a,b in pairs),profile_dimensions=len(set(hotspots.values()))*12,
                 evaluation_cases=len(evaluation))
    states={state:i for i,state in enumerate(sorted(set(hotspots.values())))}
    feature=lambda state,month:states[state]*12+month
    output.parent.mkdir(parents=True,exist_ok=True);con=sqlite3.connect(working)
    try:
        con.executescript('''CREATE TABLE birds(id INTEGER PRIMARY KEY,common TEXT,scientific TEXT UNIQUE);
          CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT);
          CREATE TABLE marginals(split TEXT,bird INTEGER,checklists INTEGER,PRIMARY KEY(split,bird));
          CREATE TABLE edges(split TEXT,a INTEGER,b INTEGER,shared INTEGER,weight REAL,PRIMARY KEY(split,a,b));
          CREATE TABLE bins(split TEXT,id INTEGER,state TEXT,month INTEGER,checklists INTEGER,PRIMARY KEY(split,id));
          CREATE TABLE profiles(split TEXT,bird INTEGER,bin INTEGER,seen INTEGER,frequency REAL,value REAL,PRIMARY KEY(split,bird,bin));
          CREATE TABLE evaluation_cases(id INTEGER PRIMARY KEY,state TEXT,month INTEGER,token TEXT,birds TEXT);''')
        con.executemany('INSERT INTO birds VALUES(:id,:common,:scientific)',birds.values())
        con.executemany('INSERT INTO marginals VALUES(?,?,?)',((split,bird,n) for (split,bird),n in marginal.items()))
        con.executemany('INSERT INTO edges VALUES(?,?,?,?,?)',((split,a,b,n,n/(marginal[split,a]+marginal[split,b]-n)) for (split,a,b),n in pairs.items()))
        con.executemany('INSERT INTO bins VALUES(?,?,?,?,?)',((split,feature(state,month),state,month,n) for (split,state,month),n in effort.items()))
        values={};norms={}
        for (split,bird,state,month),n in profiles.items():values[split,bird,state,month]=n/effort[split,state,month]
        for split,bird in marginal:
            norms[split,bird]=math.sqrt(math.fsum(v*v for (s,b,_,_),v in values.items() if s==split and b==bird))
        con.executemany('INSERT INTO profiles VALUES(?,?,?,?,?,?)',
            ((split,bird,feature(state,month),profiles[split,bird,state,month],v,v/norms[split,bird]) for (split,bird,state,month),v in values.items()))
        con.executemany('INSERT INTO evaluation_cases(state,month,token,birds) VALUES(?,?,?,?)',evaluation)
        meta=dict(status='ready',schema_kind='bird_knowledge',schema_version=1,sample=True,synthetic=synthetic,
                  source=source.name,stats=stats,sampling='All eligible small-input 2025 groups; not the national hash sample.')
        con.executemany('INSERT INTO metadata VALUES(?,?)',((k,json.dumps(v)) for k,v in meta.items()));con.commit()
    finally:con.close()
    working.rename(output)
    return meta
