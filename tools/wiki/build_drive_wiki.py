#!/usr/bin/env python3
"""Build a reviewable ARSNT Wiki snapshot from five reviewed Google Docs DOCX exports.
Requires Pandoc. Does not publish, commit, or contact Google/GitHub.
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile


GUIDES = ['User Guide', 'Developer Guide', 'Troubleshooting', 'Test Cases', 'Engineering Methods and References']
LEGACY = dict(zip(['NY3YXVNUeaPvYQz9354zT9','YJTQpNy3WAjp16oEix3enY','VXCxMWY48BjV9Ks91Gynhq','PrccNBZ4Nm9dKjkJGcBKJq'], GUIDES))
PRIVATE = re.compile(r'https?://(?:docs\.google\.com/document/|drive\.google\.com/|claude\.ai/(?:code/)?artifact/)', re.I)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def nodes(value):
    if isinstance(value, dict):
        yield value
        for child in value.values(): yield from nodes(child)
    elif isinstance(value, list):
        for child in value: yield from nodes(child)

def plain(value):
    if isinstance(value, list): return ''.join(map(plain, value))
    if not isinstance(value, dict): return ''
    if value.get('t') in ('Space', 'SoftBreak', 'LineBreak'): return ' '
    if value.get('t') == 'Str': return value['c']
    if value.get('t') == 'Code': return value['c'][1]
    return plain(value.get('c', []))

def prefix(name): return name.replace(' ', '-')

def page_name(name, heading):
    # Match the legacy builder's page naming to preserve existing Wiki URLs.
    words = re.sub(r'[^A-Za-z0-9]+', ' ', unicodedata.normalize('NFKD', heading).encode('ascii','ignore').decode())
    return prefix(name) + '-' + '-'.join(words.split())

def pandoc(args, cwd, data=None):
    p = subprocess.run(['pandoc', *args], cwd=cwd, input=data, capture_output=True, check=True)
    return p.stdout

def public_links(value):
    """Normalize links by reviewed guide label; reject unknown private destinations."""
    if isinstance(value, list): return [public_links(x) for x in value]
    if not isinstance(value, dict): return value
    if value.get('t') == 'Link':
        attr, label, target = value['c']; url = target[0]; host = urlsplit(url).hostname
        label_text = plain(label).strip().removeprefix('ARSNT — ')
        if host == 'drive.google.com' and label_text == 'arsnt-drive':
            return {'t':'Span','c':[['',[],[]],[{'t':'Str','c':'shared documentation workspace'}]]}
        if PRIVATE.match(url):
            guide = label_text if label_text in GUIDES else LEGACY.get(urlsplit(url).path.rsplit('/',1)[-1])
            if not guide: raise ValueError('Unmapped private document link: '+label_text)
            value['c'][2] = [prefix(guide), '']
            value['c'][1] = [{'t':'Str','c':label_text if label_text in GUIDES else guide}]
    return {k:public_links(v) for k,v in value.items()}

def escape_table_code_pipes(markdown):
    """Pandoc GFM can leave pipes inside code spans unescaped in pipe-table cells.

    GFM treats those as cell separators, even inside code. Escape the pipes only
    in table rows, and leave fenced/indented code blocks unchanged.
    """
    span = re.compile(r"(?<!`)(`+)(?!`)(.*?)(?<!`)\1(?!`)")
    out = []
    fence = None
    for line in markdown.splitlines(keepends=True):
        match = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if match:
            marker = match.group(1)
            if fence is None:
                fence = marker
            elif marker[0] == fence[0] and len(marker) >= len(fence):
                fence = None
        elif fence is None and line.startswith("|"):
            line = span.sub(lambda m: m[1] + m[2].replace("|", r"\|") + m[1], line)
        out.append(line)
    return "".join(out)


def normalize_monospace(source, target):
    """Google exports direct Consolas/Courier styling; Pandoc recognizes Verbatim Char.
    Modify a temporary copy, not the original. Retain text, tables and other runs.
    """
    from lxml import etree as ET
    W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
    q=lambda tag: '{'+W+'}'+tag
    with ZipFile(source) as z, ZipFile(target,'w') as out:
        for member in z.infolist():
            data=z.read(member)
            if member.filename=='word/document.xml':
                root=ET.fromstring(data)
                for rp in root.iter(q('rPr')):
                    fonts=rp.find(q('rFonts'))
                    if fonts is None or fonts.get(q('ascii'),'').lower() not in ('consolas','courier new','courier','liberation mono','dejavu sans mono'): continue
                    rs=rp.find(q('rStyle'))
                    if rs is None: rs=ET.Element(q('rStyle')); rp.insert(0,rs)
                    rs.set(q('val'),'VerbatimChar')
                data=ET.tostring(root,encoding='UTF-8',xml_declaration=True,standalone=True)
            elif member.filename=='word/styles.xml':
                root=ET.fromstring(data)
                if not any(x.get(q('styleId'))=='VerbatimChar' for x in root.iter(q('style'))):
                    st=ET.SubElement(root,q('style'),{q('type'):'character',q('styleId'):'VerbatimChar'})
                    ET.SubElement(st,q('name'),{q('val'):'Verbatim Char'})
                data=ET.tostring(root,encoding='UTF-8',xml_declaration=True,standalone=True)
            out.writestr(member,data)


def promote_multiline_code(value):
    """A whole monospace paragraph containing multiple lines is a code block, not inline code."""
    if isinstance(value,list): return [promote_multiline_code(x) for x in value]
    if not isinstance(value,dict): return value
    if value.get('t') in ('Para','Plain'):
        c=value.get('c',[])
        # Docs may split one monospace paragraph at a character-format boundary.
        if len(c)>1 and all(x.get('t')=='Code' and x['c'][0]==c[0]['c'][0] for x in c):
            joined=''.join(x['c'][1] for x in c)
            if '\n' in joined:
                return {'t':'CodeBlock','c':[c[0]['c'][0],joined]}
        if len(c)==1 and c[0].get('t')=='Code' and '\n' in c[0]['c'][1]:
            return {'t':'CodeBlock','c':c[0]['c']}
    return {k:promote_multiline_code(v) for k,v in value.items()}


def load_guide(path, name, work, dest, version):
    folder=work/prefix(name); folder.mkdir()
    normalized=folder/'normalized.docx'; normalize_monospace(path,normalized)
    j=json.loads(pandoc([str(normalized.resolve()), '-f','docx','-t','json','--extract-media=media','--track-changes=accept'],folder))
    raw=promote_multiline_code(j['blocks']); counts={k:sum(x.get('t')==k for x in nodes(raw)) for k in ('Image','Table','Code','CodeBlock')}
    # Review must explicitly cover source version; dates in examples remain historical.
    baseline=[plain(b.get('c',[])) for b in raw if b.get('t')=='Para' and plain(b.get('c',[])).startswith('Documentation baseline:')]
    if len(baseline)!=1 or not re.search(r'\bARSNT v'+re.escape(version)+r'\b',baseline[0]):
        raise ValueError(f'{name}: missing or mismatched documentation baseline for {version}')
    blocks=public_links(raw)
    # Google Docs title style appears as a normal paragraph for Engineering; others have H1 title.
    title='ARSNT — '+name
    lead=[]; sections=[]; current=None; images=[]; anchors={}
    # Keep per-image identity even when source filenames repeat across guides.
    for n,x in enumerate((x for x in nodes(blocks) if x.get('t')=='Image'),1):
        src=folder/x['c'][2][0]
        if not src.is_file() or not src.resolve().is_relative_to(folder.resolve()): raise ValueError(f'{name}: missing embedded image {src.name}')
        ext=src.suffix.lower()
        if ext not in ('.png','.jpg','.jpeg','.gif','.webp','.svg'): raise ValueError(f'{name}: unsupported image type {ext}')
        file=f'{prefix(name).lower()}-{n:03d}-{sha(src)[:12]}{ext}'
        shutil.copyfile(src,dest/'images'/file); images.append(file)
        x['c'][2]=['images/'+file,'']; x['c'][0]=['',[],[]]
        if not x['c'][1]: x['c'][1]=[{'t':'Str','c':f'{name} illustration {n}'}]
    top=1 if name=='Engineering Methods and References' else 2
    for b in blocks:
        typ=b.get('t'); txt=plain(b.get('c',[])) if typ in ('Para','Plain') else ''
        if txt==title or re.match(r'^[A-Z][a-z]{2} \d{1,2}, \d{4} · @',txt): continue
        if typ=='Header':
            level,attr,inlines=b['c']; heading=plain(inlines).strip(); anchor=attr[0]
            if heading==title: continue
            if not heading: continue
            if level==top:
                page=page_name(name,heading)
                if page in {s[0] for s in sections}: raise ValueError(f'{name}: duplicate Wiki page {page}')
                current=[]; sections.append((page,heading,current)); anchors[anchor]=page
                continue
            if current is None or level<top: raise ValueError(f'{name}: unexpected heading {heading}')
            b['c'][0]=level-top+1
            anchors[anchor]=sections[-1][0]+'#'+anchor
        (lead if current is None else current).append(b)
    if not sections: raise ValueError(f'{name}: no sections')
    if name=='User Guide' and not any(s[1].lower()=='command reference' for s in sections): raise ValueError('Command Reference missing')
    for b in nodes([lead,*[s[2] for s in sections]]):
        if b.get('t')=='Link' and b['c'][2][0].startswith('#'):
            k=b['c'][2][0][1:]
            if k not in anchors: raise ValueError(f'{name}: unknown internal anchor {k}')
            b['c'][2][0]=anchors[k]
    def render(bs):
        obj={'pandoc-api-version':j['pandoc-api-version'],'meta':{},'blocks':bs}
        return escape_table_code_pipes(pandoc(['-f','json','-t','gfm','--wrap=none'],folder,json.dumps(obj).encode()).decode())
    for page,heading,bs in sections: (dest/(page+'.md')).write_text(render(bs),encoding='utf-8')
    index=f'*{name} for ARSNT {version}.*\n\n'+render(lead)+'\n## Contents\n\n'+''.join(f'- [{h}]({p})\n' for p,h,_ in sections)
    (dest/(prefix(name)+'.md')).write_text(index,encoding='utf-8')
    return sections, {'sha256':sha(path),'images':len(images),'tables':counts['Table'],'inline_code':counts['Code'],'code_blocks':counts['CodeBlock'],'sections':len(sections)}, images

def validate(dest, pages, images):
    for p in dest.glob('*.md'):
        text=p.read_text(encoding='utf-8')
        if PRIVATE.search(text): raise ValueError(f'Private URL remains in {p.name}')
        for path in re.findall(r'\]\((images/[^)\s]+)\)|(?:src="(images/[^"\s]+)")',text):
            target=next(x for x in path if x)
            if not (dest/target).is_file(): raise ValueError(f'Missing image {target} in {p.name}')
    combined='\n'.join(p.read_text(encoding='utf-8') for p in dest.glob('*.md'))
    for file in images:
        if 'images/'+file not in combined: raise ValueError(f'Image omitted by renderer: {file}')
    for page in pages:
        if not (dest/(page+'.md')).is_file(): raise ValueError(f'Missing page {page}')
    # Validate generated navigation links; arbitrary external links and legacy prose references require review.
    for p in dest.glob('*.md'):
        for target in re.findall(r'\]\(([A-Za-z0-9][A-Za-z0-9-]*)\)',p.read_text()):
            if not (dest/(target+'.md')).is_file(): raise ValueError(f'Broken navigation {target}')

def build(src,out,version):
    if out.exists(): raise ValueError('Output already exists; select a new staging folder')
    paths={n:src/('ARSNT — '+n+'.docx') for n in GUIDES}
    for path in paths.values():
        if not path.is_file(): raise ValueError('Missing export: '+path.name)
    inventory_path=src/'export-review.json'
    inventory=json.loads(inventory_path.read_text()) if inventory_path.is_file() else None
    if inventory is not None:
        if set(inventory)!=set(GUIDES): raise ValueError('Export review inventory is incomplete')
        for n,path in paths.items():
            if inventory[n].get('sha256')!=sha(path): raise ValueError(f'{n}: export changed since review inventory')
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.arsnt-wiki-',dir=out.parent) as tmp:
        work=Path(tmp); dest=work/'snapshot'; (dest/'images').mkdir(parents=True)
        sidebar=['**[Home](Home)**','']; manifest={}; images=[]; pages=[]
        home = [
            f'# ARSNT {version}', '',
            'ARSNT integrates open-source engineering tools and optional AI agents to support reservoir simulation workflows. '
            'OPM Flow runs the simulation. Engineers review the inputs, initial state and results.', '',
            '## Start with a task', '',
            '- [Install Core and start a SPE1 Study](User-Guide-Getting-started)',
            '- [Inspect tasks, review a model or open ResInsight in Studio](User-Guide-Working-in-ARSNT-Studio)',
            '- [Recover inputs from a deck with Remaster](User-Guide-Learn-with-sample-data#recovering-data-from-a-deck)',
            '- [Look up a CLI command](User-Guide-Command-reference)',
            '- [Check engineering assumptions](Engineering-Methods-and-References)',
            '- [Review benchmark evidence](Test-Cases)',
            '- [Diagnose an installation or workflow problem](Troubleshooting)', '',
            '## All guides', '',
        ]
        for name,path in paths.items():
            sections,stats,pics=load_guide(path,name,work,dest,version); manifest[name]=stats; images+=pics;
            if inventory is not None: stats.update({k:inventory[name][k] for k in ('modifiedTime','drive_version') if k in inventory[name]})
            pages += [prefix(name),*[s[0] for s in sections]]
            sidebar += [f'**[{name}]({prefix(name)})**','',*[f'- [{h}]({p})' for p,h,_ in sections],'']
            home.append(f'- [{name}]({prefix(name)})')
        home+=['',f'This Wiki is the documentation of release {version}. See the [repository](https://github.com/agugun/arsnt).']
        (dest/'Home.md').write_text('\n'.join(home)+'\n'); (dest/'_Sidebar.md').write_text('\n'.join(sidebar)+'\n')
        (dest/'_Footer.md').write_text(f'ARSNT {version} · published from the guides at each release; edit the guides, not these pages.\n')
        validate(dest,pages,images)
        (dest/'.drive-sources.json').write_text(json.dumps({'version':version,'guides':manifest,'images':{f:sha(dest/'images'/f) for f in images},'pandoc':subprocess.check_output(['pandoc','--version'],text=True).splitlines()[0]},indent=2,sort_keys=True)+'\n')
        dest.rename(out)
    return manifest

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--src',type=Path,required=True); p.add_argument('--out',type=Path,required=True); p.add_argument('--version',required=True); p.add_argument('--reviewed',action='store_true',help='Confirm comments/suggestions resolved, changelog coverage and public content reviewed')
    a=p.parse_args()
    if not a.reviewed: p.error('Human review required: --reviewed')
    if not re.fullmatch(r'\d+\.\d+\.\d+',a.version): p.error('Expected release version X.Y.Z')
    try: print(json.dumps(build(a.src.resolve(),a.out.resolve(),a.version),indent=2))
    except (ValueError, OSError, subprocess.CalledProcessError) as e: p.exit(1,f'Build failed: {e}\n')
if __name__=='__main__': main()
