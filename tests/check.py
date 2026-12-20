"""Local integration tests, without network requests or real API credentials."""
from pathlib import Path
import tempfile, unittest, sys, json
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import start, providers, translator

class Check(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        folder=Path(self.temp.name)
        start.cfg=self.cfg=providers.Profiles(folder)
        self.book=start.Book(folder)
    def tearDown(self):
        self.book.db.close()
        self.book.pdf.close()
        self.temp.cleanup()
    def test_deepseek(self):
        self.cfg.save(dict(provider='deepseek',key='fake_key_for_tests',model='deepseek-flash',base='https://ignored.invalid'))
        p=self.cfg.current()
        self.assertEqual(p['base'],'https://api.deepseek.com')
        self.assertNotIn('fake_key_for_tests',self.cfg.path.read_text(encoding='utf8')+str(self.cfg.public()))
        with patch('providers.http.client.HTTPSConnection') as con:
            conn=con.return_value
            conn.getresponse.return_value.status=200
            conn.getresponse.return_value.read.return_value=providers.encode({'choices':[{'message':{'content':'误差降低了 5%。','reasoning_content':'hidden'}}]})
            r=translator.Translator().translate(p,'The error decreased by 5%.','error = 误差\nmodel = 模型')
            self.assertEqual(r['zh'],'误差降低了 5%。')
            self.assertEqual(r['notes'],[])
            method,route,body,headers=conn.request.call_args.args
            self.assertEqual((method,route),('POST','/chat/completions'))
            self.assertEqual(headers['Authorization'],'Bearer fake_key_for_tests')
            self.assertEqual(json.loads(body)['thinking']['type'],'disabled')
            self.assertNotIn('model →',body.decode())
            self.assertIn('error → 误差',body.decode())
            for code in [301,401,402,429,503]:
                conn.getresponse.return_value.status=code
                with self.assertRaises(providers.ReaderError): providers.exchange(p,'models')
    def test_keys(self):
        self.cfg.save(dict(provider='custom',key='fake_key_for_tests',model='local',base='https://a.example/v1/chat/completions'))
        self.assertEqual(self.cfg.current()['base'],'https://a.example/v1')
        with self.assertRaises(providers.ReaderError):
            self.cfg.resolve(dict(provider='custom',model='local',base='https://b.example/v1'))
        for url in ['http://remote.example','https://u:k@host/api','https://example.com?key=fake']:
            with self.assertRaises(providers.ReaderError):providers.normalize_url(url)
        self.assertEqual(providers.normalize_url('http://127.0.0.1:8080/v1/'),'http://127.0.0.1:8080/v1')
    def test_layout(self):
        q=dict(self.book.info(),page=2)
        a=self.book.page(q)
        self.assertEqual(a['columns'],2)
        self.assertTrue(all(not b['can'] or b.get('zh') for b in a['blocks']))
        self.assertTrue({'formula','table'}<={b['kind'] for b in a['blocks']})
        b=a['blocks'][1]
        self.book.action('edit',dict(q,id=b['id'],machine=b['machine'],text='校订'))
        self.assertEqual(self.book.page(q)['blocks'][1]['zh'],'校订')
        self.book.action('clear',q)
        self.assertNotEqual(self.book.page(q)['blocks'][1]['zh'],'校订')
    def test_checks(self):
        self.assertTrue(translator.check_translation('13% [1]','12%'))
        self.assertEqual(translator.check_translation('p = 0.12','p = 0.12'),[])
        self.assertEqual(translator.fixed_heading('2.1 Related Work'),'2.1 相关工作')

if __name__=='__main__': unittest.main()
