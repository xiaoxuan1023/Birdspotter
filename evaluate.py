"""Temporal offline diagnostics: train through 2024, test on 2025 only."""
from collections import defaultdict
from contextlib import closing
import argparse
import json
from pathlib import Path
import random
import statistics
from birdspotter import connect_read
from recommendations import get_knowledge


def ranking_metrics(predicted,relevant,k=10):
    relevant=set(relevant);predicted=predicted[:k]
    hits=set(predicted)&relevant
    rank=next((i+1 for i,bird in enumerate(predicted) if bird in relevant),None)
    return dict(precision=len(hits)/k,recall=len(hits)/len(relevant) if relevant else 0.0,
                hit_rate=float(bool(hits)),mrr=1/rank if rank else 0.0)


def run(db,output='evaluation',cases=1500,k=10,min_shared=5):
    if cases<0 or not 1<=k<=100 or min_shared<1:raise ValueError('Invalid evaluation options')
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    train=get_knowledge(db,'train');test=get_knowledge(db,'test')
    eligible={b for b,n in train.marginals.items() if n>=5}
    popular=sorted(eligible,key=lambda b:(-train.marginals[b],train.birds[b]['scientific']))
    with closing(connect_read(db)) as con:rows=[dict(r) for r in con.execute('SELECT * FROM evaluation_cases ORDER BY id')]
    rng=random.Random(507)
    if cases and len(rows)>cases:rows=rng.sample(rows,cases)
    totals=defaultdict(list);used=0;excluded_species=0;excluded_cases=0;examples=[]
    for row in rows:
        original=json.loads(row['birds']);available=[b for b in original if b in eligible]
        excluded_species+=len(original)-len(available)
        if len(available)<4:excluded_cases+=1;continue
        random.Random(int(row['token'])).shuffle(available)
        count=min(10,len(available)//2);observed=available[:count];hidden=set(available[count:])
        names=[train.birds[b]['scientific'] for b in observed]
        graph=[r['id'] for r in train.new_birds(names,minimum=5,min_shared=min_shared,top=k)]
        baseline=[b for b in popular if b not in observed][:k]
        candidates=sorted(eligible-set(observed))
        random_ids=random.Random(int(row['token'])^507).sample(candidates,min(k,len(candidates)))
        for label,prediction in [('cooccurrence_graph',graph),('global_popularity',baseline),('random',random_ids)]:
            totals[label].append(ranking_metrics(prediction,hidden,k))
        used+=1
        if len(examples)<3:
            examples.append(dict(observed=[train.birds[b]['common'] for b in observed],
                                 hidden=[train.birds[b]['common'] for b in sorted(hidden)],
                                 recommended=[train.birds[b]['common'] for b in graph]))
    graph_metrics={label:{name:statistics.mean(r[name] for r in values) for name in ['precision','recall','hit_rate','mrr']}
                   for label,values in totals.items()}
    common={b for b in train.vectors.keys()&test.vectors.keys() if train.marginals[b]>=5 and test.marginals[b]>=5}
    ordered=sorted(common,key=lambda b:(-train.marginals[b],train.birds[b]['scientific']))
    n=min(60,len(ordered));queries=[ordered[round(i*(len(ordered)-1)/max(1,n-1))] for i in range(n)]
    stability=[];random_stability=[]
    for bird in queries:
        name=train.birds[bird]['scientific'];a,_=train.similar_scores(name);b,_=test.similar_scores(name)
        def neighbors(scores):return sorted((x for x in scores if x in common),key=lambda x:(-scores[x],train.birds[x]['scientific']))[:k]
        left,right=neighbors(a),neighbors(b)
        stability.append(len(set(left)&set(right))/k)
        candidates=sorted(common-{bird});random_ids=random.Random(bird+507).sample(candidates,min(k,len(candidates)))
        random_stability.append(len(set(random_ids)&set(right))/k)
    report=dict(protocol=dict(train_years=[2023,2024],test_years=[2025],seed=507,k=k,min_shared=min_shared,
                              sampled_cases=len(rows),evaluated_cases=used,excluded_cases=excluded_cases,
                              excluded_cold_start_occurrences=excluded_species,
                              observed_rule='Shuffle known species; expose up to 10 (at most half); hide the rest.',
                              warm_start='Only species with >=5 training checklist groups are evaluated.',
                              leakage_control='Only train graph/profiles are used by the recommender. Date-conflict groups crossing the split are excluded.'),
                new_birds=graph_metrics,distribution_stability=dict(queries=len(queries),common_species=len(common),
                   mean_overlap_at_k=statistics.mean(stability) if stability else None,
                   random_overlap_at_k=statistics.mean(random_stability) if random_stability else None),
                examples=examples,limitations=[
                    'Hidden species from the same checklist are a proxy, not user satisfaction or future discovery.',
                    'The graph uses global co-occurrence; the experiment does not evaluate personalized travel preferences.',
                    'Cold-start species and checklists with too few known species are excluded.',
                    'Distribution overlap measures temporal stability, not biological similarity ground truth.',
                    'Hotspot rankings are historical summaries; future hotspot success was not evaluated here.'])
    (output/'temporal_evaluation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    lines=['# Temporal evaluation','',f'Train: 2023–2024. Test: 2025. K={k}. Random seed: 507.',
           '',f'Used {used} of {len(rows)} sampled held-out checklists; {excluded_cases} had fewer than four eligible species.',
           'Input species and hidden targets are drawn only from birds with at least five training records.',
           'Expose up to ten randomly selected birds, hiding the remaining known species. No 2025 graph edges train the model.',
           '', '| Recommender | Precision@K | Recall@K | Hit rate | MRR |', '|---|---:|---:|---:|---:|']
    for label,m in graph_metrics.items():lines.append(f"| {label} | {m['precision']:.4f} | {m['recall']:.4f} | {m['hit_rate']:.4f} | {m['mrr']:.4f} |")
    lines+=['','## Distribution stability','',f"Compared {len(queries)} species across {len(common)} eligible species shared by both years' profiles.",
            f"Mean train/test neighbor overlap@{k}: {report['distribution_stability']['mean_overlap_at_k']}.",
            f"Random-neighbor overlap@{k}: {report['distribution_stability']['random_overlap_at_k']}.",
            '', 'This is temporal stability, not a claim that the neighbors are biologically interchangeable.',
            '', '## Limits','']+['- '+s for s in report['limitations']]
    (output/'TEMPORAL_EVALUATION.md').write_text('\n'.join(lines)+'\n')
    print(json.dumps({k:report[k] for k in ['protocol','new_birds','distribution_stability']},indent=2),flush=True)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--db',required=True)
    p.add_argument('--output',default='evaluation');p.add_argument('--cases',type=int,default=1500)
    p.add_argument('--top',type=int,default=10);p.add_argument('--min-shared',type=int,default=5)
    a=p.parse_args();run(a.db,a.output,a.cases,a.top,a.min_shared)
