"""Local browser application, bound to loopback only."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
from urllib.parse import parse_qs, urlparse
from birdspotter import metadata, recommend, search_birds

HTML = '''<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>BirdSpotter · 观鸟热点推荐</title>
<style>
body{background:#f3f6f2;color:#243d32;font:16px system-ui;margin:0}main{max-width:1080px;margin:48px auto;padding:24px}
h1{font-size:40px;margin-bottom:8px}p{line-height:1.7}.muted{color:#5d6f66}section,article{background:white;border-radius:18px;padding:24px;margin:20px 0;box-shadow:0 4px 24px #243d3208}
.fields{display:flex;gap:16px;flex-wrap:wrap;align-items:end}label{display:grid;gap:8px}input,select,button{font:inherit;padding:11px;border:1px solid #cad5cc;border-radius:8px;max-width:100%;box-sizing:border-box}button{background:#285743;color:white;cursor:pointer}button:disabled{opacity:.5}.warning{background:#fff1ce;padding:16px;border-radius:10px}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:16px}article{margin:0}strong{font-size:28px}.tag{font-size:13px;color:#5d6f66}a{color:#276c50}.error{color:#ad2f2f}#bird{max-width:420px}
</style><main>
<div class="tag">SI 507 · 美国公共观鸟热点 · 2023–2025</div>
<h1>BirdSpotter</h1><p class="muted">选一只想看的鸟，寻找值得出发的地方。</p>
<p id="scope">正在读取数据状态…</p>
<section><form id="lookup"><div class="fields"><label>鸟类英文名或学名<input id="q" placeholder="例如 Bald Eagle" required></label><button>查找鸟类</button></div></form>
<form id="recommend"><div class="fields" style="margin-top:24px">
<label>目标鸟类<select id="bird" required><option value="">请先查找鸟类</option></select></label>
<label>月份<select id="month"><option value="0">全年</option></select></label>
<label>州缩写（留空为全美）<input id="state" placeholder="MI" maxlength="8" size="8"></label>
<label>最少完整清单<input id="minimum" type="number" min="1" value="20" style="width:120px" required></label>
<label>Top-K 算法<select id="algorithm"><option value="heap">最小堆</option><option value="sort">全部排序</option></select></label>
<button id="go">推荐热点</button></div></form></section>
<p id="message" role="status" aria-live="polite"></p><div id="results" class="cards"></div>
<section><b>推荐依据</b><p class="muted">按历史记录频率和样本量综合排序（Wilson 下界评分）。分子是记录到目标鸟的完整清单组数，分母是该热点在所选月份的完整清单组总数；同行共享清单合并为一组。使用 X 表示出现的记录也会计入。仅展示至少有一次目标鸟记录且达到样本量要求的热点。</p>
<p class="muted">频率描述这份筛选数据中的历史记录，并非未来看到鸟的概率。源文件不含空清单及被筛掉所有鸟类的清单，分母因此可能偏低；观测者水平、路线和观测时长也未被校正。全年结果会合并不同季节，出行建议优先选择月份。</p></section></main>
<script>
const el=id=>document.getElementById(id);
for(let i=1;i<=12;i++)el('month').add(new Option(i+'月',i));
async function api(path){const r=await fetch(path);const d=await r.json();if(!r.ok)throw Error(d.error);return d}
api('/api/info').then(m=>{el('scope').textContent=(m.sample?'样本演示：仅读取前 '+m.stats.rows_read.toLocaleString()+' 条原始记录，结果不代表全国完整排名。':'全国索引已就绪。')+' 当前包含 '+m.stats.species+' 种鸟、'+m.stats.hotspots.toLocaleString()+' 个热点。';if(m.sample)el('scope').className='warning'}).catch(e=>{el('scope').textContent=e.message});
el('lookup').onsubmit=async e=>{e.preventDefault();try{const birds=await api('/api/search?q='+encodeURIComponent(el('q').value));el('bird').replaceChildren();for(const b of birds)el('bird').add(new Option(b.common+' · '+b.scientific,b.scientific));el('message').textContent=birds.length?'选择鸟类后点击推荐热点。':'没有找到该鸟类，请尝试英文名或学名。'}catch(e){el('message').textContent=e.message}};
el('recommend').onsubmit=async e=>{e.preventDefault();el('go').disabled=true;el('results').replaceChildren();el('message').textContent='正在查询…';try{const p=new URLSearchParams({bird:el('bird').value,month:el('month').value,state:el('state').value,minimum:el('minimum').value,algorithm:el('algorithm').value});const rows=await api('/api/recommend?'+p);el('message').textContent=rows.length?'找到 '+rows.length+' 个推荐热点。':'没有符合条件的热点。可调整月份、州或最少清单数。';for(const [i,r] of rows.entries()){const card=document.createElement('article');function line(tag,text){const n=document.createElement(tag);n.textContent=text;card.append(n)}line('div','#'+(i+1)+' · '+r.state);line('h2',r.name);line('strong',(100*r.frequency).toFixed(1)+'%');line('p','历史记录频率 · '+r.seen.toLocaleString()+' / '+r.checklists.toLocaleString()+' 份完整清单组');line('p','排序评分：'+r.score.toFixed(3));const a=document.createElement('a');a.href=r.ebird_url;a.target='_blank';a.rel='noopener noreferrer';a.textContent='查看 eBird 热点 ↗';card.append(a);el('results').append(card)}}catch(e){el('message').textContent=e.message}finally{el('go').disabled=false}};
</script></html>'''


def handler(db):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlparse(self.path)
            params = parse_qs(url.query)
            def get(key, default=''):
                return params.get(key,[default])[0]
            try:
                if url.path == '/':
                    self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8')
                    self.end_headers(); self.wfile.write(HTML.encode()); return
                if url.path == '/api/info': result = metadata(db)
                elif url.path == '/api/search': result = search_birds(db,get('q'))
                elif url.path == '/api/recommend':
                    result = recommend(db,get('bird'),int(get('month','0')),get('state'),int(get('minimum','20')),algorithm=get('algorithm','heap'))
                else:
                    self.send_json(404,dict(error='Not found')); return
                self.send_json(200,result)
            except ValueError as exc:
                self.send_json(400,dict(error=str(exc)))
            except (OSError,sqlite3.Error):
                self.send_json(503,dict(error='索引尚未就绪。请先完成 build，并指定正确的 --db 文件。'))

        def send_json(self,code,data):
            body=json.dumps(data,ensure_ascii=False).encode()
            self.send_response(code); self.send_header('Content-Type','application/json; charset=utf-8')
            self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
    return Handler


if __name__ == '__main__':
    p=argparse.ArgumentParser(); p.add_argument('--db',default='data/us_birds.sqlite' if Path('data/us_birds.sqlite').exists() else 'data/demo.sqlite'); p.add_argument('--port',type=int,default=8501)
    args=p.parse_args(); metadata(args.db)
    print(f'BirdSpotter: http://127.0.0.1:{args.port}',flush=True)
    ThreadingHTTPServer(('127.0.0.1',args.port),handler(args.db)).serve_forever()
