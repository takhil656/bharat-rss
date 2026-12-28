import datetime as dt, tempfile, unittest
from pathlib import Path
from lxml import etree
import bharat as b
class Tests(unittest.TestCase):
 def listing(self):
  opts=''.join(f'<option value="{x["id"]}">{x["name"]}</option>' for x in b.PUBS)
  return ('<html><select id="ContentPlaceHolder1_ddlMinistry">'+opts+'</select><ul class="num"><h3>Ministry of Education</h3><li><a href="/PressReleseDetail.aspx?PRID=1234">An original release</a><span class="publishdatesmall">Posted on: 28 Dec 2026</span></li><li><a href="/PressReleseDetail.aspx?PRID=1234">An original release</a><span class="publishdatesmall">Posted on: 28 Dec 2026</span></li></ul></html>').encode()
 def test_listing(self):
  cat,rows=b.parse_listing(self.listing())
  self.assertEqual(len(cat),97);self.assertEqual(len(rows),1);self.assertEqual(rows[0]['publisher_id'],'8')
 def test_multiple_headings(self):
  raw=self.listing().replace(b'</ul>',b'<h3>Ministry of Finance</h3><li><a href="/PressReleseDetail.aspx?PRID=4321">Other release</a><span class="publishdatesmall">Posted on: 28 Dec 2026</span></li></ul>')
  _,rows=b.parse_listing(raw);lookup={r['id']:r['publisher_id'] for r in rows}
  self.assertEqual(lookup,{'1234':'8','4321':'15'})
 def test_body_and_rss(self):
  _,rows=b.parse_listing(self.listing())
  raw=b'''<html><h1 id="Titleh2">An original release</h1><h3 id="Subtitleh3">Subtitle</h3><div id="PrDateTime">Posted On: 28 DEC 2026 4:07PM by PIB Delhi</div><div id="pibReleaseBody"><p style="font-family:bad" onclick="bad()">Complete article with <strong>some text</strong>.</p><script>alert(1)</script><table><tr><td colspan="2">Hello</td></tr></table><a href="javascript:evil()">Link</a><img src="/image.jpg"><img src="https://third-party.example/image.jpg"></div></html>'''
  article=b.parse_article(raw,rows[0])
  self.assertIn('Complete article',article['html']);self.assertIn('<table>',article['html']);self.assertIn('<strong>some text</strong>',article['html'])
  for forbidden in ('onclick','style=','script','javascript:','third-party.example'):self.assertNotIn(forbidden,article['html'])
  self.assertIn('https://www.pib.gov.in/image.jpg',article['html'])
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'feed.xml';b.feed(p,'Test',[article],'https://example.org/','feed.xml');r=etree.parse(str(p));self.assertEqual(r.xpath('//item/guid/text()'),['pib:en:1234']);self.assertIn('Source:',r.xpath('//item/description/text()')[0]);self.assertEqual(len(r.xpath('//item')),1)
 def test_no_body(self):
  _,rows=b.parse_listing(self.listing())
  with self.assertRaises(ValueError):b.parse_article(b'<html>Service unavailable</html>',rows[0])
 def test_bad_listing(self):
  with self.assertRaises(ValueError):b.parse_listing(b'<html>Maintenance</html>')
 def test_pause_preserves_cache(self):
  s={'articles':{'1':{'id':'1'}},'pause_until':(b.now()+dt.timedelta(hours=1)).isoformat()}
  b.sync(s,12);self.assertEqual(s['status'],'Paused');self.assertIn('1',s['articles'])
 def test_backoff(self):
  from unittest.mock import Mock
  state={}
  for expected in [2,4,8,16,24]:
   client=b.Client(state)
   client.opener.open=Mock(side_effect=b.err.HTTPError(b.BASE,403,'Denied',{},None))
   with self.assertRaises(b.Pause):client.get(b.BASE)
   self.assertAlmostEqual((dt.datetime.fromisoformat(state['pause_until'])-b.now()).total_seconds(),expected*3600,delta=3)
  client=b.Client({})
  client.opener.open=Mock(side_effect=b.err.HTTPError(b.BASE,429,'Wait',{'Retry-After':'100000'},None))
  with self.assertRaises(b.Pause):client.get(b.BASE)
  self.assertGreater((dt.datetime.fromisoformat(client.s['pause_until'])-b.now()).total_seconds(),99995)
 def test_safe_host(self):
  self.assertTrue(b.valid_url('https://www.pib.gov.in/PressReleasePage.aspx?PRID=1'));self.assertFalse(b.valid_url('https://pib.gov.in.evil.example/'));self.assertFalse(b.valid_url('javascript:alert(1)'))
if __name__=='__main__':unittest.main()
