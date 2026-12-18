"""Focused local tests for the new staging builder; no network or ARSNT runtime."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
import shutil
import subprocess
import json
import sys

TOOLS=Path(__file__).resolve().parents[1]/'tools/wiki'
sys.path.insert(0,str(TOOLS))
import build_drive_wiki as bw
import fetch_drive_docs as fd

@unittest.skipUnless(shutil.which('pandoc') and importlib.util.find_spec('lxml'), 'Pandoc and lxml required')
class TestBuild(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); self.src=self.root/'src';self.src.mkdir();self.out=self.root/'wiki'
        for n in bw.GUIDES:
            # For Engineering, a title paragraph and H1 chapter; other guides H1 title/H2 chapter.
            md=(f'ARSNT — {n}\n\n' if n.startswith('Engineering') else f'# ARSNT — {n}\n\n')
            md+='Documentation baseline: ARSNT v1.1.0.\n\n'+('# ' if n.startswith('Engineering') else '## ')+'Overview\n\nSee [User Guide](https://docs.google.com/document/d/example/edit).\n\n'
            if n=='User Guide':
                md+='## Getting started\n\nInstall Core.\n\n## Working in ARSNT Studio\n\nOpen Studio.\n\n'
                md+='## Learn with sample data\n\n### Recovering data from a deck\n\nUse Remaster.\n\n'
                md+='## Command reference\n\n`arsnt doctor`\n'
            subprocess.run(['pandoc','-f','markdown','-t','docx','-o',str(self.src/('ARSNT — '+n+'.docx'))],input=md.encode(),check=True)
    def test_five_guides_and_private_link_rewrite(self):
        result=bw.build(self.src,self.out,'1.1.0'); self.assertEqual(len(result),5)
        home = (self.out/'Home.md').read_text()
        self.assertIn('[Install Core and start a SPE1 Study](User-Guide-Getting-started)', home)
        self.assertIn('(User-Guide-Working-in-ARSNT-Studio)', home)
        self.assertIn('(User-Guide-Learn-with-sample-data#recovering-data-from-a-deck)', home)
        self.assertIn('## Recovering data from a deck', (self.out/'User-Guide-Learn-with-sample-data.md').read_text())
        self.assertTrue((self.out/'User-Guide-Command-reference.md').is_file())
        self.assertIn('`arsnt doctor`',(self.out/'User-Guide-Command-reference.md').read_text())
        self.assertIn('](User-Guide)',(self.out/'Developer-Guide-Overview.md').read_text())
        self.assertTrue((self.out/'Engineering-Methods-and-References.md').is_file())
        self.assertEqual(json.loads((self.out/'.drive-sources.json').read_text())['version'],'1.1.0')
        with self.assertRaises(ValueError):bw.build(self.src,self.out,'1.1.0')
    def test_missing_export_keeps_output_absent(self):
        (self.src/'ARSNT — Test Cases.docx').unlink()
        with self.assertRaisesRegex(ValueError,'Missing export'):bw.build(self.src,self.out,'1.1.0')
        self.assertFalse(self.out.exists())
    def test_version_mismatch(self):
        with self.assertRaisesRegex(ValueError,'mismatched'):bw.build(self.src,self.out,'1.2.0')
        self.assertFalse(self.out.exists())
    def test_inventory_mismatch(self):
        (self.src/'export-review.json').write_text(json.dumps({n:{'sha256':'bad'} for n in bw.GUIDES}))
        with self.assertRaisesRegex(ValueError,'changed since review'):bw.build(self.src,self.out,'1.1.0')
        self.assertFalse(self.out.exists())
    def test_multiline_code(self):
        obj={'t':'Para','c':[{'t':'Code','c':[['',[],[]],'line 1\nline 2']}]}
        self.assertEqual(bw.promote_multiline_code(obj),{'t':'CodeBlock','c':[['',[],[]],'line 1\nline 2']})
    def test_split_directory_tree_keeps_its_indentation(self):
        attrs = ['', [], []]
        def code(text, style=attrs):
            return {'t': 'Code', 'c': [style, text]}
        parts = [code('tools/\n  '), code('wiki/'), code('\ntesting/')]
        paragraph = {'t': 'Para', 'c': parts}
        self.assertEqual(bw.promote_multiline_code(paragraph),
                         {'t': 'CodeBlock', 'c': [attrs, 'tools/\n  wiki/\ntesting/']})
        for runs in ([code('tools/'), code('wiki/')],
                     [code('tools/\n'), code('wiki/', ['', ['other'], []])],
                     [code('tools/\n'), {'t': 'Str', 'c': 'description'}]):
            original = {'t': 'Para', 'c': runs}
            self.assertEqual(bw.promote_multiline_code(original), original)
    def test_table_code_pipes_survive_render(self):
        md = '| Command | Meaning |\n| --- | --- |\n| `arsnt samples cases [build|check --to <folder>]` | description |\n'
        converted = bw.escape_table_code_pipes(md)
        html = subprocess.check_output(['pandoc', '-f', 'gfm', '-t', 'html'], input=converted.encode()).decode()
        self.assertIn('<code>arsnt samples cases [build|check --to &lt;folder&gt;]</code>', html)
        self.assertIn('<td>description</td>', html)
        fenced = '```text\n| `a|b` |\n```\n'
        self.assertEqual(bw.escape_table_code_pipes(fenced), fenced)

    def test_unmapped_private_link(self):
        link={'t':'Link','c':[['',[],[]],[{'t':'Str','c':'private report'}],['https://drive.google.com/file/d/secret/view','']]}
        with self.assertRaisesRegex(ValueError,'Unmapped'):bw.public_links(link)

class FakeRequest:
    def __init__(self,value):self.value=value
    def execute(self):return self.value
class FakeDrive:
    def __init__(self,comments):self.data=comments
    def comments(self):return self
    def list(self,**kwargs):return FakeRequest(self.data)
class FakeDocs:
    def __init__(self,doc):self.doc=doc
    def documents(self):return self
    def get(self,**kwargs):return FakeRequest(self.doc)
class TestReview(unittest.TestCase):
    def test_open_comment(self):
        with self.assertRaisesRegex(ValueError,'Unresolved'):fd.check_review(FakeDrive({'comments':[{'resolved':False}]}),FakeDocs({}),'id')
    def test_pending_suggestion(self):
        with self.assertRaisesRegex(ValueError,'Unaccepted'):fd.check_review(FakeDrive({}),FakeDocs({'tabs':[{'suggestedInsertionIds':['x']}]}),'id')
    def test_review_clear(self):
        self.assertEqual(fd.check_review(FakeDrive({'comments':[{'resolved':True}]}),FakeDocs({'revisionId':'rev'}),'id'),'rev')
if __name__=='__main__': unittest.main()
