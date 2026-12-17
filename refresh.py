"""US Desk • Python 3.9+, no external dependencies."""
import csv,json,re,html,time,webbrowser,sys,os
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.request import Request,urlopen
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
os.chdir(Path(__file__).resolve().parent)
tz=ZoneInfo("America/New_York")
now=datetime.now(tz)
def get(url):
    with urlopen(Request(url,headers={'User-Agent':'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36'}),timeout=12) as r:
        return r.read().decode()
def clean(x):
    return ' '.join(html.unescape(re.sub('<[^>]+>',' ',x or '')).split())
def check(b):
    assert len(b)>=21 and sorted(set(x[0] for x in b))==[x[0] for x in b]
    for date,o,h,l,c,v in b:
        assert 0<l<=min(o,c)<=max(o,c)<=h and v>=0,(date,o,h,l,c,v)
def alternate(s):
    rows=[]
    for row in re.findall(r'<tr\b[^>]*>(.*?)</tr>',get(s['url']+'history/'),re.S|re.I):
        cells=[clean(x) for x in re.findall(r'<td\b[^>]*>(.*?)</td>',row,re.I|re.S)]
        if len(cells)<7:continue
        try:
            dt=datetime.strptime(cells[0],'%b %d, %Y').date()
            if dt>now.date() or (dt==now.date() and now.hour<16):continue
            rows.append([dt.isoformat(),*[float(cells[i].replace(',','')) for i in (1,2,3,4)],int(cells[-1].replace(',',''))])
        except ValueError:continue
    b=sorted(rows)[-65:]
    check(b)
    if b[-1][0]<s['b'][-1][0]:raise ValueError('日期回退')
    return b
def update(pair):
    t,s=pair
    try:
        raw=get('https://query1.finance.yahoo.com/v8/finance/chart/'+t+'?range=3mo&interval=1d')
        obj=json.loads(raw)['chart']['result'][0]
        q=obj['indicators']['quote'][0]
        b=[]
        for i,stamp in enumerate(obj['timestamp']):
            day=datetime.fromtimestamp(stamp,tz).date()
            if day>now.date() or (day==now.date() and now.hour<16):continue
            vals=[q[k][i] for k in ('open','high','low','close','volume')]
            if None not in vals:b.append([day.isoformat(),*[round(v,4) for v in vals]])
        check(b)
        if b[-1][0]<s['b'][-1][0]:raise ValueError('行情日期回退')
        s.update(b=b,source='Yahoo Finance',stale=False)
        s.pop('cap',None)
    except Exception as e:
        try:
            b=alternate(s)
            s.update(b=b,source='Stock Analysis',stale=False)
            s.pop('cap',None)
        except Exception as err:
            print(t,'保留缓存',e,err,flush=True)
            s['stale']=True
            return
    if s['sector']!='ETF':
        try:
            m=re.search(r'Market Cap\s*\$?([0-9,.]+[TBM])\b',clean(get(s['url'])))
            if m:s['cap']=m[1]
        except Exception as e:print(t,'市值不可用',e)
    print(t,b[-1][0],flush=True)
    time.sleep(.5)
def news(t):
    out=[]
    try:
        provider='Yahoo'
        try:xml=get('https://feeds.finance.yahoo.com/rss/2.0/headline?s='+t+'&region=US&lang=en-US')
        except Exception:
            provider='Google News'
            xml=get('https://news.google.com/rss/search?q='+t+'+stock+when:7d&hl=en-US&gl=US&ceid=US:en')
        for x in ET.fromstring(xml).iter('item'):
            dt=parsedate_to_datetime(x.findtext('pubDate')).astimezone(tz)
            if now-timedelta(days=7)<=dt<=now and x.findtext('link','').startswith('https://'):
                out.append([t,clean(x.findtext('title')),clean(x.findtext('description'))[:260],x.findtext('link'),dt.strftime('%m-%d %H:%M')+' ET · '+provider])
    except Exception as e:print(t,'新闻不可用',e)
    return out[:6]
def refresh(d):
    d['date']=datetime.now().astimezone().isoformat(timespec='minutes')
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(update,d['stocks'].items()))
        d['news']=[x for group in pool.map(news,d['stocks']) for x in group]
    if not d['news'] and now.date().isoformat()<='2026-12-22':
        d['news']=json.loads(Path('snapshot.json').read_text())['news']
        for row in d['news']:row[4]='12-16 快照 · '+row[4]
    d['hot']=[]
    try:
        for x in json.loads(get('https://apewisdom.io/api/v1.0/filter/all-stocks/page/1'))['results']:
            a=int(x['mentions']);p=int(x['mentions_24h_ago'] or 0)
            d['hot'].append([x['ticker'],a,f'{a/p-1:+.0%}' if p else '—'])
    except Exception as e:print('讨论榜不可用',e)
    try:
        posts=json.loads(get('https://www.reddit.com/r/stocks/top.json?t=week&limit=12'))['data']['children']
        for post in reversed(posts):
            p=post['data']
            if 0<=now.timestamp()-p['created_utc']<=604800:
                d['news'].insert(0,['社区',p['title'],p['selftext'][:260],'https://www.reddit.com'+p['permalink'],'Reddit · '+str(p['num_comments'])+' 评论'])
    except Exception as e:print('社区正文不可用',e)
def build(d):
    import hashlib
    d['posts']=json.loads(Path('posts.json').read_text())
    d['version']=hashlib.sha256((json.dumps(d)+Path('template.html').read_text()).encode()).hexdigest()[:16]
    Path('public').mkdir(exist_ok=True)
    with open('prices.csv','w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['代码','美东日期','开','高','低','收','成交量','抓取时市值USD','来源','缓存'])
        for t,s in d['stocks'].items():
            check(s['b'])
            for row in s['b']:w.writerow([t,*row,s.get('cap','') if row==s['b'][-1] else '',s.get('source','Stock Analysis'),s.get('stale',False)])
    payload=json.dumps(d,ensure_ascii=False,allow_nan=False).replace('<','\\u003c')
    Path('index.tmp').write_text(Path('template.html').read_text().replace('__DATA__',payload))
    Path('index.tmp').replace('public/index.html')
    Path('public/version.json').write_text(json.dumps({'version':d['version']}))
if __name__=='__main__':
    cache=Path('cache.json')
    offline='--offline' in sys.argv
    d=json.loads(Path('snapshot.json' if offline or not cache.exists() else 'cache.json').read_text())
    if not offline:
        refresh(d)
        if all(s.get('stale') for s in d['stocks'].values()):
            sys.exit('未获取新行情，原看板未覆盖。请检查网络后重试。')
        Path('cache.tmp').write_text(json.dumps(d,ensure_ascii=False))
        Path('cache.tmp').replace(cache)
    build(d)
    print('生成完成',d['date'])
