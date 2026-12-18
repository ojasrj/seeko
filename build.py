#!/usr/bin/env python3
"""Builds the revision website from the HTML pages in pages/<section>/.

To add a page: drop its .html file into a section folder (e.g. pages/usmle/16-renal-physiology.html)
and commit. The number prefix sets the order and is removed from the web address.
Everything else (hub page, flashcards, navigation, sitemap, SEO tags) is generated here.
"""
import os, re, json, html, shutil, subprocess, datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, 'dist')
SITE = (os.environ.get('SITE_URL') or os.environ.get('URL') or 'https://example.com').rstrip('/')
CFG = json.load(open(os.path.join(ROOT, 'site.json')))
META = json.load(open(os.path.join(ROOT, 'page-meta.json'))) if os.path.exists(os.path.join(ROOT, 'page-meta.json')) else {}
LINKS = json.load(open(os.path.join(ROOT, 'artifact-links.json'))) if os.path.exists(os.path.join(ROOT, 'artifact-links.json')) else {}
TODAY = datetime.date.today().isoformat()
e = html.escape
FAV = '<link rel="icon" href="/favicon.svg" type="image/svg+xml">'
FONTS = ('<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
         '<link href="https://fonts.googleapis.com/css2?family=Figtree:wght@500;700;800&family=Source+Sans+3:wght@400;600;700&display=swap" rel="stylesheet">')

NEWJS = '''<script>
{const L="ABCDE",all=document.querySelectorAll('.mcq'),ans={};
all.forEach(el=>{const k=el.dataset.q,a=+el.dataset.a,bs=[...el.querySelectorAll('button.o')],fb=el.querySelector('.fb'),rs=el.querySelector('.reset'),h=fb.querySelector('b');
bs.forEach(b=>b.addEventListener('click',()=>{const i=+b.dataset.i;bs.forEach(x=>x.disabled=true);bs[a].classList.add('right');if(i!==a)b.classList.add('wrong');
if(i===a){h.className='y';h.textContent='Correct.'}else{h.className='n';h.textContent='Not quite: the answer is '+L[a]+'.'}fb.classList.add('on');rs.hidden=false;ans[k]=i===a;upd()}));
rs.addEventListener('click',()=>{bs.forEach(x=>{x.disabled=false;x.classList.remove('right','wrong')});fb.classList.remove('on');rs.hidden=true;delete ans[k];upd()})});
function upd(){const v=Object.values(ans),s=document.getElementById('score');if(s)s.textContent='MCQs: '+v.length+' of '+all.length+' answered, '+v.filter(Boolean).length+' correct'}upd();}
</script>'''


def warn(msg):
    print('WARNING:', msg)


def js_object(txt):
    """Parse the page's JS object/array literal (Q or G) into Python."""
    try:
        r = subprocess.run(['node', '-e', 'process.stdout.write(JSON.stringify(eval("("+require("fs").readFileSync(0,"utf8")+")")))'],
                           input=txt, capture_output=True, text=True, timeout=30)
        if r.returncode == 0 and r.stdout:
            return json.loads(r.stdout)
    except Exception:
        pass
    # Fallback without node: quote bare keys like q12:
    return json.loads(re.sub(r'([{,]\s*)([A-Za-z_]\w*)\s*:', r'\1"\2":', txt))


def shuffle(k, q0, use):
    idx = list(range(len(q0[1])))
    if not use:
        return idx
    h = 0
    for c in k + q0[0]:
        h = (h * 31 + ord(c)) & 0xffffffff
    for i in range(len(idx) - 1, 0, -1):
        h ^= (h << 13) & 0xffffffff
        h ^= h >> 17
        h ^= (h << 5) & 0xffffffff
        j = h % (i + 1)
        idx[i], idx[j] = idx[j], idx[i]
    return idx


def lastmod(path):
    try:
        r = subprocess.run(['git', 'log', '-1', '--format=%cs', '--', path], cwd=ROOT, capture_output=True, text=True, timeout=10)
        if r.stdout.strip():
            return r.stdout.strip()
    except Exception:
        pass
    return TODAY


def clip(text, n=158):
    text = re.sub(r'\s+', ' ', text).strip()
    if len(text) <= n:
        return text
    cut = text[:n].rsplit(',', 1)[0].rsplit(' ', 1)[0]
    return cut.rstrip(' ,;:') + '.'


def ld(obj):
    return '<script type="application/ld+json">' + json.dumps(obj, ensure_ascii=False).replace('</', '<\\/') + '</script>\n'


# ---------- read pages ----------
sections = []
for sec in CFG['sections']:
    folder = os.path.join(ROOT, 'pages', sec['folder'])
    if not os.path.isdir(folder):
        continue
    files = sorted(f for f in os.listdir(folder) if f.endswith('.html'))
    sections.append((sec, files))
known = {s['folder'] for s in CFG['sections']}
for d in sorted(os.listdir(os.path.join(ROOT, 'pages'))):
    p = os.path.join(ROOT, 'pages', d)
    if os.path.isdir(p) and d not in known:
        warn(f'folder pages/{d} is not listed in site.json; adding it with default settings')
        sections.append(({"folder": d, "title": d.replace('-', ' ').title(), "suffix": d.replace('-', ' ').title(), "blurb": "", "footer": "", "lang": "en"},
                         sorted(f for f in os.listdir(p) if f.endswith('.html'))))

shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT)

pages = []   # metadata for all pages
for sec, files in sections:
    for fn in files:
        key = sec['folder'] + '/' + fn
        path = os.path.join(ROOT, 'pages', sec['folder'], fn)
        s = open(path, encoding='utf-8').read()
        slug = re.sub(r'^\d+[-_ ]*', '', fn[:-5]).lower()
        slug = re.sub(r'[^a-z0-9-]+', '-', slug).strip('-')
        m = META.get(key, {})
        title0 = re.search(r'<title>(.*?)</title>', s, re.S)
        title0 = html.unescape(title0.group(1).strip()) if title0 else slug.replace('-', ' ').title()
        short = m.get('short') or re.sub(r'\s*\((USMLE[^)]*)\)\s*$', '', title0)
        short = re.sub(r'\s+revision(\s+notes)?\s*$', '', short, flags=re.I).strip()
        short = short[0].upper() + short[1:]
        search = re.search(r'<meta name="claude:search" content="([^"]*)">', s)
        search = html.unescape(search.group(1)) if search else ''
        kw = m.get('keywords')
        if not kw:
            lst = search.split(':', 1)[1] if ':' in search else ''
            lst = lst.split('. ')[0]
            kw = [x.strip(' .') for x in lst.split(',') if 2 < len(x.strip()) < 60][:10]
        desc = m.get('description') or clip(f"{short} revision notes and practice MCQs for {sec['suffix']}: " + ', '.join(kw))
        lang = (re.search(r'<html lang="([^"]+)"', s) or [None, 'en'])[1]
        color = re.search(r'--rose:light-dark\((#[0-9a-fA-F]{6})', s)
        color = color.group(1) if color else '#1d5fa0'
        pages.append(dict(key=key, path=path, src=s, slug=slug, sec=sec, short=short, nav=m.get('nav') or short,
                          desc=desc, kw=kw, lang=lang, color=color, title0=title0))

slugs = [p['slug'] for p in pages]
for sl in set(slugs):
    if slugs.count(sl) > 1:
        raise SystemExit(f'Two pages would have the same address /{sl}. Rename one of the files.')

# ---------- build each page ----------
decks = {}
total = 0
for sec, files in sections:
    group = [p for p in pages if p['sec'] is sec]
    for n, p in enumerate(group):
        s = p['src']
        slug, short = p['slug'], p['short']
        cards = []
        nq = 0
        quiz = []
        if 'const Q=' in s and "<script>\n{" in s:
            js = s[s.index('const Q=') + 8:]
            end = js.index('\n};') + 2 if '\n};' in js else js.index('};') + 1
            try:
                Q = js_object(js[:end])
            except Exception as ex:
                warn(f'{p["key"]}: could not read MCQs ({ex})')
                Q = {}
            use = 'h^=h<<13' in s
            order = re.findall(r'<div class="mcq" data-q="(\w+)"></div>', s)
            for ix, k in enumerate(order):
                if k not in Q:
                    warn(f'{p["key"]}: question {k} has no definition')
                    continue
                q0 = Q[k]
                idx = shuffle(k, q0, use)
                opts = [q0[1][i] for i in idx]
                a = idx.index(q0[2])
                btns = ''.join(f'<button class="o" data-i="{i}"><span>{"ABCDE"[i]}</span><em style="font-style:normal">{e(o)}</em></button>' for i, o in enumerate(opts))
                blk = (f'<div class="mcq" data-q="{k}" data-a="{a}"><div class="lab">Question {ix+1}</div><p class="stem">{e(q0[0])}</p>{btns}'
                       f'<div class="fb"><p><b></b> <span class="ex">{e(q0[3])}</span></p></div><button class="reset" hidden>Try again</button></div>')
                s = s.replace(f'<div class="mcq" data-q="{k}"></div>', blk, 1)
                quiz.append({"@type": "Question", "eduQuestionType": "Multiple choice", "learningResourceType": "Practice problem", "name": q0[0], "text": q0[0],
                             "suggestedAnswer": [{"@type": "Answer", "position": i, "text": o} for i, o in enumerate(opts) if i != a],
                             "acceptedAnswer": {"@type": "Answer", "position": a, "text": opts[a], "answerExplanation": {"@type": "Comment", "text": q0[3]}}})
                cards.append({"t": "q", "f": q0[0], "o": opts, "a": a, "x": q0[3]})
                nq += 1
            G = []
            if 'const G=' in s:
                g = s[s.index('const G=') + 8:]
                g = g[:g.index(']];') + 2]
                try:
                    G = js_object(g)
                except Exception as ex:
                    warn(f'{p["key"]}: could not read glossary ({ex})')
            rows = ''.join(f'<tr><td><b>{e(t)}</b></td><td>{e(d)}</td></tr>' for t, d in G)
            s = s.replace('<tbody id="gl"></tbody>', f'<tbody id="gl">{rows}</tbody>')
            cards = [{"t": "g", "f": t, "b": d} for t, d in G] + cards
            s = s[:s.index('<script>\n{')] + NEWJS + '\n</body>\n</html>\n'
            s = re.sub(r'<div class="score" id="score">[^<]*</div>', f'<div class="score" id="score">MCQs: 0 of {nq} answered, 0 correct</div>', s)
        total += nq
        p['nq'], p['ncards'] = nq, len(cards)
        if cards:
            decks[slug] = {"name": short, "section": sec['title'], "color": p['color'], "cards": cards}

        # internal links: artifact URLs -> site pages
        def relink(mo):
            aid = mo.group(1)
            if aid in LINKS:
                return f'href="/{LINKS[aid]}"'
            return 'data-unlinked="1"'
        s = re.sub(r'href="https://claude\.ai/(?:code/)?artifact/([A-Za-z0-9-]+)"(?: target="_blank")?(?: rel="noopener")?', relink, s)
        s = re.sub(r'<a data-unlinked="1"[^>]*>(.*?)</a>', r'\1', s, flags=re.S)

        title = f"{short}: Revision Notes and MCQs | {sec['suffix']}"
        url = f'{SITE}/{slug}'
        locale = 'en_GB' if p['lang'].lower().endswith('gb') else 'en_US'
        jl = [{"@context": "https://schema.org", "@type": "LearningResource", "name": f'{short} revision notes and MCQs', "description": p['desc'], "url": url,
               "inLanguage": p['lang'], "educationalLevel": "Undergraduate medicine", "learningResourceType": ["Revision notes", "Practice questions", "Flashcards"],
               "audience": {"@type": "EducationalAudience", "educationalRole": "student"}, "keywords": ", ".join(p['kw']), "teaches": p['kw'],
               "isAccessibleForFree": True, "dateModified": lastmod(p['path']), "isPartOf": {"@type": "WebSite", "name": CFG['name'], "url": SITE + "/"}},
              {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                  {"@type": "ListItem", "position": 1, "name": CFG['name'], "item": SITE + "/"},
                  {"@type": "ListItem", "position": 2, "name": sec['title'], "item": f'{SITE}/#{sec["folder"]}'},
                  {"@type": "ListItem", "position": 3, "name": p['nav'], "item": url}]}]
        if quiz:
            jl.append({"@context": "https://schema.org", "@type": "Quiz", "name": f'{short} practice MCQs', "about": {"@type": "Thing", "name": short},
                       "educationalLevel": "Undergraduate medicine", "inLanguage": p['lang'], "hasPart": quiz})
        head = (f'<title>{e(title)}</title>\n<meta name="description" content="{e(p["desc"])}">\n<meta name="keywords" content="{e(", ".join(p["kw"]))}">\n'
                f'<link rel="canonical" href="{url}">\n<meta name="robots" content="index, follow, max-snippet:-1">\n{FAV}\n<meta name="theme-color" content="{p["color"]}">\n'
                f'<meta property="og:type" content="article">\n<meta property="og:site_name" content="{e(CFG["name"])}">\n<meta property="og:title" content="{e(title)}">\n'
                f'<meta property="og:description" content="{e(p["desc"])}">\n<meta property="og:url" content="{url}">\n<meta property="og:locale" content="{locale}">\n'
                f'<meta name="twitter:card" content="summary">\n<meta name="twitter:title" content="{e(title)}">\n<meta name="twitter:description" content="{e(p["desc"])}">\n'
                + ''.join(ld(x) for x in jl))
        if re.search(r'<title>.*?</title>', s, re.S):
            s = re.sub(r'<title>.*?</title>\n?', lambda _: head, s, count=1, flags=re.S)
        else:
            s = s.replace('</head>', head + '</head>', 1)
        s = re.sub(r'<meta name="claude:[^"]*" content="[^"]*">\n?', '', s)
        fc = f'<a href="/flashcards?deck={slug}"><b>Flashcards</b></a>' if cards else ''
        if '<nav class="top" aria-label="Sections"><div class="scroll">' in s:
            s = s.replace('<nav class="top" aria-label="Sections"><div class="scroll">',
                          f'<nav class="top" aria-label="Sections"><div class="scroll"><a href="/"><b>All topics</b></a>{fc}', 1)
        prev = group[n - 1] if n > 0 else None
        nxt = group[n + 1] if n < len(group) - 1 else None
        pn = ''.join([f'<a href="/{prev["slug"]}" rel="prev">Previous: {e(prev["nav"])}</a>' if prev else '<span></span>',
                      f'<a href="/{nxt["slug"]}" rel="next">Next: {e(nxt["nav"])}</a>' if nxt else ''])
        fcbox = (f'<div style="max-width:1240px;margin:24px auto 0;padding:0 16px"><a href="/flashcards?deck={slug}" '
                 f'style="display:block;text-align:center;padding:16px;border-radius:14px;background:{p["color"]};color:#fff;font:700 18px Figtree,sans-serif;text-decoration:none">'
                 f'Revise this topic with {len(cards)} flashcards</a></div>') if cards else ''
        foot = (fcbox + f'<nav aria-label="Topic navigation" style="max-width:1240px;margin:24px auto 0;padding:0 16px;display:flex;flex-wrap:wrap;gap:12px;justify-content:space-between;font:600 16px Figtree,sans-serif">{pn}</nav>'
                f'<footer style="max-width:1240px;margin:24px auto 0;padding:24px 16px 40px;color:var(--mut);font-size:14px;border-top:1px solid var(--line)">'
                f'<p><a href="/">All revision topics</a> · <a href="/flashcards">All flashcards</a></p><p>{sec["footer"]}</p></footer>')
        s = s.replace('</main>', '</main>\n' + foot, 1) if '</main>' in s else s.replace('</body>', foot + '</body>', 1)
        if 'claude' in s.lower():
            warn(f'{p["key"]}: still mentions "claude" somewhere; check the page')
        open(os.path.join(OUT, slug + '.html'), 'w', encoding='utf-8').write(s)

# ---------- hub ----------
BASECSS = '''
:root{color-scheme:light dark;--bg:light-dark(#ffffff,#10161c);--ink:light-dark(#18222c,#eaf1f7);--mut:light-dark(#4f5d6a,#a9b8c6);--line:light-dark(#dbe5ee,#2a3845);--card:light-dark(#f5f9fc,#16202a);--acc:light-dark(#1d5fa0,#7db7ef)}
*{box-sizing:border-box;min-width:0}body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.6 "Source Sans 3",system-ui,sans-serif}
a{color:var(--acc)}header.h{background:linear-gradient(135deg,#7a1f45 0%,#1d5fa0 55%,#18794e 100%);color:#fff;padding:44px 16px 36px}header.h>div{max-width:1240px;margin:0 auto}
header.h a{color:#fff}header.h a.btn{color:#18222c}h1{font:800 clamp(32px,5vw,50px)/1.05 Figtree,sans-serif;margin:0 0 12px}header.h p{max-width:72ch;margin:0 0 10px}
main{max-width:1240px;margin:0 auto;padding:28px 16px}footer{max-width:1240px;margin:0 auto;padding:0 16px 40px;color:var(--mut);font-size:14px}
.btn{display:inline-block;background:#fff;color:#18222c;font:700 16px Figtree,sans-serif;padding:10px 18px;border-radius:999px;text-decoration:none;margin-top:6px}
'''
hubsec = ''
items = []
for sec, files in sections:
    group = [p for p in pages if p['sec'] is sec]
    if not group:
        continue
    cards_html = ''.join(
        f'<li><a class="card" href="/{p["slug"]}" style="--c:{p["color"]}"><h3>{e(p["nav"])}</h3><p>{e(p["desc"])}</p>'
        f'<span>{p["nq"]} MCQs · {p["ncards"]} flashcards</span></a></li>' for p in group)
    hubsec += (f'<section id="{sec["folder"]}"><h2>{e(sec["title"])}</h2><p class="blurb">{sec.get("blurb", "")}</p>'
               f'<p><a href="/flashcards?section={e(sec["folder"])}">Flashcards for all {e(sec["title"])} topics</a></p><ul class="grid">{cards_html}</ul></section>')
    items += group
ncards = sum(p['ncards'] for p in pages)
hubdesc = clip(f'{CFG["description"]} {len(pages)} topics, {total} MCQs and {ncards} flashcards.', 160)
jl = [{"@context": "https://schema.org", "@type": "WebSite", "name": CFG['name'], "url": SITE + "/", "description": hubdesc},
      {"@context": "https://schema.org", "@type": "ItemList", "name": CFG['name'] + " topics",
       "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": f'{SITE}/{p["slug"]}', "name": p['short']} for i, p in enumerate(items)]}]
hub = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(CFG["name"])}: {len(pages)} Topics, {total} MCQs and Flashcards</title>
<meta name="description" content="{e(hubdesc)}"><link rel="canonical" href="{SITE}/"><meta name="robots" content="index, follow, max-snippet:-1">{FAV}
<meta property="og:type" content="website"><meta property="og:site_name" content="{e(CFG["name"])}"><meta property="og:title" content="{e(CFG["name"])}"><meta property="og:description" content="{e(hubdesc)}"><meta property="og:url" content="{SITE}/">
<meta name="twitter:card" content="summary">{''.join(ld(x) for x in jl)}{FONTS}
<style>{BASECSS}
section{{margin-bottom:44px}}section h2{{font:800 30px Figtree,sans-serif;margin:0 0 4px}}.blurb{{color:var(--mut);max-width:80ch;margin:0 0 6px}}
.grid{{list-style:none;margin:14px 0 0;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,290px),1fr));gap:16px}}
.card{{display:block;height:100%;text-decoration:none;color:var(--ink);background:var(--card);border:1px solid var(--line);border-top:5px solid var(--c);border-radius:16px;padding:16px 20px}}
.card:hover,.card:focus-visible{{border-color:var(--c);outline:none}}.card h3{{font:700 20px/1.2 Figtree,sans-serif;color:var(--c);margin:0 0 6px}}
@media (prefers-color-scheme:dark){{.card h3{{filter:brightness(1.6)}}}}
.card p{{margin:0 0 10px;color:var(--mut);font-size:15px}}.card span{{font:700 13px Figtree,sans-serif;color:var(--mut)}}
</style></head><body>
<header class="h"><div><h1>{e(CFG["name"])}</h1><p>{CFG["intro"]}</p><p>{len(pages)} topics · {total} practice MCQs with explanations · {ncards} flashcards</p>
<a class="btn" href="/flashcards">Start flashcards</a></div></header>
<main>{hubsec}</main><footer>{CFG["footer"]}</footer></body></html>'''
open(os.path.join(OUT, 'index.html'), 'w', encoding='utf-8').write(hub)

# ---------- flashcards ----------
json.dump(decks, open(os.path.join(OUT, 'decks.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
secmap = {sec['folder']: [p['slug'] for p in pages if p['sec'] is sec and p['slug'] in decks] for sec, _ in sections}
fcdesc = f'Free interactive medical flashcards with spaced repetition: {ncards} cards built from {len(decks)} revision topics, covering key terms and practice questions.'
fc = open(os.path.join(ROOT, 'flashcards_template.html'), encoding='utf-8').read()
fc = (fc.replace('{{BASECSS}}', BASECSS).replace('{{FONTS}}', FONTS).replace('{{FAV}}', FAV).replace('{{SITE}}', SITE)
        .replace('{{NAME}}', e(CFG['name'])).replace('{{DESC}}', e(fcdesc)).replace('{{SECTIONS}}', json.dumps(
            [{"folder": s['folder'], "title": s['title'], "decks": secmap.get(s['folder'], [])} for s, _ in sections])))
open(os.path.join(OUT, 'flashcards.html'), 'w', encoding='utf-8').write(fc)

# ---------- misc ----------
open(os.path.join(OUT, 'favicon.svg'), 'w').write('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7a1f45"/><stop offset=".55" stop-color="#1d5fa0"/><stop offset="1" stop-color="#18794e"/></linearGradient></defs><rect width="64" height="64" rx="14" fill="url(#g)"/><text x="32" y="43" font-family="Arial,sans-serif" font-size="28" font-weight="700" fill="#fff" text-anchor="middle">' + e(CFG.get('favicon_text', 'MR')) + '</text></svg>')
urls = [('', TODAY), ('flashcards', TODAY)] + [(p['slug'], lastmod(p['path'])) for p in pages]
open(os.path.join(OUT, 'sitemap.xml'), 'w').write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                                   + ''.join(f'<url><loc>{SITE}/{u}</loc><lastmod>{d}</lastmod></url>\n' for u, d in urls) + '</urlset>\n')
open(os.path.join(OUT, 'robots.txt'), 'w').write(f'User-agent: *\nAllow: /\n\nSitemap: {SITE}/sitemap.xml\n')
open(os.path.join(OUT, '404.html'), 'w').write(f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Page not found</title><meta name="robots" content="noindex">{FAV}</head><body style="font:18px/1.6 system-ui,sans-serif;max-width:60ch;margin:15vh auto;padding:0 16px"><h1>Page not found</h1><p><a href="/">Go to all revision topics</a></p></body></html>')
print(f'Built {len(pages)} pages, {total} MCQs, {ncards} flashcards for {SITE}')
