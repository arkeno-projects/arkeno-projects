"""Check the public Arkeno portfolio without network access or third-party packages."""
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, unquote
import struct
import sys
import xml.etree.ElementTree as ET

BASE = 'https://arkeno-projects.github.io/arkeno-projects/'
CASES = {'dataflow-pro', 'business-manager', 'business-dashboard', 'casa-salvia'}
VOID = {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}

class Page(HTMLParser):
    def __init__(self, path):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.stack = []
        self.errors = []
        self.feed(path.read_text(encoding='utf-8'))
        self.close()
        if self.stack:
            self.errors.append('unclosed tags: '+str(self.stack))
    def handle_starttag(self, name, attrs):
        self.tags.append((name, dict(attrs), tuple(self.stack)))
        if name not in VOID:
            self.stack.append(name)
    def handle_endtag(self, name):
        if not self.stack or self.stack[-1] != name:
            self.errors.append('unexpected closing tag: '+name)
        else:
            self.stack.pop()
    def handle_startendtag(self, name, attrs):
        self.tags.append((name, dict(attrs), tuple(self.stack)))


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def image_dimensions(path):
    """Read the AVIF spatial extents from the ISO BMFF ispe box."""
    data = path.read_bytes()
    require(data[4:8] == b'ftyp' and b'avif' in data[:40], f'not an AVIF: {path.name}')
    index = data.find(b'ispe')
    require(index >= 4 and len(data) >= index+16, f'missing dimensions: {path.name}')
    size = int.from_bytes(data[index-4:index], 'big')
    require(size >= 20, f'invalid ispe box: {path.name}')
    return struct.unpack('>II', data[index+8:index+16])


def check(root):
    all_images = {p.name for p in (root/'galeria').glob('*.avif')}
    require(len(all_images) == 11, 'expected eleven portfolio screenshots')
    require((root/'.nojekyll').is_file(), 'missing .nojekyll')
    require((root/'style.css').stat().st_size > 100, 'missing or empty stylesheet')
    allowed = {'.html','.css','.avif','.svg','.xml','.nojekyll'}
    require(all(p.suffix in allowed or p.name == '.nojekyll' for p in root.rglob('*') if p.is_file()), 'unexpected file type in public site')
    for fname, lang, other in [('index.html','es','en.html'), ('en.html','en','index.html')]:
        p = Page(root/fname)
        require(not p.errors, f'{fname}: {p.errors}')
        tags = p.tags
        ids = [a['id'] for _,a,_ in tags if 'id' in a]
        require(len(ids) == len(set(ids)), f'{fname}: duplicate IDs')
        require({'main','projects','focus','approach','contact'} | CASES <= set(ids), f'{fname}: missing section or project')
        require(sum(t=='h1' for t,_,_ in tags)==1, f'{fname}: expected one h1')
        require(any(t=='html' and a.get('lang')==lang for t,a,_ in tags), f'{fname}: language mismatch')
        require(sum(t=='details' for t,_,_ in tags)==4 and sum(t=='summary' for t,_,_ in tags)==4, f'{fname}: gallery panels')
        require(not any(t in {'form','iframe','script','input','object','embed'} for t,_,_ in tags), f'{fname}: unwanted interactive or tracking element')
        require(not any(any(k.startswith('on') for k in a) for _,a,_ in tags), f'{fname}: inline event handler')
        canon = BASE if lang=='es' else BASE+'en.html'
        require(any(t=='link' and a.get('rel')=='canonical' and a.get('href')==canon for t,a,_ in tags), f'{fname}: canonical URL')
        alts = {a.get('hreflang'):a.get('href') for t,a,_ in tags if t=='link' and a.get('rel')=='alternate'}
        require(alts=={'es':BASE,'en':BASE+'en.html','x-default':BASE}, f'{fname}: alternate URLs')
        require(any(t=='a' and a.get('href')==other and 'language' in a.get('class','').split() for t,a,_ in tags), f'{fname}: language switch')
        require(any(t=='a' and a.get('href')=='mailto:arkenoproyectos@gmail.com' for t,a,_ in tags), f'{fname}: contact link')
        require(any(t=='a' and a.get('href')=='#contact' and 'btn' in a.get('class','').split() for t,a,_ in tags), f'{fname}: contact button')
        referenced=[]
        for t,a,_ in tags:
            for k in ('href','src'):
                if k not in a: continue
                url=a[k]; parts=urlsplit(url)
                if parts.scheme or parts.netloc:
                    require(parts.scheme in {'https','mailto'}, f'{fname}: unsafe URL scheme: {url}')
                    if k=='src': raise AssertionError(f'{fname}: external resource: {url}')
                    continue
                if not parts.path:
                    require(parts.fragment in ids, f'{fname}: missing anchor {url}')
                    continue
                target=(root/unquote(parts.path)).resolve()
                require(target.is_relative_to(root.resolve()) and target.is_file(), f'{fname}: missing local file {url}')
            if t=='img' and a.get('src','').startswith('galeria/'):
                path=root/a['src']; referenced.append(path.name)
                w,h=image_dimensions(path)
                require(w>=1280 and h>=700, f'{fname}: low-resolution image {path.name}')
                require(a.get('width')==str(w) and a.get('height')==str(h), f'{fname}: incorrect image dimensions {path.name}')
                require(bool(a.get('alt','').strip()), f'{fname}: missing image description {path.name}')
        require(Counter(referenced)==Counter({v:1 for v in all_images}), f'{fname}: missing or duplicate screenshots')
        print(f'PASS {fname}: structure, 4 projects, 11 images, links, language, contact, metadata and privacy checks')
    tree=ET.parse(root/'sitemap.xml'); ns={'s':'http://www.sitemaps.org/schemas/sitemap/0.9'}
    require({x.text for x in tree.findall('s:url/s:loc',ns)}=={BASE,BASE+'en.html'}, 'sitemap URL mismatch')
    print('PASS sitemap: both canonical language URLs')

if __name__=='__main__':
    check(Path(sys.argv[1] if len(sys.argv)>1 else 'docs').resolve())
