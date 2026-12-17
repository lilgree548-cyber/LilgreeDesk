"""A Desk • Python 3.9+, no external dependencies."""
import csv,json,re,html,time,webbrowser,sys,os
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.request import Request,urlopen
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
os.chdir(Path(__file__).resolve().parent)
tz=ZoneInfo("Asia/Shanghai")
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
            if dt>now.date() or (dt==now.date() and now.hour<15):continue
            rows.append([dt.isoformat(),*[float(cells[i].replace(',','')) for i in (1,2,3,4)],int(cells[-1].replace(',',''))])
        except ValueError:continue
    b=sorted(rows)[-65:]
    check(b)
    if b[-1][0]<s['b'][-1][0]:raise ValueError('日期回退')
    return b
def update(pair):
    t,s=pair
    symbol=('sh' if t[0] in '65' else 'sz')+t
    try:
        raw=json.loads(get('https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param='+symbol+',day,,,65,qfq'))['data'][symbol]
        b=[]
        for row in raw.get('qfqday') or raw['day']:
            date,o,c,h,l,v=row[:6]
            if date<now.date().isoformat() or date==now.date().isoformat() and now.hour>=15:
                b.append([date,float(o),float(h),float(l),float(c),round(float(v)*100)])
        check(b)
        if b[-1][0]<s['b'][-1][0]:raise ValueError('日期回退')
        s.update(b=b,source='腾讯证券',link='https://gu.qq.com/'+symbol,stale=False)
        return cap(t,s)
    except Exception as e:print(t,'腾讯备用切换',e)
    ticker=t+('.SS' if symbol.startswith('sh') else '.SZ')
    try:
        raw=get('https://query1.finance.yahoo.com/v8/finance/chart/'+ticker+'?range=3mo&interval=1d')
        obj=json.loads(raw)['chart']['result'][0]
        q=obj['indicators']['quote'][0]
        b=[]
        for i,stamp in enumerate(obj['timestamp']):
            day=datetime.fromtimestamp(stamp,tz).date()
            if day>now.date() or (day==now.date() and now.hour<15):continue
            vals=[q[k][i] for k in ('open','high','low','close','volume')]
            if None not in vals:b.append([day.isoformat(),*[round(v,4) for v in vals]])
        check(b)
        if b[-1][0]<s['b'][-1][0]:raise ValueError('行情日期回退')
        s.update(b=b,source='Yahoo Finance',link='https://finance.yahoo.com/quote/'+ticker+'/history/',stale=False)
        s.pop('cap',None)
    except Exception as e:
        try:
            b=alternate(s)
            s.pop('link',None)
            s.update(b=b,source='Stock Analysis',stale=False)
            s.pop('cap',None)
        except Exception as err:
            print(t,'保留缓存',e,err,flush=True)
            s['stale']=True
            return
    cap(t,s)
def cap(t,s):
    s.pop('cap',None)
    if s['sector']!='ETF':
        try:
            m=re.search(r'Market Cap\s*\$?([0-9,.]+[TBM])\b',clean(get(s['url'])))
            if m:s['cap']=m[1]
        except Exception as e:print(t,'市值不可用',e)
    print(t,s.get('source','Stock Analysis'),s['b'][-1][0],flush=True)
    time.sleep(.5)
from urllib.parse import quote
def news(pair):
    t,s=pair
    out=[]
    try:
        xml=get('https://news.google.com/rss/search?q='+quote(s['name']+' 股票')+'+when:7d&hl=zh-CN&gl=CN&ceid=CN:zh-Hans')
        for x in ET.fromstring(xml).iter('item'):
            dt=parsedate_to_datetime(x.findtext('pubDate')).astimezone(tz)
            if now-timedelta(days=7)<=dt<=now and x.findtext('link','').startswith('https://'):
                out.append([t,clean(x.findtext('title')),clean(x.findtext('description'))[:260],x.findtext('link'),dt.strftime('%m-%d %H:%M')+' · 财经新闻'])
    except Exception as e:print(t,'新闻不可用',e)
    return out[:6]
def forum(t):
    try:
        raw=get('https://guba.eastmoney.com/list,'+t+'.html')
        posts=json.JSONDecoder().raw_decode(re.split(r'var\s+article_list\s*=\s*',raw)[1])[0]['re']
        rows=[p for p in posts if str(p.get('post_id','')).isdigit() and str(p.get('post_publish_time',''))[:10]>=(now.date()-timedelta(days=6)).isoformat()]
        if not rows:return
        top=max(rows,key=lambda p:int(p['post_click_count']))
        return [t,sum(int(p['post_click_count']) for p in rows),sum(int(p['post_comment_count']) for p in rows)],[t,clean(top['post_title']),str(top['post_click_count'])+' 阅读 · '+str(top['post_comment_count'])+' 评论','https://guba.eastmoney.com/news,'+t+','+str(top['post_id'])+'.html',str(top['post_publish_time'])[:16]+' · 股吧']
    except Exception as e:print(t,'股吧不可用',e)
def refresh(d):
    d['date']=now.isoformat(timespec='minutes')
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(update,d['stocks'].items()))
        d['news']=[x for group in pool.map(news,d['stocks'].items()) for x in group]
        items=sorted(filter(None,pool.map(forum,[t for t,s in d['stocks'].items() if s['sector']!='ETF'])),key=lambda x:-x[0][1])
        d['hot']=[x[0] for x in items]
        d['news']=[x[1] for x in items]+d['news']
        print('新闻及讨论',len(d['news']),'股吧',len(items))
def build(d):
    import hashlib
    d['posts']=json.loads(Path('posts.json').read_text())
    d['version']=hashlib.sha256((json.dumps(d)+Path('template.html').read_text()).encode()).hexdigest()[:16]
    Path('public').mkdir(exist_ok=True)
    with open('prices.csv','w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['代码','美东日期','开','高','低','收','成交量','抓取时市值CNY','来源','缓存'])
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
            print('::warning::本次行情全部使用缓存')
        Path('cache.tmp').write_text(json.dumps(d,ensure_ascii=False))
        Path('cache.tmp').replace(cache)
    build(d)
    print('生成完成',d['date'])
