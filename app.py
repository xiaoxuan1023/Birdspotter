"""Local, read-only BirdSpotter web application for all three features."""
import argparse
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import statistics
import time
from urllib.parse import parse_qs,urlparse
from contextlib import closing
from birdspotter import connect_read,metadata,recommend,recommend_multi,search_birds
from recommendations import get_knowledge

WEB=Path(__file__).with_name('web')


def handler(db,knowledge_db=None):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url=urlparse(self.path);params=parse_qs(url.query)
            def get(key,default=''):return params.get(key,[default])[0]
            def names():
                values=params.get('bird',[])
                if not values or len(values)>20:raise ValueError('Choose 1–20 species.')
                return values
            def model():
                if not knowledge_db:raise OSError('Knowledge index unavailable')
                m=get_knowledge(knowledge_db);site=metadata(db)
                for key in ['species','unique_complete_checklists','rows_read']:
                    if m.metadata['stats'].get(key)!=site['stats'].get(key):
                        raise ValueError('Choose matching hotspot and knowledge databases.')
                return m
            def run(feature,algorithm):
                birds=names();top=int(get('top','10'))
                if feature=='hotspots':
                    minimum=int(get('minimum','20'));month=int(get('month','0'));state=get('state')
                    if len(birds)==1:return recommend(db,birds[0],month,state,minimum,top,algorithm)
                    return recommend_multi(db,birds,month,state,minimum,top,algorithm,get('require_all')=='1')
                if feature=='new':return model().new_birds(birds,get('state'),int(get('month','0')),
                    int(get('minimum','5')),int(get('min_shared','5')),top,algorithm)
                if feature=='similar':
                    if len(birds)!=1:raise ValueError('Choose one species to compare distributions.')
                    return model().similar_birds(birds[0],int(get('minimum','5')),top,algorithm)
                raise ValueError('Unknown feature')
            try:
                static={'/':('index.html','text/html'),'/style.css':('style.css','text/css'),'/ui.js':('ui.js','text/javascript')}
                if url.path in static:
                    filename,mime=static[url.path];body=(WEB/filename).read_bytes()
                    self.send_response(200);self.send_header('Content-Type',mime+'; charset=utf-8')
                    self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body);return
                if url.path=='/api/info':
                    result=metadata(db)
                    result['knowledge']=metadata(knowledge_db) if knowledge_db and Path(knowledge_db).is_file() else None
                elif url.path == '/api/search':
                    query = get('q').strip()
                    if query:
                        result = search_birds(db, query)
                    else:
                        with closing(connect_read(db)) as con:
                            result = [dict(row) for row in con.execute(
                                'SELECT common, scientific FROM birds ORDER BY common COLLATE NOCASE, scientific'
                            )]
                elif url.path == '/api/distribution':
                    birds = names()
                    if len(birds) != 2:
                        raise ValueError('Select two birds.')
                    knowledge = model()
                    first, second = (knowledge.resolve([name])[0] for name in birds)
                    if first == second:
                        raise ValueError('Select two different birds.')
                    # Keep every observed state/month, even if neither species was reported.
                    with closing(connect_read(knowledge_db)) as con:
                        result = [dict(row) for row in con.execute("""
                            SELECT b.state, b.month, b.checklists,
                                   COALESCE(a.seen, 0) AS first, COALESCE(c.seen, 0) AS second
                            FROM bins b
                            LEFT JOIN profiles a ON a.split=b.split AND a.bin=b.id AND a.bird=?
                            LEFT JOIN profiles c ON c.split=b.split AND c.bin=b.id AND c.bird=?
                            WHERE b.split='full' AND b.checklists > 0
                            ORDER BY b.state, b.month
                        """, (first, second))]
                elif url.path=='/api/options':
                    with closing(connect_read(db)) as con:result={'states':[r[0] for r in con.execute('SELECT DISTINCT state FROM hotspots ORDER BY state')]}
                elif url.path in ['/api/recommend','/api/new','/api/similar']:
                    feature={'/api/recommend':'hotspots','/api/new':'new','/api/similar':'similar'}[url.path]
                    result=run(feature,get('algorithm',{'hotspots':'heap','new':'adjacency','similar':'inverted'}[feature]))
                elif url.path=='/api/compare':
                    feature=get('feature');choices={'hotspots':['sort','heap'],'new':['scan','adjacency'],'similar':['scan','inverted']}
                    if feature not in choices:raise ValueError('Unknown feature')
                    outputs={};timings={}
                    for algorithm in choices[feature]:
                        outputs[algorithm]=run(feature,algorithm);measurements=[]
                        for _ in range(3):
                            start=time.perf_counter();run(feature,algorithm);measurements.append((time.perf_counter()-start)*1000)
                        timings[algorithm]=statistics.median(measurements)
                    result=dict(identical=outputs[choices[feature][0]]==outputs[choices[feature][1]],
                                timings_ms=timings,repetitions=3,result_count=len(outputs[choices[feature][0]]))
                else:self.send_json(404,dict(error='Not found'));return
                self.send_json(200,result)
            except ValueError as exc:self.send_json(400,dict(error=str(exc)))
            except (OSError,sqlite3.Error):self.send_json(503,dict(error='Data unavailable. Check the databases listed in the README.'))

        def send_json(self,code,data):
            body=json.dumps(data,ensure_ascii=False).encode()
            self.send_response(code);self.send_header('Content-Type','application/json; charset=utf-8')
            self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    return Handler


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',default='data/us_birds.sqlite' if Path('data/us_birds.sqlite').exists() else 'data/demo.sqlite')
    p.add_argument('--knowledge-db');p.add_argument('--port',type=int,default=8501);a=p.parse_args()
    if not Path(a.db).is_file():p.error('Database missing. Run python3 demo.py, or place the national data files in data/.')
    knowledge=a.knowledge_db or str(Path(a.db).with_name('demo_knowledge.sqlite' if Path(a.db).name=='demo.sqlite' else 'knowledge.sqlite'))
    metadata(a.db)
    try:server=ThreadingHTTPServer(('127.0.0.1',a.port),handler(a.db,knowledge))
    except OSError as exc:p.exit(1,f'Cannot start local server: {exc}\nRun from your own Terminal; use --port if the selected port is occupied.\n')
    print(f'BirdSpotter: http://127.0.0.1:{a.port}',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()


if __name__=='__main__':main()
