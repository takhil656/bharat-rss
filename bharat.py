#!/usr/bin/env python3
"""Conservative single-source PIB archive -> cached, sanitized RSS + OPML."""
import argparse, calendar, copy, datetime as dt, email.utils, html as h, json, re, shutil, sys, time
import urllib.request as req, urllib.error as err, urllib.parse as up, urllib.robotparser as rp
from pathlib import Path
from lxml import html, etree
ROOT=Path(__file__).resolve().parent
CFG=json.loads((ROOT/'config.json').read_text())
PUBS=json.loads((ROOT/'data/publishers.json').read_text())
STATE=ROOT/'data/state.json'
BASE='https://www.pib.gov.in'
POLICY=CFG['policy']
UTC=dt.timezone.utc
IST=dt.timezone(dt.timedelta(hours=5,minutes=30))
USER_AGENT='BharatRSS/1.0 (+independent public RSS reader; https://github.com/takhil656/bharat-rss)'
ALLOWED_HOSTS={'www.pib.gov.in','pib.gov.in','static.pib.gov.in'}
ALLOWED_TAGS={'p','div','span','br','strong','b','em','i','u','s','del','sup','sub','ul','ol','li','blockquote','h1','h2','h3','h4','h5','h6','table','thead','tbody','tfoot','tr','th','td','caption','a','hr','pre','code','dl','dt','dd','figure','figcaption'}
DROP={'script','style','iframe','object','embed','form','button','input','svg','noscript','video','audio','source','link','meta'}
CONTENT='{http://purl.org/rss/1.0/modules/content/}encoded'
ATOM='{http://www.w3.org/2005/Atom}link'
def now():return dt.datetime.now(UTC)
def iso():return now().isoformat()
def norm(s):return ' '.join(s.split())
def slug(s):return re.sub(r'[^a-z0-9]+','-',s.lower()).strip('-')
def load():
 return json.loads(STATE.read_text()) if STATE.exists() else {'articles':{},'catalog':PUBS,'last_success':None,'last_attempt':None,'status':'Not yet synced','backlog':0,'failures':{},'pause_until':None}
def save(s):
 tmp=STATE.with_suffix('.tmp');tmp.write_text(json.dumps(s,ensure_ascii=False,separators=(',',':')));tmp.replace(STATE)
def valid_url(url):
 p=up.urlsplit(url)
 return p.scheme=='https' and p.hostname in ALLOWED_HOSTS and not p.username and not p.password
def publisher_name(s):
 name=norm(s).casefold()
 if name.startswith('ministry of chemicals and fertilizers - department of '):
  name=name.split(' - ',1)[1]
 return name
def source_link(id):return f'{BASE}/PressReleaseDetail.aspx?PRID={id}&lang=1&reg=48'
def body_link(id):return f'{BASE}/PressReleasePage.aspx?PRID={id}&lang=1&reg=48'
def parse_listing(raw):
 tree=html.fromstring(raw)
 groups=tree.xpath('//ul[contains(concat(" ",normalize-space(@class)," ")," num ")][h3]')
 if not groups:raise ValueError('PIB archive structure changed or returned an empty/error page')
 options=tree.xpath('//select[contains(@id,"ddlMinistry")]/option')
 if len(options)<10:raise ValueError('Publisher list missing')
 catalog={p['id']:p for p in PUBS}
 known={publisher_name(p['name']):p['id'] for p in PUBS}
 for option in options:
  id=option.get('value'); name=norm(option.text_content())
  if id and id!='0' and id not in catalog:
   catalog[id]={'id':id,'name':name,'slug':slug(name)+'-'+id,'group':'Bodies & other'}
   known[publisher_name(name)]=id
 rows={}
 for group in groups:
  publisher=None;key=None
  for li in group.xpath('./h3|./li'):
   if li.tag=='h3':
    publisher=norm(li.text_content())
    key=known.get(publisher_name(publisher))
    if key is None:
     key='name-'+slug(publisher);catalog[key]={'id':key,'name':publisher,'slug':slug(publisher),'group':'Bodies & other'}
    continue
   if not publisher or not key:continue
   anchors=li.xpath('./a[contains(@href,"PRID=")]')
   if not anchors:continue
   match=re.search(r'[?&]PRID=(\d+)',anchors[0].get('href',''),re.I)
   d=li.xpath('.//span[contains(@class,"publishdate")]')
   if not match or not d:continue
   try:day=dt.datetime.strptime(norm(d[0].text_content()).split(':',1)[-1].strip(),'%d %b %Y').date()
   except ValueError:continue
   id=match.group(1)
   rows[id]={'id':id,'publisher':publisher,'publisher_id':key,'title':norm(anchors[0].text_content()),'day':str(day),'url':source_link(id)}
 if not rows:raise ValueError('No valid release IDs in archive')
 return list(catalog.values()),sorted(rows.values(),key=lambda a:(a['day'],int(a['id'])),reverse=True)
def clean_body(element, url):
 tree=copy.deepcopy(element)
 for node in list(tree.iterdescendants()):
  if not isinstance(node.tag,str):node.getparent().remove(node);continue
  tag=node.tag.lower()
  if tag in DROP:node.drop_tree();continue
  if tag=='img':
   src=up.urljoin(url,node.get('src',''))
   if valid_url(src):
    new=html.Element('a',href=src);new.text='[View original image on PIB]';new.tail=node.tail;node.getparent().replace(node,new)
   else:node.drop_tree()
   continue
  if tag not in ALLOWED_TAGS:node.drop_tag();continue
  attrs={}
  if tag=='a':
   href=up.urljoin(url,node.get('href',''));p=up.urlsplit(href)
   if p.scheme in ('http','https') and p.hostname:attrs['href']=href;attrs['rel']='noopener noreferrer'
  if tag in ('td','th'):
   for k in ('rowspan','colspan'):
    v=node.get(k,'')
    if v.isdigit() and 0<int(v)<100:attrs[k]=v
  node.attrib.clear();node.attrib.update(attrs)
 body=(h.escape(tree.text or '')+''.join(html.tostring(child,encoding='unicode',method='html') for child in tree)).strip()
 return body
def parse_article(raw,row):
 tree=html.fromstring(raw)
 body=tree.xpath('//*[@id="pibReleaseBody"]')
 title=tree.xpath('//*[@id="Titleh2"]')
 date=tree.xpath('//*[@id="PrDateTime"]')
 if not body or not title or not date:raise ValueError('No verified article body/title/date in PIB response')
 result=dict(row)
 publisher=tree.xpath('//*[@id="MinistryName"]')
 if publisher and publisher_name(publisher[0].text_content())!=publisher_name(row['publisher']):
  raise ValueError('Article publisher differs from PIB archive classification')
 result['title']=norm(title[0].text_content())
 plain=norm(body[0].text_content())
 if len(plain)<20:raise ValueError('Article content missing or unusually short')
 # A mismatch could indicate the server returned an unrelated page.
 if norm(row['title']).casefold()!=result['title'].casefold():
  # PIB may revise a headline. Only permit if the expected date matches.
  if not result['title']:raise ValueError('Missing release title')
 d=norm(date[0].text_content())
 m=re.search(r'(\d{1,2} [A-Za-z]{3} \d{4})\s+(\d{1,2}:\d{2}\s*[AP]M)',d,re.I)
 if not m:raise ValueError('Publication timestamp not recognized')
 stamp=dt.datetime.strptime(m.group(1)+' '+m.group(2).replace(' ',''),'%d %b %Y %I:%M%p').replace(tzinfo=IST)
 if str(stamp.date())!=row['day']:raise ValueError('PIB article date differs from listing')
 result['published']=stamp.isoformat();result['publisher_source']=d
 sub=[]
 for el in tree.xpath('//*[@id="Subtitleh3" or @id="Subtitleh4"]'):
  if norm(el.text_content()):sub.append('<p><strong>'+h.escape(norm(el.text_content()))+'</strong></p>')
 result['html']=''.join(sub)+clean_body(body[0],body_link(row['id']))
 result['excerpt']=plain[:200]+('…' if len(plain)>200 else '')
 result['words']=len(plain.split())
 return result
class Pause(Exception):pass
class Client:
 def __init__(self,s):
  self.s=s;self.last=0;self.robots=None;self.opener=req.build_opener(SafeRedirect())
 def get(self,url):
  if not valid_url(url):raise ValueError('Non-PIB fetch blocked')
  wait=CFG['request_delay_seconds']-(time.monotonic()-self.last)
  if wait>0:time.sleep(wait)
  self.last=time.monotonic()
  try:
   with self.opener.open(req.Request(url,headers={'User-Agent':USER_AGENT,'Accept':'text/html,application/xml,text/plain;q=0.9,*/*;q=0.1'}),timeout=30) as res:
    if not valid_url(res.geturl()):raise Pause('Unexpected redirect destination')
    data=res.read(6_000_001)
    if len(data)>6_000_000:raise ValueError('Upstream response exceeded size limit')
    return data
  except err.HTTPError as e:
   if e.code in (401,403,429):
    self.s['denials']=min(5,self.s.get('denials',0)+1)
    secs=min(86400,7200*2**(self.s['denials']-1))
    raw=e.headers.get('Retry-After','')
    try: secs=max(secs,int(raw))
    except ValueError:
     try:secs=max(secs,int((email.utils.parsedate_to_datetime(raw)-now()).total_seconds()))
     except (ValueError,TypeError):pass
    self.s['pause_until']=(now()+dt.timedelta(seconds=secs)).isoformat()
    raise Pause(f'PIB returned HTTP {e.code}; paused without bypass')
   raise
 def check_robots(self):
  cached=self.s.get('robots')
  if cached and now()-dt.datetime.fromisoformat(cached['at'])<dt.timedelta(hours=24):
   lines=cached['lines']
  else:
   try:
    raw=self.get(BASE+'/robots.txt').decode('utf-8','replace')
   except err.HTTPError as e:
    if e.code not in (404,410):raise
    raw=''
   # PIB currently returns its generic missing-page HTML here. Treat that as absent,
   # not a usable rules file. Any other unexpected HTML is a stop, not authorization.
   if '<html' in raw.lower():
    if 'The Page you have requested is not available at present' not in raw:raise Pause('Unexpected robots response; review before resuming')
    raw=''
   lines=raw.splitlines()
   self.s['robots']={'at':iso(),'lines':lines}
  self.robots=rp.RobotFileParser();self.robots.parse(lines)
  for url in (CFG['source'],body_link('1')):
   if not self.robots.can_fetch(USER_AGENT,url):raise Pause('robots.txt disallows configured paths')
  # Respect declared crawl delay if present.
  delay=self.robots.crawl_delay(USER_AGENT) or self.robots.crawl_delay('*')
  if delay and delay>CFG['request_delay_seconds']:CFG['request_delay_seconds']=delay
class SafeRedirect(req.HTTPRedirectHandler):
 def redirect_request(self,request,fp,code,msg,headers,newurl):
  if not valid_url(newurl):raise Pause('Non-PIB redirect rejected')
  return super().redirect_request(request,fp,code,msg,headers,newurl)
def headlines(rows):
 result={}
 for row in rows:
  for key in ('all',row['publisher_id']):
   result.setdefault(key,[]).append(row)
 return {key:value[:5] for key,value in result.items()}
def sync(s,limit):
 s['last_attempt']=iso()
 if CFG['paused'] or (s.get('pause_until') and dt.datetime.fromisoformat(s['pause_until'])>now()):
  s['status']='Paused';return
 s['pause_until']=None
 client=Client(s)
 try:
  client.check_robots()
  catalog,rows=parse_listing(client.get(CFG['source']))
  s['headlines']=headlines(rows)
  old={p['id']:p for p in s.get('catalog',[])}
  old.update({p['id']:p for p in catalog});s['catalog']=list(old.values())
  cutoff=(now().astimezone(IST).date()-dt.timedelta(days=CFG['max_recent_days'])).isoformat()
  missing=[r for r in rows if r['id'] not in s['articles'] and r['day']>=cutoff]
  backlog=[r for r in missing if not s.get('failures',{}).get(r['id'],{}).get('retry_at') or dt.datetime.fromisoformat(s['failures'][r['id']]['retry_at'])<=now()]
  # Latest first, but oldest pending releases will be visited as the queue drains.
  completed=0
  for row in backlog[:limit]:
   try:
    if not client.robots.can_fetch(USER_AGENT,body_link(row['id'])):raise Pause('robots.txt disallows article path')
    article=parse_article(client.get(body_link(row['id'])),row)
    s['articles'][row['id']]=article;s.setdefault('failures',{}).pop(row['id'],None);completed+=1
   except Pause:raise
   except Exception as e:
    s.setdefault('failures',{})[row['id']]={'error':str(e)[:160],'retry_at':(now()+dt.timedelta(hours=4)).isoformat()}
    # Stop on upstream 5xx to limit traffic.
    if isinstance(e,err.HTTPError) and e.code>=500:raise
  s['backlog']=len(missing)-completed;s['last_success']=iso();s['status']='Synced' if not s['backlog'] else 'Catching up'
  s['pause_until']=None;s['denials']=0
 except Pause as e:s['status']=str(e);s['pause_until']=s.get('pause_until') or (now()+dt.timedelta(hours=24)).isoformat()
 except Exception as e:s['status']='Source unavailable: '+str(e)[:160]
 articles=sorted(s['articles'].values(),key=lambda a:(a['published'],int(a['id'])),reverse=True)
 s['articles']={a['id']:a for a in articles[:CFG['archive_items']]}
 s['failures']={k:v for k,v in s.get('failures',{}).items() if dt.datetime.fromisoformat(v['retry_at'])>now()-dt.timedelta(days=7)}
def article_content(a):
 return a['html']+'<p><strong>Source:</strong> Press Information Bureau, Government of India · '+h.escape(a['publisher'])+'. <a href="'+a['url']+'">Read the original release</a>.</p>'
def write_xml(path,root):
 path.parent.mkdir(parents=True,exist_ok=True);etree.ElementTree(root).write(str(path),encoding='UTF-8',xml_declaration=True,pretty_print=True)
def child(parent,tag,text,**attrs):
 return etree.SubElement(parent,tag,**attrs).__setattr__('text',str(text))
def feed(path, title, articles, site, relative):
 root=etree.Element('rss',version='2.0',nsmap={'content':'http://purl.org/rss/1.0/modules/content/','atom':'http://www.w3.org/2005/Atom'})
 ch=etree.SubElement(root,'channel')
 for k,v in {'title':title,'link':site,'description':'Independent full-text feed of national English PIB press releases. Source: Press Information Bureau, Government of India.','language':'en-IN','ttl':'30'}.items():child(ch,k,v)
 etree.SubElement(ch,ATOM,href=site+relative,rel='self',type='application/rss+xml')
 if articles:child(ch,'lastBuildDate',email.utils.format_datetime(dt.datetime.fromisoformat(articles[0]['published'])))
 for a in articles[:CFG['feed_items']]:
  item=etree.SubElement(ch,'item')
  body=article_content(a)
  for k,v in {'title':a['title'],'link':a['url'],'guid':'pib:en:'+a['id'],'pubDate':email.utils.format_datetime(dt.datetime.fromisoformat(a['published'])),'category':a['publisher'],'description':body,CONTENT:body}.items():
   child(item,k,v,**({'isPermaLink':'false'} if k=='guid' else {}))
 write_xml(path,root)
def build(s,site,out):
 site=site.rstrip('/')+'/'
 out.mkdir(parents=True,exist_ok=True)
 shutil.copytree(ROOT/'web',out,dirs_exist_ok=True)
 if (out/'feeds').exists():shutil.rmtree(out/'feeds')
 articles=sorted(s['articles'].values(),key=lambda a:(a['published'],int(a['id'])),reverse=True)
 catalog=sorted(s.get('catalog',PUBS),key=lambda p:p['name'].casefold())
 feeds=[{'id':'all','name':'All PIB releases','group':'All sources','slug':'all','path':'feeds/all.xml','articles':len(articles)}]
 feed(out/'feeds/all.xml','Bharat RSS · All PIB releases',articles,site,'feeds/all.xml')
 for p in catalog:
  subset=[a for a in articles if a['publisher_id']==p['id']]
  path='feeds/'+p['slug']+'.xml'
  feed(out/path,'Bharat RSS · '+p['name'],subset,site,path)
  feeds.append({**p,'path':path,'articles':len(subset)})
 opml=etree.Element('opml',version='2.0');head=etree.SubElement(opml,'head');child(head,'title','Bharat RSS');body=etree.SubElement(opml,'body')
 for f in feeds:etree.SubElement(body,'outline',text=f['name'],title=f['name'],type='rss',xmlUrl=site+f['path'],htmlUrl=site)
 write_xml(out/'subscriptions.opml',opml)
 payload={'headlines':s.get('headlines',{}),'feeds':feeds,'articles':[{**{k:v for k,v in a.items() if k!='html'},'content':article_content(a)} for a in articles[:100]],'last_success':s.get('last_success'),'last_attempt':s.get('last_attempt'),'status':s.get('status'),'backlog':s.get('backlog',0),'pause_until':s.get('pause_until'),'site':site,'publisher_count':len(catalog),'policy':POLICY,'poll_minutes':CFG['poll_minutes']}
 (out/'catalog.json').write_text(json.dumps(payload,ensure_ascii=False,separators=(',',':')))
 (out/'.nojekyll').touch()
def main():
 p=argparse.ArgumentParser();p.add_argument('--base-url',default='https://takhil656.github.io/bharat-rss/');p.add_argument('--output',default='dist');p.add_argument('--offline',action='store_true');p.add_argument('--paused',action='store_true');p.add_argument('--limit',type=int,default=CFG['max_article_requests_per_run']);args=p.parse_args()
 s=load()
 if not args.offline:
  if args.paused:CFG['paused']=True
  sync(s,max(0,min(args.limit,CFG['max_article_requests_per_run'])));save(s)
 build(s,args.base_url,ROOT/args.output)
 print(json.dumps({'status':s['status'],'articles':len(s['articles']),'publishers':len(s.get('catalog',PUBS)),'backlog':s.get('backlog',0)},ensure_ascii=False))
if __name__=='__main__':main()
