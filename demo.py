"""Create a clearly labelled offline synthetic demo; no network/compiler needed."""
import argparse
import contextlib
import csv
import io
import json
from pathlib import Path
import sqlite3
from birdspotter import REQUIRED,build
from reference_knowledge import build_reference


def make_demo(directory='data'):
    root=Path(directory);root.mkdir(parents=True,exist_ok=True)
    source=root/'synthetic_demo.tsv';sites=root/'demo.sqlite';knowledge=root/'demo_knowledge.sqlite'
    if any(p.exists() for p in [source,sites,knowledge]):raise FileExistsError('Demo files exist; choose a new --directory')
    species=[('American Robin','Turdus migratorius'),('Northern Cardinal','Cardinalis cardinalis'),
             ('Blue Jay','Cyanocitta cristata'),('Bald Eagle','Haliaeetus leucocephalus'),
             ('Osprey','Pandion haliaetus'),('Snowy Owl','Bubo scandiacus')]
    rows=[]
    for location,state,month in [('LDEMO1','US-MI',5),('LDEMO2','US-MI',6),('LDEMO3','US-NY',5)]:
        for i in range(60):
            ids=[0,1]+([2] if i%3!=0 else [])
            if location=='LDEMO2':ids=[3,4]+([0] if i%3==0 else [])
            if i%15==0:ids.append(5)
            for bird in ids:
                common,scientific=species[bird]
                rows.append(dict(zip(REQUIRED,[common,scientific,'X',state,'Synthetic hotspot '+location,location,
                    '44','-86',f'{2024 if i<30 else 2025}-{month:02}-01',f'S{location[-1]}{i:03}', '1','']),
                    COUNTY='Synthetic',**{'COUNTY CODE':state+'-000'}))
    with source.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=REQUIRED+['COUNTY','COUNTY CODE'],delimiter='\t');w.writeheader();w.writerows(rows)
    with contextlib.redirect_stdout(io.StringIO()):build(source,sites)
    con=sqlite3.connect(sites)
    for key,value in [('sample',True),('synthetic',True)]:
        con.execute('INSERT OR REPLACE INTO metadata VALUES(?,?)',(key,json.dumps(value)))
    con.commit();con.close()
    build_reference(source,knowledge,synthetic=True)
    print(f'Synthetic demo ready. Run: python3 app.py --db {sites} --knowledge-db {knowledge}')
    return sites,knowledge


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--directory',default='data')
    make_demo(p.parse_args().directory)
