import contextlib
import csv
import gzip
import io
import json
import random
from pathlib import Path
import tempfile
import unittest
from birdspotter import REQUIRED, build, metadata, recommend, search_birds, select_top
from app import handler


class BirdSpotterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source, self.db = self.root/'birds.tsv.gz', self.root/'birds.sqlite'

    def tearDown(self):
        self.temp.cleanup()

    def row(self, bird='Eagle', loc='L1', event='S1', group='', date='2023-05-01', complete='1', count='X'):
        return dict(zip(REQUIRED,[bird,'Scientific '+bird,count,'US-MI','Place '+loc,loc,
                                  '44','-86',date,event,complete,group]))

    def write(self, rows):
        with gzip.open(self.source,'wt',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=REQUIRED,delimiter='\t')
            writer.writeheader();writer.writerows(rows)

    def build(self, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return build(self.source,self.db,batch_size=1,**kwargs)

    def test_shared_duplicate_cross_batch_and_complete_denominator(self):
        self.write([self.row(event='S1',group='G1'), self.row(event='S2',group='G1'),
                    self.row('Robin',event='S2',group='G1'),self.row('Robin',event='S3'),
                    self.row(event='S4',complete='0'), self.row(event='S5',date='2024-06-01')])
        m=self.build()
        r=recommend(self.db,'Eagle',minimum=1)[0]
        self.assertEqual((r['seen'],r['checklists']),(2,3))
        self.assertEqual(m['stats']['incomplete_rows'],1)
        self.assertEqual(recommend(self.db,'Eagle',month=5,minimum=1)[0]['frequency'],.5)
        self.assertEqual(recommend(self.db,'Eagle',month=6,minimum=1)[0]['frequency'],1)
        self.assertEqual(recommend(self.db,'Eagle',state='CA',minimum=1),[])
        self.assertEqual(recommend(self.db,'Eagle',minimum=4),[])
        self.assertTrue(metadata(self.db)['gzip_verified'])

    def test_sample_label_and_scope(self):
        self.write([self.row(date='2022-01-01'),self.row(),self.row(event='S2')])
        m=self.build(limit=2)
        self.assertTrue(m['sample']);self.assertFalse(m['gzip_verified'])
        self.assertEqual(m['stats']['rows_read'],2)
        self.assertEqual(m['stats']['out_of_scope'],1)

    def test_conflicting_shared_dates_use_earliest(self):
        self.write([self.row(event='S1',group='G1',date='2023-06-01'),
                    self.row('Robin',event='S2',group='G1',date='2023-05-31')])
        m=self.build()
        self.assertEqual(m['stats']['date_conflict_groups'],1)
        self.assertEqual(m['stats']['unique_complete_checklists'],1)
        self.assertEqual(recommend(self.db,'Eagle',month=6,minimum=1),[])
        self.assertEqual(recommend(self.db,'Eagle',month=5,minimum=1)[0]['seen'],1)

    def test_conflicting_shared_dates_within_batch(self):
        self.write([self.row(event='S1',group='G1',date='2023-06-01'),
                    self.row('Robin',event='S2',group='G1',date='2023-05-31')])
        with contextlib.redirect_stdout(io.StringIO()):
            m=build(self.source,self.db,batch_size=50)
        self.assertEqual(m['stats']['date_conflict_groups'],1)
        self.assertEqual(recommend(self.db,'Eagle',month=5,minimum=1)[0]['seen'],1)

    def test_lower_bound_prefers_supported_site(self):
        self.write([self.row(loc='L1')]+[self.row(loc='L2',event=f'S{i}') for i in range(20)])
        self.build()
        r=recommend(self.db,'Scientific Eagle',minimum=1)
        self.assertEqual(r[0]['locality_id'],'L2')
        self.assertEqual(search_birds(self.db,"' OR 1=1 --"),[])
        with self.assertRaises(ValueError):recommend(self.db,'Missing')
        with self.assertRaises(ValueError):recommend(self.db,'Eagle',month=13)
        with self.assertRaises(FileExistsError):self.build()

    def test_corrupt_gzip_never_publishes(self):
        self.write([self.row()])
        self.source.write_bytes(self.source.read_bytes()[:-5])
        with self.assertRaises((EOFError,OSError)):self.build()
        self.assertFalse(self.db.exists())

    def test_bad_input_never_publishes(self):
        self.write([self.row(count='-1')])
        with self.assertRaises(ValueError):self.build()
        self.assertFalse(self.db.exists())

    def test_browser_api(self):
        self.write([self.row()]);self.build()
        # Exercise real HTTP parsing and handlers without binding a port;
        # the execution environment disallows listening sockets.
        class Connection:
            def __init__(self,path):
                self.input=io.BytesIO(f'GET {path} HTTP/1.0\r\n\r\n'.encode())
                self.output=bytearray()
            def makefile(self,*args):return self.input
            def sendall(self,data):self.output.extend(data)
        for path in ['/', '/api/search?q=Eagle', '/api/info',
                     '/api/recommend?bird=Eagle&minimum=1',
                     '/api/recommend?bird=Eagle&minimum=1&algorithm=sort',
                     '/api/recommend?bird=Eagle&month=13', '/missing']:
            connection=Connection(path)
            handler(self.db)(connection,('127.0.0.1',0),None)
            header,body=bytes(connection.output).split(b'\r\n\r\n',1)
            if path=='/':self.assertIn(b'BirdSpotter',body)
            elif path.endswith('month=13'):self.assertIn(b'400',header)
            elif path=='/missing':self.assertIn(b'404',header)
            else:
                self.assertIn(b'200',header)
                result=json.loads(body)
                if path.startswith('/api/recommend'):self.assertEqual(result[0]['seen'],1)

    def test_top_k_ties_and_generator(self):
        rows=[dict(locality_id='L3',score=.5,seen=10),
              dict(locality_id='L2',score=.5,seen=20),
              dict(locality_id='L1',score=.5,seen=20),
              dict(locality_id='L4',score=.9,seen=1)]
        expected=['L4','L1','L2','L3']
        for k in [1,2,4,10]:
            for algorithm in ['sort','heap']:
                self.assertEqual([r['locality_id'] for r in select_top(iter(rows),k,algorithm)],expected[:k])
        self.assertEqual(select_top(iter([])),[])
        with self.assertRaises(ValueError):select_top(rows,0)
        with self.assertRaises(ValueError):select_top(rows,algorithm='missing')

    def test_randomized_heap_matches_sort(self):
        rng=random.Random(507)
        for n in [0,1,9,100,1000]:
            rows=[dict(locality_id=f'L{i}',score=rng.randrange(5)/5,seen=rng.randrange(5)) for i in range(n)]
            for k in [1,10,50,100]:
                for ordered in [rows,list(reversed(rows))]:
                    self.assertEqual(select_top(iter(ordered),k,'sort'),select_top(iter(ordered),k,'heap'))

    def test_query_algorithms_match(self):
        self.write([self.row(loc=f'L{i}',event=f'S{i}',date='2023-05-01') for i in range(30)])
        self.build()
        for month,state in [(0,''),(5,'MI'),(6,''),(0,'CA')]:
            self.assertEqual(recommend(self.db,'Eagle',month,state,1,10,'sort'),
                             recommend(self.db,'Eagle',month,state,1,10,'heap'))

if __name__ == '__main__':
    unittest.main()
