"""Local integration tests, without network requests or real API credentials."""
from pathlib import Path
import tempfile, unittest, sys, json
from unittest.mock import patch
from io import BytesIO
from zipfile import ZipFile
from xml.etree import ElementTree as ET
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import start, providers, translator, word_export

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
    def test_region_translation_reuses_only_matching_cache(self):
        self.cfg.save(dict(provider='deepseek',key='local-test',model='deepseek-flash'))
        request = {"doc": self.book.doc, "text": "The sampling rate increased."}
        with patch.object(start, 'book', self.book, create=True), \
             patch.object(start, 'worker', side_effect=lambda fn, *args: fn(*args)), \
             patch.object(start.engine, 'translate', return_value={"zh": "采样率提高了。"}) as translate:
            self.assertFalse(start.dispatch('translate-region', dict(request, cache_only=True))["cached"])
            self.assertEqual(start.dispatch('translate-region', request)["zh"], "采样率提高了。")
            self.assertTrue(start.dispatch('translate-region', dict(request, cache_only=True))["cached"])
            translate.assert_called_once()
            self.cfg.save(dict(provider='deepseek',model='deepseek-pro'))
            self.assertFalse(start.dispatch('translate-region', dict(request, cache_only=True))["cached"])
            self.book.action('clear', request)
            self.assertEqual(self.book.db.execute("SELECT count(*) FROM tr").fetchone()[0], 0)

    def test_vocabulary_import_preserves_existing_entries(self):
        self.book.action('vocab-save', {"term":"FFT", "meaning":"快速傅里叶变换"})
        imported = self.book.action('vocab-import', {
            "text": 'term,meaning,source\nfft,old,\n"rate, raw",采样率,paper',
            "format": "csv"
        })
        self.assertEqual(imported, {"inserted": 1, "skipped": 1})
        words = {w["term"]: w["meaning"] for w in self.book.action('vocab-list', {})["words"]}
        self.assertEqual(words, {"FFT": "快速傅里叶变换", "rate, raw": "采样率"})
        with self.assertRaises(providers.ReaderError):
            self.book.action('vocab-import', {"text": "valid\n=x"})
        self.assertEqual(len(self.book.action('vocab-list', {})["words"]), 2)

    def test_deepseek(self):
        self.cfg.save(dict(provider='deepseek',key='fake_key_for_tests',model='deepseek-flash',base='https://ignored.invalid'))
        p=self.cfg.current()
        self.assertEqual(p['base'],'https://api.deepseek.com')
        self.assertNotIn('fake_key_for_tests',self.cfg.path.read_text(encoding='utf8')+str(self.cfg.public()))
        with patch('providers.http.client.HTTPSConnection') as con:
            conn=con.return_value
            conn.getresponse.return_value.status=200
            conn.getresponse.return_value.read.return_value=providers.encode({'choices':[{'message':{'content':'误差降低了 [MODU_0]。','reasoning_content':'hidden'}}]})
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
        self.assertTrue(all(not b['can'] or b.get('zh') or b['kind']=='table_cell' for b in a['blocks']))
        self.assertIn('formula', {b['kind'] for b in a['blocks']})
        self.assertTrue(any(b['kind'] in ('table','table_cell') for b in a['blocks']))
        b=a['blocks'][1]
        self.book.action('edit',dict(q,id=b['id'],machine=b['machine'],text='校订'))
        self.assertEqual(self.book.page(q)['blocks'][1]['zh'],'校订')
        self.book.action('clear',q)
        self.assertNotEqual(self.book.page(q)['blocks'][1]['zh'],'校订')
    def test_checks(self):
        self.assertTrue(translator.check_translation('13% [1]','12%'))
        self.assertEqual(translator.check_translation('p = 0.12','p = 0.12'),[])
        self.assertEqual(translator.fixed_heading('2.1 Related Work'),'2.1 相关工作')

    def test_editable_word_package(self):
        ns = word_export.WORD_NAMESPACES[0]
        original = f"""<w:document xmlns:w="{ns}"><w:body>
          <w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>
          <w:r><w:t>Trial </w:t></w:r><w:r><w:t>results</w:t></w:r></w:p>
          <w:tbl><w:tr><w:tc><w:p><w:r><w:t>Original cell</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
          <w:p><w:hyperlink><w:r><w:t>Protected link</w:t></w:r></w:hyperlink></w:p>
          <w:sectPr><w:pgSz w:w="11906"/></w:sectPr></w:body></w:document>"""
        archive = BytesIO()
        with ZipFile(archive, "w") as z:
            z.writestr(word_export.PART, original)
            z.writestr("word/styles.xml", "<styles/>")
        result, missed = word_export.make_docx(
            archive.getvalue(), ".docx", [(1,"Trial results","试验结果"), (1,"Protected link","链接说明")],
            Path(self.temp.name),
        )
        self.assertEqual(missed, 1)
        with ZipFile(BytesIO(result)) as z:
            self.assertEqual(z.read("word/styles.xml"), b"<styles/>")
            root = ET.fromstring(z.read(word_export.PART))
        w = f"{{{ns}}}"
        body = root.find(w+"body")
        self.assertEqual("".join(body[0].itertext()).strip().replace("\n", "").replace(" ", ""), "试验结果")
        self.assertEqual(body[0].find(".//"+w+"pStyle").get(w+"val"), "Heading1")
        self.assertEqual(body[1].find(".//"+w+"tc").find(".//"+w+"t").text, "Original cell")
        self.assertEqual(body[2].find(".//"+w+"hyperlink").find(".//"+w+"t").text, "Protected link")
        self.assertIn("链接说明", "".join(body[-2].itertext()))
        self.assertEqual(body[-1].tag, w+"sectPr")

    def test_manuscript_cover_keeps_title_and_abstract_cells_separate(self):
        import pymupdf as fitz
        from layout import analyze
        from typeset import build
        with fitz.open() as source, fitz.open() as result:
            page = source.new_page(width=600, height=800)
            page.insert_textbox((20,35,580,65), "Journal of Sample Studies", fontsize=20, fontname="hebo", align=1)
            page.insert_textbox((30,68,570,106), "A Fictional Study of Layout and Language", fontsize=14, fontname="hebo", align=1)
            for y in (135,160,185,210,370):
                page.draw_line((45,y),(555,y),width=.5)
            for x in (45,211,555):
                page.draw_line((x,135),(x,370),width=.5)
            for y,label,value in ((150,"Manuscript Number:","EXAMPLE-42"),(175,"Article Type:","Research paper"),
                                  (200,"Keywords:",""),(225,"Abstract:","Many participants read from a sample document.")):
                page.insert_text((48,y),label,fontsize=10)
                if value:
                    page.insert_text((215,y),value,fontsize=10)
            page.insert_text((215,238),"This second sentence belongs in the same cell.",fontsize=10)
            info = analyze(page)
            blocks = info["blocks"]
            title = next(b for b in blocks if "A Fictional Study" in b["text"])
            label = next(b for b in blocks if b["text"] == "Abstract:")
            body = next(b for b in blocks if "Many participants" in b["text"])
            self.assertTrue(all(b["can"] for b in (label,body,title)))
            self.assertLess(label["boxes"][0][2], 211/6)
            self.assertGreater(body["boxes"][0][0], 211/6)
            for b,t in [(label,"摘要"),(body,"许多参与者阅读了一份示例文档。"),(title,"一项虚构研究")]:
                b["zh"] = t
            translated = build(result,page,info,dual=True)
            self.assertIn("一项虚构研究", translated.get_text())
            self.assertIn("许多参与者", translated.get_text())

    def test_formula_and_metrics_survive_model_translation(self):
        model = translator.Translator()
        profile = {"provider":"deepseek","model":"deepseek-flash"}
        source = r"Given \(x=\frac{1}{2}\), the accuracy was 99.75% [20]."
        answer = {"choices":[{"message":{"content":"给定 [MODU_0]，准确率为 [MODU_1] [MODU_2]。"}}]}
        with patch.object(translator, 'exchange',return_value=answer) as request:
            result = model.translate(profile,source)
            self.assertEqual(result["zh"],r"给定 \(x=\frac{1}{2}\)，准确率为 99.75% [20]。")
            self.assertNotIn("99.75%",request.call_args.args[2]["messages"][-1]["content"])
        answer["choices"][0]["message"]["content"]="给定 [MODU_0]，准确率为 99.75%。"
        with patch.object(translator, 'exchange',return_value=answer), self.assertRaises(providers.ReaderError):
            model.translate(profile,source)
        with patch.object(translator,'exchange') as request:
            self.assertEqual(model.translate(profile,r"\[x = y^2\]")["zh"],r"\[x = y^2\]")
            request.assert_not_called()
        masked,values = translator.protect("Description " + "A"*34 + " 99.9% result")
        self.assertEqual(len(values),1)
        self.assertEqual(sum(part.count("[MODU_0]") for part in translator.marker_safe_cut(masked,50)),1)

    def test_paper_terms_must_appear_in_the_source(self):
        response = {"choices":[{"message":{"content":json.dumps([
            {"term":"Sampling rate","meaning":"采样率"},
            {"term":"SAMPLING RATE","meaning":"重复"},
            {"term":"Unrelated method","meaning":"不存在"},
            {"term":"rate","meaning":"速率"}
        ])}}]}
        with patch.object(translator, 'exchange', return_value=response):
            result = translator.Translator().paper_terms(
                {"provider":"deepseek","model":"deepseek-flash"},
                "The sampling rate was recorded. The model used a bitrate of 3."
            )
        self.assertEqual(result, [
            {"term":"sampling rate","meaning":"采样率"},
            {"term":"rate","meaning":"速率"},
        ])

    def test_booktabs_table_translates_cells_and_exports_grid(self):
        import pymupdf as fitz
        import pdf_word
        from layout import analyze
        from typeset import build
        with fitz.open() as source, fitz.open() as result:
            page = source.new_page(width=560,height=720)
            page.insert_text((45,40),"A Sample Paper",fontsize=18)
            for y in (111,136,242):
                page.draw_line((48,y),(505,y))
            rows = [("Dataset","Classes","Images","Usage"),
                    ("Ishara-Lipi","36","1,800","Not used directly"),
                    ("BdSL36","36","40,000","Not used directly"),
                    ("BdSL-49","49","29,490","All images used")]
            for bank,y in zip(rows,(127,154,181,208)):
                for x,value in zip((54,178,275,372),bank):
                    page.insert_text((x,y),value,fontsize=11)
            page.insert_text((50,302),"The following paragraph is ordinary prose.",fontsize=11)
            info = analyze(page)
            cells = [b for b in info["blocks"] if b.get("grid")]
            self.assertEqual(len(cells),16)
            self.assertEqual([b["text"] for b in cells], [word for row in rows for word in row])
            self.assertEqual([b["text"] for b in cells if not b["can"] and b["grid"]["col"] in (2,3)],
                             ["36","1,800","36","40,000","49","29,490"])
            cells[7]["zh"] = "未直接使用"
            output = build(result,page,info)
            self.assertIn("未直接使用",output.get_text())
            word = pdf_word.Writer().page(page,info,8500)
            document = ET.fromstring(f'<doc xmlns:w="{pdf_word.W}">{word}</doc>')
            rows_xml = document.findall(".//w:tr",{"w":pdf_word.W})
            self.assertEqual([len(r.findall("w:tc",{"w":pdf_word.W})) for r in rows_xml], [4,4,4,4])
            self.assertIn("未直接使用",word)

    def test_facsimile_preserves_shading_and_rules_and_leaves_overflow(self):
        import pymupdf as fitz
        from typeset import build

        def color(pixmap, x, y):
            return pixmap.pixel(x, y)[:3]

        with fitz.open() as source, fitz.open() as result:
            page = source.new_page(width=240, height=180)
            page.draw_rect((19, 20, 221, 55), fill=(.75, .85, .94), color=(0, 0, 0), width=2)
            page.draw_line((102, 20), (102, 55), width=1)
            page.insert_text((27, 42), 'Sample label', fontsize=11)
            page.insert_text((110, 42), 'Existing value', fontsize=11)
            page.insert_text((25, 95), 'Keep me', fontsize=11)
            def block(text, zh):
                r = page.search_for(text)[0]
                return {"kind":"body","pt":11,"zh":zh,
                        "boxes":[[r.x0/2.4,r.y0/1.8,r.x1/2.4,r.y1/1.8]]}
            items = [block('Sample label', '样本标签'), block('Keep me', '过长的译文' * 150)]
            translated = build(result, page, {"blocks":items})
            self.assertIn('样本标签', translated.get_text())
            self.assertNotIn('过长的译文', translated.get_text())
            original_pixels = page.get_pixmap()
            output_pixels = translated.get_pixmap()
            for point in [(28, 32), (101, 48), (105, 48)]:
                self.assertLessEqual(max(abs(x-y) for x,y in zip(
                    color(original_pixels, *point), color(output_pixels, *point))), 12)
            for left, top, right, bottom in [(24,81,75,98), (108,32,180,45)]:
                original_ink = sum(max(color(original_pixels,x,y)) < 140 for x in range(left,right) for y in range(top,bottom))
                translated_ink = sum(max(color(output_pixels,x,y)) < 140 for x in range(left,right) for y in range(top,bottom))
                self.assertGreater(translated_ink, original_ink * .85)


if __name__=='__main__': unittest.main()
