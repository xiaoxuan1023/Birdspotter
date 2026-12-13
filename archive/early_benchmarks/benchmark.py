"""Reproducible Top-K comparison; real demo queries and labelled synthetic scaling."""
import argparse
import csv
import gc
import json
from pathlib import Path
import platform
import random
import statistics
import sys
import time
import tracemalloc
from birdspotter import candidates, connect_read, metadata, recommend, select_top


def measure(function, repeats):
    function()  # Warm-up. Time without allocation tracing.
    times = []
    for _ in range(repeats):
        gc.collect()
        start = time.perf_counter_ns()
        function()
        times.append((time.perf_counter_ns()-start)/1e6)
    gc.collect()
    tracemalloc.start()
    function()
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return dict(median_ms=statistics.median(times), min_ms=min(times),
                max_ms=max(times), python_peak_bytes=peak, runs_ms=times)


def run(db, output, repeats=7):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    con=connect_read(db)
    popular=con.execute('''SELECT b.common FROM sightings s JOIN birds b ON b.id=s.bird
      WHERE s.month=0 GROUP BY b.id ORDER BY COUNT(*) DESC,b.common LIMIT 3''').fetchall()
    con.close()
    records=[]
    database=metadata(db)
    real_source="real_sample" if database["sample"] else "real_national"

    def compare(label, data, k, source, query=None):
        # Both algorithms see the exact same candidate sequence and total order.
        assert select_top(iter(data),k,'sort') == select_top(iter(data),k,'heap')
        for algorithm in ['sort','heap']:
            result=dict(case=label,source=source,phase='top_k_only',candidates=len(data),
                        k=k,algorithm=algorithm,identical=True)
            result.update(measure(lambda:select_top(iter(data),k,algorithm),repeats))
            records.append(result)
        if query:
            assert recommend(db,algorithm='sort',top=k,**query)==recommend(db,algorithm='heap',top=k,**query)
            for algorithm in ['sort','heap']:
                result=dict(case=label,source=source,phase='query_score_top_k',candidates=len(data),
                            k=k,algorithm=algorithm,identical=True)
                result.update(measure(lambda:recommend(db,algorithm=algorithm,top=k,**query),repeats))
                records.append(result)

    cases=[dict(bird=r['common'],minimum=1) for r in popular]
    cases += [dict(bird='Bald Eagle',state='MI',minimum=1),
              dict(bird='Bald Eagle',month=5,minimum=1)]
    for i,query in enumerate(cases):
        data=list(candidates(db,**query))
        for k in [1,10,50]:
            compare('real_'+str(i+1)+':'+json.dumps(query),data,k,real_source,query)

    rng=random.Random(507)
    for n in [1000,10000,100000]:
        data=[dict(locality_id=f'L{i:07}',score=rng.randrange(1000)/1000,
                   seen=rng.randrange(1,1000)) for i in range(n)]
        rng.shuffle(data)
        for k in [1,10,50]:
            compare('synthetic_'+str(n),data,k,'synthetic')
    report=dict(environment=dict(python=sys.version,platform=platform.platform(),
                                 repeats=repeats,seed=507),database=database,records=records,
                notes=[('Real queries use the included partial sample, not the national index.' if database['sample'] else 'Real queries use the completed national index; only the five listed inputs were benchmarked.'),
                       'Synthetic rows test scaling only and are not bird observations.',
                       'top_k_only excludes prebuilt candidate list, SQL, and scoring.',
                       'query_score_top_k includes SQLite connection/query, scoring and selection, with warm OS cache.',
                       'python_peak_bytes is tracemalloc peak in a separate run, not process RSS or SQLite native memory.',
                       'Both algorithms get warm-ups, same candidates, score and deterministic tie-breaking.',
                       'Timing order is fixed sort then heap; very small timing differences are noisy.',
                       'Index construction is separate preprocessing; demo build metadata has coarse elapsed time only.'])
    (output/'benchmark.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    columns=['case','source','phase','candidates','k','algorithm','identical','median_ms','min_ms','max_ms','python_peak_bytes']
    with (output/'benchmark.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=columns,extrasaction='ignore');writer.writeheader();writer.writerows(records)
    lines=['# 第一项功能：全部排序与最小堆的对比','',
           '同一候选集合、同一 Wilson 评分、同一并列规则。所有实验的有序 Top-K 结果一致。',
           '', '## 合成候选规模实验（K=10）','',
           '| 候选热点数 | 排序中位耗时 ms | 堆中位耗时 ms | 排序额外 Python 峰值 KiB | 堆额外 Python 峰值 KiB |',
           '|---:|---:|---:|---:|---:|']
    for n in [1000,10000,100000]:
        pair=[r for r in records if r['source']=='synthetic' and r['candidates']==n and r['k']==10]
        a,b=pair
        lines.append(f"| {n:,} | {a['median_ms']:.3f} | {b['median_ms']:.3f} | {a['python_peak_bytes']/1024:.1f} | {b['python_peak_bytes']/1024:.1f} |")
    lines += ['', ('## 真实样本端到端查询（K=10）' if database['sample'] else '## 全国索引端到端查询（K=10）'),'',
              '| 查询 | 候选数 | 排序 ms | 堆 ms |', '|---|---:|---:|---:|']
    for i,query in enumerate(cases):
        pair=[r for r in records if r['phase']=='query_score_top_k' and r['k']==10 and r['case'].startswith('real_'+str(i+1)+':')]
        a,b=pair
        lines.append(f"| {json.dumps(query,ensure_ascii=False)} | {a['candidates']} | {a['median_ms']:.3f} | {b['median_ms']:.3f} |")
    lines += ['', '## 如何解释','',
              '- 全部排序：选择阶段 O(H log H)，额外内存 O(H)。',
              '- 堆：选择阶段 O(H log K + K log K)，额外内存 O(K)；候选从数据库逐条读取。',
              '- 堆顶保留当前最差候选，遇到更好候选才替换。最后对保留的 K 个做排序。',
              '- K 接近 H 或 H 很小时，Python 内置排序可能更快；应以实测结果为准。',
              ('- 这验证的是计算效率和结果一致性，不是推荐质量。当前未使用全国索引。' if database['sample'] else '- 这验证的是计算效率和结果一致性，不是推荐质量；全国查询实验仅覆盖上述五组输入。'),
              f'- {repeats} 次计时取中位数，计时阶段关闭内存追踪；内存另跑一次。原始重复值在 JSON 中。',
              '- 内存数字是额外 Python 分配，排除了预先建立的候选列表，不等于整个应用占用。',
              '- 真实查询含数据库读取和评分，合成实验只比较选择阶段。索引构建不计入查询耗时。',
              '', '完整配置、原始数据和环境见 benchmark.json；表格数据见 benchmark.csv。']
    (output/'ALGORITHM_COMPARISON.md').write_text('\n'.join(lines)+'\n')
    print('\n'.join(lines[:12]))
    print(f'{len(records)} measurements; all Top-K comparisons identical.')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--db',default='data/demo.sqlite')
    p.add_argument('--output',default='data/early_benchmark_results');p.add_argument('--repeats',type=int,default=7)
    args=p.parse_args()
    if args.repeats<1:p.error('repeats must be positive')
    run(args.db,args.output,args.repeats)
