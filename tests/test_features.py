"""Verify multi-target hotspots, bird relationships and temporal evaluation."""
import contextlib
import csv
import io
import json
import math
import os
from pathlib import Path
import sqlite3
import pytest
from birdspotter import REQUIRED,build,recommend,recommend_multi
from build_knowledge import build_knowledge
from reference_knowledge import build_reference
from recommendations import BirdKnowledge
from evaluate import ranking_metrics
from app import handler


def toy_source(path):
    rows=[]
    def add(bird,event,date='2024-05-01',group='',loc='L1',state='US-MI',complete='1'):
        rows.append(dict(zip(REQUIRED,[bird,'Species '+bird,'X',state,'Test '+loc,loc,'44','-86',date,event,complete,group]),
                         COUNTY='Test',**{'COUNTY CODE':'US-MI-001'}))
    add('A','S1',group='G1');add('B','S2',group='G1');add('A','S2',group='G1')
    add('A','S3');add('C','S3');add('B','S4','2025-05-01');add('C','S4','2025-05-01')
    add('B','S5','2025-06-01',loc='L2',state='US-NY');add('D','S5','2025-06-01',loc='L2',state='US-NY')
    add('E','S6','2024-12-31',group='G2');add('F','S7','2025-01-01',group='G2')
    add('Ignored','S8',complete='0');add('OutOfScope','S9','2022-01-01')
    with Path(path).open('w',newline='') as f:
        writer=csv.DictWriter(f,delimiter='\t',fieldnames=REQUIRED+['COUNTY','COUNTY CODE'])
        writer.writeheader();writer.writerows(rows)


@pytest.fixture(scope='module')
def sample_databases(tmp_path_factory):
    root = tmp_path_factory.mktemp('features')
    source = root / 'toy.tsv'
    sites = root / 'sites.sqlite'
    knowledge = root / 'knowledge.sqlite'
    toy_source(source)
    with contextlib.redirect_stdout(io.StringIO()):
        build(source, sites, batch_size=1)
    meta = build_reference(source, knowledge)
    return source, sites, knowledge, meta, BirdKnowledge(knowledge)


class TestFeatures:
    @pytest.fixture(autouse=True)
    def paths(self, sample_databases):
        self.source, self.sites, self.knowledge, self.meta, self.model = sample_databases

    def test_multi_target_coverage_and_all_filter(self):
        a=recommend_multi(self.sites,['A','B'],minimum=1,algorithm='sort')
        b=recommend_multi(self.sites,['A','B'],minimum=1,algorithm='heap')
        assert a == b
        assert a[0]['locality_id'] == 'L1'
        assert a[0]['coverage'] == 2
        assert a[1]['coverage'] == 1
        assert recommend_multi(self.sites,['A','D'],minimum=1,require_all=True) == []
        assert all(0<=r['frequency']<=1 for r in a)
        assert len(recommend_multi(self.sites,['A','B'],minimum=1,require_all=True)) == 1

    def test_multi_single_and_alias_deduplication(self):
        single=recommend(self.sites,'A',minimum=1)
        multi=recommend_multi(self.sites,['A','Species A'],minimum=1)
        assert [(r['locality_id'],r['score']) for r in single] == [(r['locality_id'],r['score']) for r in multi]
        assert multi[0]['target_count'] == 1
        with pytest.raises(ValueError):
            recommend_multi(self.sites,[],minimum=1)
        with pytest.raises(ValueError):
            recommend_multi(self.sites,['Missing'])

    def test_hand_calculated_cooccurrence_and_exclusion(self):
        rows=self.model.new_birds(['A','B'],minimum=1,min_shared=1)
        assert [r['common'] for r in rows] == ['C','D']
        assert rows[0]['score'] == pytest.approx((1/3+1/4)/2, rel=0, abs=5e-08)
        assert rows[1]['score'] == pytest.approx((0+1/3)/2, rel=0, abs=5e-08)
        assert rows[0]['evidence'][0]['shared'] == 1

    def test_new_algorithms_filters_and_duplicate_seeds(self):
        for seeds in [['A'],['A','B'],['E'],['A','Species A']]:
            for state,month in [('',0),('MI',5),('NY',6)]:
                opts=dict(state=state,month=month,minimum=1,min_shared=1)
                assert self.model.new_birds(seeds,algorithm='scan',**opts) == self.model.new_birds(seeds,algorithm='adjacency',**opts)
        assert self.model.new_birds(['A','B'],state='NY',month=6,minimum=1,min_shared=1)[0]['common'] == 'D'
        assert self.model.new_birds(['A'],minimum=1,min_shared=2) == []

    def test_hand_calculated_distribution(self):
        rows=self.model.similar_birds('A',minimum=1)
        assert [r['common'] for r in rows] == ['C','B']
        assert rows[0]['score'] == 1.0
        assert rows[1]['score'] == pytest.approx((2/3)/math.sqrt((2/3)**2+1), rel=0, abs=5e-08)
        assert rows[0]['evidence'][0]['state'] == 'US-MI'
        assert rows[0]['evidence'][0]['month'] == 5

    def test_similar_algorithms_disjoint_bins_and_work(self):
        for bird in ['A','B','C','D','E','F']:
            assert self.model.similar_birds(bird,minimum=1,algorithm='scan') == self.model.similar_birds(bird,minimum=1,algorithm='inverted')
        full,stats_a=self.model.similar_scores('E',minimum=1,algorithm='scan')
        indexed,stats_b=self.model.similar_scores('E',minimum=1,algorithm='inverted')
        assert full == indexed
        assert stats_b['operations'] < stats_a['operations']
        assert [r['common'] for r in self.model.similar_birds('E',minimum=1)] == ['F']

    def test_temporal_boundary_never_leaks_into_train(self):
        assert self.meta['stats']['temporal_boundary_conflicts'] == 1
        train=BirdKnowledge(self.knowledge,'train');test=BirdKnowledge(self.knowledge,'test')
        assert 5 not in train.marginals
        assert 5 not in test.marginals
        assert 4 not in train.marginals
        assert 4 in test.marginals
        assert train.graph[1][2][0] == 1

    def test_invalid_queries_and_metrics(self):
        for function in [lambda:self.model.new_birds([]),lambda:self.model.new_birds(['Missing']),
                         lambda:self.model.new_birds(['A'],month=13),lambda:self.model.new_birds(['A'],min_shared=0),
                         lambda:self.model.similar_birds('Missing'),lambda:self.model.similar_birds('A',top=101),
                         lambda:self.model.similar_birds('A',algorithm='bad')]:
            with pytest.raises(ValueError):
                function()
        m=ranking_metrics([1,2,3],{2,4},k=3)
        assert m == dict(precision=1/3,recall=.5,hit_rate=1.0,mrr=.5)

    def test_all_http_routes_and_algorithm_comparisons(self):
        class Connection:
            def __init__(self,path):
                self.input=io.BytesIO(f'GET {path} HTTP/1.0\r\n\r\n'.encode());self.output=bytearray()
            def makefile(self,*args):return self.input
            def sendall(self,data):self.output.extend(data)
        cases=[('/api/distribution?bird=A&bird=B',200),
               ('/api/distribution?bird=A&bird=A',400),
               ('/api/distribution?bird=A',400),
               ('/api/recommend?bird=A&bird=B&minimum=1',200),
               ('/api/new?bird=A&bird=B&minimum=1&min_shared=1',200),
               ('/api/similar?bird=A&minimum=1',200),
               ('/api/similar?bird=A&bird=B',400),('/api/new?bird=Missing',400),
               ('/api/options',200),('/api/info',200),
               ('/api/compare?feature=hotspots&bird=A&bird=B&minimum=1',200),
               ('/api/compare?feature=new&bird=A&bird=B&minimum=1&min_shared=1',200),
               ('/api/compare?feature=similar&bird=A&minimum=1',200),
               ('/style.css',200),('/ui.js',200),('/missing',404)]
        for path,status in cases:
            connection=Connection(path);handler(self.sites,self.knowledge)(connection,('127.0.0.1',0),None)
            header,body=bytes(connection.output).split(b'\r\n\r\n',1)
            assert str(status).encode() in header
            if path == '/api/distribution?bird=A&bird=B':
                bins = json.loads(body)
                assert [(b['state'], b['month'], b['checklists'], b['first'], b['second'])
                        for b in bins] == [('US-MI', 5, 3, 2, 2), ('US-MI', 12, 1, 0, 0),
                                          ('US-NY', 6, 1, 0, 1)]
            if path.startswith('/api/compare') and status==200:
                assert json.loads(body)['identical']
            if path.startswith('/api/new?bird=A'):
                assert json.loads(body)[0]['common'] == 'C'
        connection=Connection('/api/new?bird=A')
        handler(self.sites)(connection,('127.0.0.1',0),None)
        assert b'503' in bytes(connection.output).split(b'\r\n\r\n')[0]

    @pytest.mark.skipif(not os.environ.get('BIRDSPOTTER_NATIVE'), reason='Optional native helper not selected')
    def test_native_knowledge_matches_independent_reference(self, tmp_path):
        output=tmp_path/'native_knowledge.sqlite'
        with contextlib.redirect_stdout(io.StringIO()):
            native=build_knowledge(self.source,output,binary=os.environ['BIRDSPOTTER_NATIVE'])
        for k in ['unique_complete_checklists','unique_detections','date_conflict_groups','temporal_boundary_conflicts',
                  'graph_edges','train_checklists','test_checklists']:
            assert native['stats'][k] == self.meta['stats'][k]
        a,b=sqlite3.connect(output),sqlite3.connect(self.knowledge)
        try:
            for table in ['birds','marginals','edges','bins','profiles']:
                columns=len(a.execute('PRAGMA table_info('+table+')').fetchall())
                sql='SELECT * FROM '+table+' ORDER BY '+','.join(str(i+1) for i in range(columns))
                left,right=a.execute(sql).fetchall(),b.execute(sql).fetchall()
                assert len(left) == len(right)
                for x,y in zip(left,right):
                    for p,q in zip(x,y):
                        if isinstance(p,float):
                            assert p == pytest.approx(q, rel=0, abs=5e-13)
                        else:
                            assert p == q
        finally:a.close();b.close()
