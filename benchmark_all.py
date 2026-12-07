"""Reproducible correctness, latency, allocation and work comparisons for all features."""
import argparse
import csv
import json
from pathlib import Path
import platform
import time
from benchmark import measure
from birdspotter import recommend,recommend_multi
from recommendations import BirdKnowledge


def run(sites,knowledge,output='results_complete',repeats=5):
    if repeats<1:raise ValueError('repeats must be positive')
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    start=time.perf_counter();model=BirdKnowledge(knowledge);load_ms=(time.perf_counter()-start)*1000
    records=[]
    def compare(feature,label,algorithms,query,work=None):
        left=query(algorithms[0]);right=query(algorithms[1])
        if left!=right:raise AssertionError('Algorithm outputs differ: '+label)
        for algorithm in algorithms:
            result=dict(feature=feature,case=label,algorithm=algorithm,identical=True,result_count=len(left))
            result.update(measure(lambda:query(algorithm),repeats))
            if work:result.update(work(algorithm))
            records.append(result)
            print(json.dumps({k:result[k] for k in ['feature','case','algorithm','median_ms','identical']}),flush=True)
    compare('1_hotspots','American Robin / nationwide / all months',['sort','heap'],
            lambda a:recommend(sites,'American Robin',minimum=20,algorithm=a))
    compare('1_multi_hotspots','Bald Eagle + Osprey / MI / May',['sort','heap'],
            lambda a:recommend_multi(sites,['Bald Eagle','Osprey'],month=5,state='MI',algorithm=a))
    for seeds in [['American Robin','Northern Cardinal'],['Bald Eagle','Osprey'],['Snowy Owl']]:
        compare('2_new_birds',' + '.join(seeds),['scan','adjacency'],
                lambda a:model.new_birds(seeds,algorithm=a),
                lambda a:model.new_scores(seeds,algorithm=a)[1])
    for bird in ['American Robin','Bald Eagle','Snowy Owl']:
        compare('3_similar_birds',bird,['scan','inverted'],
                lambda a:model.similar_birds(bird,algorithm=a),
                lambda a:model.similar_scores(bird,algorithm=a)[1])
    report=dict(environment=dict(python=platform.python_version(),platform=platform.platform(),repeats=repeats),
                knowledge_load_ms=load_ms,metadata=model.metadata,records=records,
                methodology=['Warm each query before timing; run repeated timings without tracemalloc.',
                             'Measure Python allocation peak separately; not total RSS or native SQLite memory.',
                             'Both algorithms share the same immutable model and deterministic tie-breaking.',
                             'Fixed model/inverted-index construction and disk preprocessing are excluded from query timing.',
                             'First-feature cases include SQL/scoring/Top-K; graph/profile cases include scoring and explanations.',
                             'Algorithm order is fixed; small differences can be noise. Graph density and vector sparsity affect benefits.'])
    (output/'benchmark.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    columns=['feature','case','algorithm','identical','result_count','median_ms','min_ms','max_ms','python_peak_bytes','operations','eligible','candidates_scored']
    with (output/'benchmark.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=columns,extrasaction='ignore');writer.writeheader();writer.writerows(records)
    lines=['# All-feature algorithm comparison','',f'{repeats} timed repetitions per case after warm-up; memory measured separately.',
           'All paired algorithms returned identical ordered result dictionaries.',
           '', '| Feature / query | Algorithm | Median ms | Extra Python peak KiB | Work units |',
           '|---|---|---:|---:|---:|']
    for r in records:lines.append(f"| {r['feature']}: {r['case']} | {r['algorithm']} | {r['median_ms']:.3f} | {r['python_peak_bytes']/1024:.1f} | {r.get('operations','—')} |")
    lines+=['','## Complexity and interpretation','',
            '- Hotspots: full sort O(H log H) versus bounded heap O(H log K + K log K), with O(H) versus O(K) extra selection memory. Multi-target SQL also groups/sorts target detections before selection.',
            '- New birds: scan O(N × S) candidate/seed lookups versus adjacency O(sum of seed degrees) edge visits, followed by scoring and final sorting. Both use exactly the same weighted Jaccard graph.',
            '- Similar birds: scan O(N × Fq) feature checks versus inverted O(sum of query-feature posting lengths) visits, followed by exact dot products and sorting. Both use the same normalized profiles.',
            '- Work units are actual lookup/visit counts; memory figures exclude the shared graph/vector/index snapshot.',
            '- An index can be less helpful on dense data. Extra dictionaries/product lists can trade memory for fewer comparisons.',
            '- Timing improvement is not evidence of recommendation quality. The separate temporal report evaluates hidden-species retrieval and distribution stability.',
            '', '## Reproduce','',
            '```sh','python3 benchmark_all.py --sites-db data/us_birds.sqlite --knowledge-db data/knowledge.sqlite --repeats 5','```','']
    (output/'ALGORITHM_COMPARISON.md').write_text('\n'.join(lines))
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--sites-db',required=True)
    p.add_argument('--knowledge-db',required=True);p.add_argument('--output',default='results_complete')
    p.add_argument('--repeats',type=int,default=5);a=p.parse_args();run(a.sites_db,a.knowledge_db,a.output,a.repeats)
