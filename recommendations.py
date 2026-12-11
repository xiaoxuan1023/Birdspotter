"""Features 2/3: exact graph-neighbor and distribution-profile recommendations."""
import argparse
from collections import defaultdict
from contextlib import closing
from functools import lru_cache
import json
import math
import sqlite3
from pathlib import Path
from birdspotter import connect_read, metadata


class BirdKnowledge:
    """Read-only model for one historical, training or test split.

    Species IDs identify the same bird across tables. Each graph edge appears
    in both adjacency lists with the same shared-group count and Jaccard weight.
    Its count is positive and cannot exceed either endpoint's detection count.
    Each nonempty profile has unit L2 norm and uses bins in the same split.
    The inverted index contains exactly the nonzero entries of those profiles.
    Query methods leave this shared snapshot untouched.
    """
    def __init__(self,db,split='full'):
        if split not in ['full','train','test']:raise ValueError('Invalid model split')
        self.db,self.split=str(db),split
        self.metadata=metadata(db)
        if self.metadata.get('schema_kind')!='bird_knowledge':raise ValueError('Not a BirdSpotter knowledge database')
        with closing(connect_read(db)) as con:
            self.birds={r['id']:dict(r) for r in con.execute('SELECT * FROM birds')}
            self.marginals={r['bird']:r['checklists'] for r in con.execute('SELECT * FROM marginals WHERE split=?',(split,))}
            self.graph={bird:{} for bird in self.marginals}
            for r in con.execute('SELECT a,b,shared,weight FROM edges WHERE split=?',(split,)):
                edge=(r['shared'],r['weight'])
                self.graph[r['a']][r['b']]=edge;self.graph[r['b']][r['a']]=edge
            self.bins={r['id']:dict(r) for r in con.execute('SELECT * FROM bins WHERE split=?',(split,))}
            self.vectors=defaultdict(dict)
            for r in con.execute('SELECT bird,bin,value FROM profiles WHERE split=? ORDER BY bird,bin',(split,)):
                self.vectors[r['bird']][r['bin']]=r['value']
        self.vectors=dict(self.vectors)
        self.inverted=defaultdict(list)
        for bird,vector in self.vectors.items():
            for feature,value in vector.items():self.inverted[feature].append((bird,value))
        self.names=defaultdict(set)
        for bird,r in self.birds.items():
            for name in [r['common'],r['scientific']]:self.names[name.casefold()].add(bird)

    def resolve(self,names):
        if isinstance(names,str):names=[names]
        if not names or len(names)>20:raise ValueError('Choose 1–20 species')
        ids=set()
        for name in names:
            matches=self.names.get(name.strip().casefold(),set())
            if len(matches)!=1:raise ValueError('Unknown or ambiguous species: '+name)
            bird=next(iter(matches))
            if bird not in self.marginals:raise ValueError('No records for this species in the selected model: '+name)
            ids.add(bird)
        return sorted(ids,key=lambda b:self.birds[b]['scientific'])

    def eligible(self,state='',month=0,minimum=5):
        if not 0<=month<=12 or minimum<1:raise ValueError('month: 0–12; minimum: >=1')
        state=state.strip().upper()
        if state and not state.startswith('US-'):state='US-'+state
        if not state and not month:return {b:n for b,n in self.marginals.items() if n>=minimum}
        sql='''SELECT p.bird,SUM(p.seen) AS n FROM profiles p JOIN bins b ON b.split=p.split AND b.id=p.bin
          WHERE p.split=?''';params=[self.split]
        if state:sql+=' AND b.state=?';params.append(state)
        if month:sql+=' AND b.month=?';params.append(month)
        sql+=' GROUP BY p.bird HAVING SUM(p.seen)>=?';params.append(minimum)
        with closing(connect_read(self.db)) as con:return {r['bird']:r['n'] for r in con.execute(sql,params)}

    def new_scores(self,seen,state='',month=0,minimum=5,min_shared=5,algorithm='adjacency'):
        if min_shared<1:raise ValueError('min_shared must be >=1')
        seeds=self.resolve(seen);eligible=self.eligible(state,month,minimum)
        for bird in seeds:eligible.pop(bird,None)
        operations=0;scores={}
        if algorithm=='scan':
            for bird in sorted(eligible):
                values=[]
                for seed in seeds:
                    operations+=1;edge=self.graph.get(seed,{}).get(bird)
                    if edge and edge[0]>=min_shared:values.append(edge[1])
                score=math.fsum(values)/len(seeds)
                if score>0:scores[bird]=score
        elif algorithm=='adjacency':
            values=defaultdict(list)
            for seed in seeds:
                for bird,edge in self.graph.get(seed,{}).items():
                    operations+=1
                    if bird in eligible and edge[0]>=min_shared:values[bird].append(edge[1])
            scores={bird:math.fsum(parts)/len(seeds) for bird,parts in values.items()}
        else:raise ValueError('algorithm must be scan or adjacency')
        return scores,dict(operations=operations,candidates_scored=len(scores),eligible=len(eligible),seeds=seeds)

    def new_birds(self,seen,state='',month=0,minimum=5,min_shared=5,top=10,algorithm='adjacency'):
        if not 1<=top<=100:raise ValueError('top: 1–100')
        scores,stats=self.new_scores(seen,state,month,minimum,min_shared,algorithm)
        ids=sorted(scores,key=lambda b:(-scores[b],self.birds[b]['scientific']))[:top]
        results=[]
        for bird in ids:
            evidence=[]
            for seed in stats['seeds']:
                edge=self.graph.get(seed,{}).get(bird)
                if edge and edge[0]>=min_shared:
                    evidence.append(dict(common=self.birds[seed]['common'],scientific=self.birds[seed]['scientific'],shared=edge[0],jaccard=edge[1]))
            evidence.sort(key=lambda r:(-r['jaccard'],r['scientific']))
            results.append(dict(self.birds[bird],score=scores[bird],checklists=self.marginals[bird],evidence=evidence))
        return results

    def similar_scores(self,bird,minimum=5,algorithm='inverted'):
        if minimum<1:raise ValueError('minimum must be >=1')
        target=self.resolve([bird])[0];query=self.vectors.get(target,{})
        eligible={b for b in self.vectors if b!=target and self.marginals.get(b,0)>=minimum}
        scores={};operations=0
        if algorithm=='scan':
            features=sorted(query)
            for candidate in sorted(eligible):
                operations+=len(features)
                score=math.fsum(query[f]*self.vectors[candidate].get(f,0.0) for f in features)
                if score>0:scores[candidate]=min(1.0,score)
        elif algorithm=='inverted':
            contributions=defaultdict(list)
            for feature in sorted(query):
                for candidate,value in self.inverted[feature]:
                    operations+=1
                    if candidate in eligible:contributions[candidate].append(query[feature]*value)
            scores={candidate:min(1.0,math.fsum(parts)) for candidate,parts in contributions.items()}
        else:raise ValueError('algorithm must be scan or inverted')
        return scores,dict(operations=operations,candidates_scored=len(scores),eligible=len(eligible),target=target)

    def similar_birds(self,bird,minimum=5,top=10,algorithm='inverted'):
        if not 1<=top<=100:raise ValueError('top: 1–100')
        scores,stats=self.similar_scores(bird,minimum,algorithm)
        target=stats['target'];query=self.vectors.get(target,{})
        ids=sorted(scores,key=lambda b:(-scores[b],self.birds[b]['scientific']))[:top]
        results=[]
        for candidate in ids:
            shared=[(f,query[f]*self.vectors[candidate][f]) for f in query.keys()&self.vectors[candidate].keys()]
            shared.sort(key=lambda x:(-x[1],self.bins[x[0]]['state'],self.bins[x[0]]['month']))
            evidence=[dict(state=self.bins[f]['state'],month=self.bins[f]['month'],contribution=value) for f,value in shared[:3]]
            results.append(dict(self.birds[candidate],score=scores[candidate],checklists=self.marginals[candidate],evidence=evidence))
        return results


@lru_cache(maxsize=3)
def _snapshot(path,split,mtime,size):
    return BirdKnowledge(path,split)


def get_knowledge(db,split='full'):
    path=Path(db).resolve();stat=path.stat()
    return _snapshot(str(path),split,stat.st_mtime_ns,stat.st_size)


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    n=sub.add_parser('new');n.add_argument('--seen',nargs='+',required=True);n.add_argument('--state',default='')
    n.add_argument('--month',type=int,default=0);n.add_argument('--min-shared',type=int,default=5)
    n.add_argument('--algorithm',choices=['scan','adjacency'],default='adjacency')
    s=sub.add_parser('similar');s.add_argument('bird');s.add_argument('--algorithm',choices=['scan','inverted'],default='inverted')
    for x in [n,s]:
        x.add_argument('--db',required=True);x.add_argument('--top',type=int,default=10)
        x.add_argument('--minimum',type=int,default=5)
    args=p.parse_args()
    try:
        model=get_knowledge(args.db)
        if args.command=='new':rows=model.new_birds(args.seen,args.state,args.month,args.minimum,args.min_shared,args.top,args.algorithm)
        else:rows=model.similar_birds(args.bird,args.minimum,args.top,args.algorithm)
        print(json.dumps(dict(algorithm=args.algorithm,results=rows),ensure_ascii=False,indent=2))
    except (ValueError,OSError,sqlite3.Error) as exc:p.exit(1,f'Error: {exc}\n')


if __name__=='__main__':main()
