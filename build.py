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
TOPICS = json.load(open(os.path.join(ROOT, 'topics.json'))) if os.path.exists(os.path.join(ROOT, 'topics.json')) else {}
TODAY = datetime.date.today().isoformat()
e = html.escape
NOTESW = open(os.path.join(ROOT, 'notes_widget.html'), encoding='utf-8').read()
OFFZIP = 'revision-notes-offline.zip'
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
BYSLUG = {p['slug']: p for p in pages}
for p in pages:
    p['gl'] = []
    p['children'] = []
for p in pages:
    par = TOPICS.get('parents', {}).get(p['slug'])
    if par and par not in BYSLUG:
        warn(f'topics.json: parent page {par} for {p["slug"]} does not exist')
    p['parent'] = BYSLUG.get(par) if par else None
    if p['parent']:
        p['parent']['children'].append(p)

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
            p['gl'] = [t for t, d in G]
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
        s = re.sub(r'href=\\"https://claude\.ai/(?:code/)?artifact/([A-Za-z0-9-]+)\\"(?: target=\\"_blank\\")?(?: rel=\\"noopener\\")?', lambda mo: ('href=\\"/' + LINKS[mo.group(1)] + '\\"') if mo.group(1) in LINKS else '', s)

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
                  ] + ([{"@type": "ListItem", "position": 3, "name": p['parent']['nav'], "item": f'{SITE}/{p["parent"]["slug"]}'}] if p['parent'] else [])
                  + [{"@type": "ListItem", "position": 4 if p['parent'] else 3, "name": p['nav'], "item": url}]}]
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
                          f'<nav class="top" aria-label="Sections"><div class="scroll"><a href="/"><b>All topics</b></a>'
                          + (f'<a href="/{p["parent"]["slug"]}"><b>Main topic: {e(p["parent"]["nav"])}</b></a>' if p['parent'] else '') + fc, 1)
        prev = group[n - 1] if n > 0 else None
        nxt = group[n + 1] if n < len(group) - 1 else None
        pn = ''.join([f'<a href="/{prev["slug"]}" rel="prev">Previous: {e(prev["nav"])}</a>' if prev else '<span></span>',
                      f'<a href="/{nxt["slug"]}" rel="next">Next: {e(nxt["nav"])}</a>' if nxt else ''])
        fcbox = (f'<div style="max-width:1240px;margin:24px auto 0;padding:0 16px"><a href="/flashcards?deck={slug}" '
                 f'style="display:block;text-align:center;padding:16px;border-radius:14px;background:{p["color"]};color:#fff;font:700 18px Figtree,sans-serif;text-decoration:none">'
                 f'Revise this topic with {len(cards)} flashcards</a></div>') if cards else ''
        fam = ''
        if p['parent']:
            par = p['parent']
            sibs = ''.join(f'<a href="/{c["slug"]}" style="display:inline-block;margin:4px 6px 0 0;padding:6px 12px;border-radius:999px;border:1px solid var(--line);text-decoration:none;font-weight:600{";background:var(--line)" if c is p else ""}">{e(c["nav"])}</a>' for c in par['children'])
            fam = (f'<div style="max-width:1240px;margin:24px auto 0;padding:0 16px"><div style="border:1px solid var(--line);border-left:6px solid {par["color"]};border-radius:14px;padding:16px 20px">'
                   f'<p style="margin:0 0 4px;font:700 13px Figtree,sans-serif;letter-spacing:.06em;text-transform:uppercase;color:var(--mut)">Deep dive</p>'
                   f'<p style="margin:0 0 8px">This page expands one part of <a href="/{par["slug"]}"><b>{e(par["nav"])}</b></a>. Other deep dives for that topic:</p>{sibs}</div></div>')
        elif p['children']:
            kids = ''.join(f'<a href="/{c["slug"]}" style="display:block;padding:12px 16px;border-radius:12px;border:1px solid var(--line);text-decoration:none;color:inherit"><b style="color:{p["color"]}">{e(c["nav"])}</b><br><span style="color:var(--mut);font-size:15px">{e(clip(c["desc"], 110))}</span></a>' for c in p['children'])
            fam = (f'<div style="max-width:1240px;margin:24px auto 0;padding:0 16px"><h2 style="font:800 24px Figtree,sans-serif;margin:0 0 10px">Deep dives for this topic</h2>'
                   f'<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,260px),1fr));gap:12px">{kids}</div></div>')
        visit = ('<script>try{const v=JSON.parse(localStorage.getItem("visited")||"{}");v[' + json.dumps(slug) + ']=Date.now();localStorage.setItem("visited",JSON.stringify(v));'
                 'localStorage.setItem("lastPage",JSON.stringify({s:' + json.dumps(slug) + ',t:' + json.dumps(p['nav']) + '}))}catch(_){}</script>')
        foot = (fam + fcbox + f'<nav aria-label="Topic navigation" style="max-width:1240px;margin:24px auto 0;padding:0 16px;display:flex;flex-wrap:wrap;gap:12px;justify-content:space-between;font:600 16px Figtree,sans-serif">{pn}</nav>'
                f'<footer style="max-width:1240px;margin:24px auto 0;padding:24px 16px 40px;color:var(--mut);font-size:14px;border-top:1px solid var(--line)">'
                f'<p><a href="/">All revision topics</a> · <a href="/flashcards">All flashcards</a> · <a href="/notes">My notes</a> · <a href="/{OFFZIP}" download data-online>Download the whole site for offline use</a> · <a href="/{slug}.html" download="{slug}.html" data-online>Download this page</a></p><p>{sec["footer"]}</p></footer>' + visit)
        s = s.replace('</main>', '</main>\n' + foot, 1) if '</main>' in s else s.replace('</body>', foot + '</body>', 1)
        if 'claude' in s.lower():
            warn(f'{p["key"]}: still mentions "claude" somewhere; check the page')
        mn = '<script>window.MN=' + json.dumps({'slug': slug, 'title': p['nav'], 'color': p['color']}) + '</script>' + NOTESW
        i = s.rfind('</body>')
        s = s[:i] + mn + s[i:] if i > -1 else s + mn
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
ICONS = {
    'heart': '<path d="M12 20s-7-4.4-9-8.8A4.8 4.8 0 0 1 12 7a4.8 4.8 0 0 1 9 4.2C19 15.6 12 20 12 20z"/>',
    'lungs': '<path d="M12 3v9M12 12c-1.6 0-2.7.8-3.5 2M12 12c1.6 0 2.7.8 3.5 2"/><path d="M8.5 6.5C5 7.5 3 13 3 17c0 2 1.2 3 3 3s3-1.2 3-3V8c0-.9-.2-1.5-.5-1.5zM15.5 6.5C19 7.5 21 13 21 17c0 2-1.2 3-3 3s-3-1.2-3-3V8c0-.9.2-1.5.5-1.5z"/>',
    'kidney': '<path d="M15 3.5c-4.4 0-7.5 3.8-7.5 8.5s3.1 8.5 7.5 8.5c2.7 0 4-1.8 4-3.8 0-1.6-1.6-2.6-1.6-4.7s1.6-3.1 1.6-4.7c0-2-1.4-3.8-4-3.8z"/><path d="M7.5 12H3"/>',
    'gland': '<path d="M12 6v12"/><path d="M12 9c-1.5-4-8-4.5-8 1.5 0 4.5 4 8 8 4M12 9c1.5-4 8-4.5 8 1.5 0 4.5-4 8-8 4"/>',
    'repro': '<circle cx="12" cy="9" r="5"/><path d="M12 14v7M9 18h6"/>',
    'stomach': '<path d="M9 3v4c0 2.2-4 3.4-4 8.2C5 19 8 21 12.5 21S20 18.4 20 15.4c0-2.8-2.8-3.4-4.6-1.6-1.4 1.4-3.4.6-3.4-1.6V3"/>',
    'brain': '<path d="M9.5 4A2.5 2.5 0 0 0 7 6.5 3 3 0 0 0 4.5 11a3 3 0 0 0 1 4.5A3 3 0 0 0 9.5 20 2.5 2.5 0 0 0 12 18V6.5A2.5 2.5 0 0 0 9.5 4zM14.5 4A2.5 2.5 0 0 1 17 6.5a3 3 0 0 1 2.5 4.5 3 3 0 0 1-1 4.5 3 3 0 0 1-4 4.5A2.5 2.5 0 0 1 12 18"/>',
    'people': '<circle cx="9" cy="8" r="3.2"/><path d="M3 20c0-3.3 2.7-5.5 6-5.5s6 2.2 6 5.5"/><circle cx="17" cy="9" r="2.4"/><path d="M16 14.6c3 0 5 1.8 5 4.4"/>',
    'drop': '<path d="M12 3s-6.5 7.2-6.5 11.5a6.5 6.5 0 0 0 13 0C18.5 10.2 12 3 12 3z"/>',
    'bug': '<rect x="8" y="8" width="8" height="12" rx="4"/><path d="M9.5 8.5a2.5 2.5 0 0 1 5 0M4 12h4M16 12h4M4.5 18l3.5-1.6M19.5 18 16 16.4M5.5 6.5 8.5 9M18.5 6.5 15.5 9"/>',
    'dna': '<path d="M7 3c0 5.5 10 6.5 10 9s-10 3.5-10 9M17 3c0 5.5-10 6.5-10 9s10 3.5 10 9M8.5 6.5h7M8.5 17.5h7"/>',
    'chart': '<path d="M3 20h18M6 20v-7M11 20V5M16 20v-10"/>',
    'pill': '<path d="M4.6 13.4 13.4 4.6a4.24 4.24 0 0 1 6 6l-8.8 8.8a4.24 4.24 0 0 1-6-6zM9 9l6 6"/>',
    'bone': '<path d="M17 10c.7-.7 1.69 0 2.5 0a2.5 2.5 0 1 0 0-5 .5.5 0 0 1-.5-.5 2.5 2.5 0 1 0-5 0c0 .81.7 1.8 0 2.5l-7 7c-.7.7-1.69 0-2.5 0a2.5 2.5 0 0 0 0 5c.28 0 .5.22.5.5a2.5 2.5 0 1 0 5 0c0-.81-.7-1.8 0-2.5Z"/>',
    'book': '<path d="M4 5a2 2 0 0 1 2-2h14v16H6a2 2 0 0 0-2 2zM4 21V5"/>',
}


def icon(n, size=26):
    return (f'<svg viewBox="0 0 24 24" width="{size}" height="{size}" fill="none" stroke="currentColor" stroke-width="1.8" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICONS.get(n, ICONS["book"])}</svg>')


def pcard(p, deep=False):
    tag = '<span class="tag">Deep dive</span>' if deep else ''
    return (f'<a class="pc{" deep" if deep else ""}" href="/{p["slug"]}" data-slug="{p["slug"]}" style="--c:{p["color"]}">{tag}<b>{e(p["nav"])}</b>'
            f'<span class="d">{e(clip(p["desc"], 175))}</span><span class="m">{p["nq"]} MCQs, {p["ncards"]} flashcards<i class="ok">✓ read</i></span></a>')


def group_html(vid, g):
    shown = []
    for sl in g['pages']:
        if sl in BYSLUG:
            shown.append(BYSLUG[sl])
        else:
            warn(f'topics.json: no page called {sl}')
    items, allp = '', []
    for p in shown:
        allp.append(p)
        inner = ''
        if p['children']:
            inner = '<div class="kids"><span class="kl">Deep dives</span>' + ''.join(pcard(c, True) for c in p['children']) + '</div>'
            allp += p['children']
        items += f'<li{" class=wide" if p["children"] else ""}>{pcard(p, bool(p["parent"]))}{inner}</li>'
    items += ''.join(f'<li class="soon"><span>{e(x)}</span><small>Coming soon</small></li>' for x in g.get('soon', []))
    nq = sum(p['nq'] for p in allp)
    nc = sum(p['ncards'] for p in allp)
    pid = f'{vid}-{g["id"]}'
    deckq = ','.join(p['slug'] for p in allp if p['slug'] in decks)
    n = len(allp)
    tn = f'{n} page{"s" if n != 1 else ""}, {nq} MCQs' if n else 'Coming soon'
    tile = (f'<a class="tile{" empty" if not n else ""}" href="#{pid}" data-p="{pid}" data-slugs="{" ".join(p["slug"] for p in allp)}" style="--c:{g["color"]}">'
            f'<span class="ic">{icon(g.get("icon"))}</span><span class="tt">{e(g["title"])}</span>'
            f'<span class="tn">{tn}</span><span class="bar"><span></span></span></a>')
    fcb = f'<a class="fcb" href="/flashcards?decks={deckq}">{nc} flashcards for this set</a>' if deckq else ''
    panel = (f'<div class="panel" id="{pid}" style="--c:{g["color"]}"><div class="ph"><span class="ic big">{icon(g.get("icon"), 32)}</span>'
             f'<div><h3>{e(g["title"])}</h3><p>{e(g.get("blurb", ""))}</p></div>{fcb}</div><ul class="plist">{items}</ul></div>')
    return tile, panel, allp


HUBCSS = '''
[hidden]{display:none!important}
.hs{position:relative;max-width:660px;margin:20px 0 8px}.hs svg{position:absolute;left:16px;top:50%;transform:translateY(-50%);color:#4f5d6a}
#q{width:100%;font:600 18px "Source Sans 3",system-ui,sans-serif;padding:15px 18px 15px 48px;border-radius:14px;border:0;background:#fff;color:#18222c;box-shadow:0 8px 30px rgba(0,0,0,.18)}
#q:focus{outline:3px solid #ffd479}
#res{position:absolute;top:100%;left:0;right:0;background:var(--bg);color:var(--ink);border-radius:14px;box-shadow:0 14px 40px rgba(0,0,0,.28);margin-top:8px;overflow:hidden;z-index:9}
#res a{display:block;padding:11px 16px;text-decoration:none;color:var(--ink);border-top:1px solid var(--line)}#res a:first-child{border-top:0}
#res a b{color:var(--c)}#res a small{display:block;color:var(--mut);font-size:14px}#res a.on,#res a:hover{background:var(--card)}
.hb{display:flex;flex-wrap:wrap;gap:10px;align-items:center}.ghost{display:inline-block;margin-top:6px;padding:10px 18px;border-radius:999px;border:2px solid rgba(255,255,255,.7);color:#fff;text-decoration:none;font:700 16px Figtree,sans-serif}
.sh{display:flex;flex-wrap:wrap;align-items:end;justify-content:space-between;gap:10px}.sh h2{font:800 34px Figtree,sans-serif;margin:0}.blurb{color:var(--mut);max-width:80ch;margin:4px 0 0}
.tabs{display:inline-flex;background:var(--card);border:1px solid var(--line);border-radius:999px;padding:4px}
.tabs button{font:700 15px Figtree,sans-serif;border:0;background:none;color:var(--mut);padding:9px 18px;border-radius:999px;cursor:pointer}
.tabs button[aria-selected=true]{background:var(--acc);color:#fff}@media (prefers-color-scheme:dark){.tabs button[aria-selected=true]{color:#10161c}}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(46%,156px),1fr));gap:12px;margin-top:18px}
.tile{display:flex;flex-direction:column;gap:3px;padding:14px;border-radius:18px;background:var(--card);border:1px solid var(--line);text-decoration:none;color:var(--ink);transition:transform .15s,box-shadow .15s,background .15s}
.tile:hover{transform:translateY(-3px);box-shadow:0 10px 24px rgba(0,0,0,.1);border-color:var(--c)}
.tile .ic{width:46px;height:46px;border-radius:14px;display:grid;place-items:center;background:color-mix(in srgb,var(--c) 15%,transparent);color:var(--c);margin-bottom:6px}
.tt{font:700 16px/1.2 Figtree,sans-serif}.tn{font:600 13px Figtree,sans-serif;color:var(--mut)}
.bar{height:5px;border-radius:9px;background:var(--line);margin-top:8px;overflow:hidden}.bar span{display:block;height:100%;width:0;background:var(--c);transition:width .4s}
.tile.empty{opacity:.7;border-style:dashed}.tile.on{background:var(--c);border-color:var(--c);color:#fff;box-shadow:0 10px 26px color-mix(in srgb,var(--c) 40%,transparent)}
.tile.on .ic{background:rgba(255,255,255,.22);color:#fff}.tile.on .tn{color:rgba(255,255,255,.88)}.tile.on .bar{background:rgba(255,255,255,.3)}.tile.on .bar span{background:#fff}
@media (prefers-color-scheme:dark){.tile .ic,.pc b,.tag{filter:brightness(1.55)}.tile.on .ic{filter:none}}
.panel{margin-top:18px;border:1px solid var(--line);border-top:6px solid var(--c);border-radius:20px;padding:20px;scroll-margin-top:16px}
.ph{display:flex;gap:16px;align-items:center;flex-wrap:wrap}.ph>div{flex:1 1 260px}.ph h3{font:800 28px/1.1 Figtree,sans-serif;margin:0}.ph p{margin:4px 0 0;color:var(--mut)}
.ic.big{width:60px;height:60px;border-radius:18px;display:grid;place-items:center;background:var(--c);color:#fff;flex:none}
.fcb{background:var(--c);color:#fff;text-decoration:none;font:700 15px Figtree,sans-serif;padding:10px 18px;border-radius:999px}
.plist{list-style:none;padding:0;margin:18px 0 0;display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,330px),1fr));gap:14px}
.plist li.wide{grid-column:1/-1}
.pc{display:block;text-decoration:none;color:var(--ink);background:var(--card);border:1px solid var(--line);border-left:6px solid var(--c);border-radius:14px;padding:14px 16px;transition:border-color .15s}
.pc:hover{border-color:var(--c)}.pc b{display:block;font:700 19px/1.25 Figtree,sans-serif;color:var(--c)}
.pc .d{display:block;color:var(--mut);font-size:15px;margin:4px 0 6px}.pc .m{font:700 13px Figtree,sans-serif;color:var(--mut)}
.pc .ok{display:none;font-style:normal;margin-left:10px;color:#18794e}.pc.done .ok{display:inline}
.kids{margin:10px 0 0 22px;padding:4px 0 0 18px;border-left:3px dashed color-mix(in srgb,var(--c) 50%,transparent);display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,260px),1fr));gap:10px;position:relative}
.kl{grid-column:1/-1;font:700 12px Figtree,sans-serif;letter-spacing:.08em;text-transform:uppercase;color:var(--mut)}
.pc.deep{background:var(--bg);border-left-width:4px;padding:10px 14px}.pc.deep b{font-size:16px}.pc.deep .d{font-size:14px}
.tag{display:inline-block;font:700 11px Figtree,sans-serif;letter-spacing:.07em;text-transform:uppercase;background:color-mix(in srgb,var(--c) 14%,transparent);color:var(--c);padding:2px 9px;border-radius:999px;margin-bottom:5px}
.soon{border:2px dashed var(--line);border-radius:14px;padding:14px 16px;color:var(--mut);display:flex;flex-direction:column;justify-content:center;min-height:90px}.soon span{font:700 17px Figtree,sans-serif}.soon small{font-weight:600}
.lab{margin-top:56px;padding-top:28px;border-top:1px solid var(--line)}.lab h2{font:800 26px Figtree,sans-serif;margin:0}
.lgrid{list-style:none;margin:14px 0 0;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,240px),1fr));gap:10px}
.lgrid a{display:block;text-decoration:none;color:var(--ink);background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 14px}
.lgrid a b{display:block;color:var(--c);font:700 16px/1.25 Figtree,sans-serif}.lgrid a span{font:600 13px Figtree,sans-serif;color:var(--mut)}
@media (prefers-color-scheme:dark){.lgrid a b{filter:brightness(1.6)}}
'''

HUBJS = '''<script>
(()=>{const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)],esc=s=>s.replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
let vis={};try{vis=JSON.parse(localStorage.getItem('visited')||'{}')}catch(_){}
$$('.pc').forEach(a=>{if(vis[a.dataset.slug])a.classList.add('done')});
$$('.tile').forEach(t=>{const sl=t.dataset.slugs.split(' ').filter(Boolean);if(!sl.length)return;const n=sl.filter(s=>vis[s]).length;t.querySelector('.bar span').style.width=(100*n/sl.length)+'%';if(n)t.querySelector('.tn').textContent+=', '+n+' read'});
try{const lp=JSON.parse(localStorage.getItem('lastPage')||'null');if(lp){const c=$('#cont');c.href='/'+lp.s;c.textContent='Continue: '+lp.t;c.hidden=false}}catch(_){}
const views=$$('.view');
function show(pid,scroll){const v=pid.split('-')[0],view=views.find(x=>x.dataset.v===v);if(!view)return;
 $$('.tabs button').forEach(b=>b.setAttribute('aria-selected',String(b.dataset.v===v)));views.forEach(x=>x.hidden=x!==view);
 view.querySelectorAll('.panel').forEach(p=>p.hidden=p.id!==pid);view.querySelectorAll('.tile').forEach(t=>t.classList.toggle('on',t.dataset.p===pid));
 if(scroll){const p=document.getElementById(pid),r=p.getBoundingClientRect();if(r.top>innerHeight*.7||r.top<0)p.scrollIntoView({behavior:'smooth',block:'start'})}}
$$('.tile').forEach(t=>t.addEventListener('click',ev=>{ev.preventDefault();show(t.dataset.p,true);history.replaceState(null,'','#'+t.dataset.p)}));
$$('.tabs button').forEach(b=>b.addEventListener('click',()=>{const f=views.find(x=>x.dataset.v===b.dataset.v).querySelector('.tile');show(f.dataset.p);history.replaceState(null,'','#'+f.dataset.p)}));
if($('.tile')){const h=decodeURIComponent(location.hash.slice(1)),el=h&&document.getElementById(h);show(el&&el.classList.contains('panel')?h:$('.tile').dataset.p)}
const IDX=JSON.parse($('#idx').textContent),q=$('#q'),res=$('#res');let sel=0,hits=[];
function run(){const raw=q.value.trim().toLowerCase(),tk=raw.split(/\\s+/).filter(Boolean);if(raw.length<2){res.hidden=true;return}
 hits=[];IDX.forEach(p=>{const t=p.t.toLowerCase(),all=[p.t,...p.g,...p.k].join(' | ').toLowerCase();if(!tk.every(w=>all.includes(w)))return;
  let sc=tk.every(w=>t.includes(w))?100:0,why='';const g=p.g.find(x=>x.toLowerCase().includes(raw))||p.g.find(x=>x.toLowerCase().includes(tk[0]));const k=p.k.find(x=>x.toLowerCase().includes(raw))||p.k.find(x=>x.toLowerCase().includes(tk[0]));
  if(g){sc=Math.max(sc,g.toLowerCase().includes(raw)?70:50);why=g}else if(k){sc=Math.max(sc,k.toLowerCase().includes(raw)?45:30);why=k}else sc=Math.max(sc,20);hits.push({p,sc,why})});
 hits.sort((a,b)=>b.sc-a.sc);hits=hits.slice(0,8);sel=0;
 res.innerHTML=hits.length?hits.map((h,i)=>'<a href="/'+h.p.s+'" style="--c:'+h.p.c+'" class="'+(i?'':'on')+'"><b>'+esc(h.p.t)+'</b><small>'+esc(h.p.x)+(h.why?': '+esc(h.why):'')+'</small></a>').join(''):'<p style="padding:12px 16px;margin:0;color:var(--mut)">Nothing matches yet. Try a broader word.</p>';res.hidden=false}
q.addEventListener('input',run);q.addEventListener('focus',run);
q.addEventListener('keydown',ev=>{const as=[...res.querySelectorAll('a')];if(!as.length)return;
 if(ev.key==='ArrowDown'||ev.key==='ArrowUp'){ev.preventDefault();sel=(sel+(ev.key==='ArrowDown'?1:as.length-1))%as.length;as.forEach((a,i)=>a.classList.toggle('on',i===sel))}
 else if(ev.key==='Enter'){ev.preventDefault();location.href=as[sel].href}else if(ev.key==='Escape'){res.hidden=true}});
document.addEventListener('click',ev=>{if(!ev.target.closest('.hs'))res.hidden=true});
})();
</script>'''

hubsec = ''
items = []
for sec, files in sections:
    group = [p for p in pages if p['sec'] is sec]
    if not group:
        continue
    tcfg = TOPICS.get(sec['folder'])
    if tcfg:
        tabs, viewsh = '', ''
        for vi, v in enumerate(tcfg['views']):
            tiles, panels, listed = '', '', set()
            for g in v['groups']:
                t, pn, allp = group_html(v['id'], g)
                tiles += t
                panels += pn
                listed |= {p['slug'] for p in allp}
            rest = [p for p in group if p['slug'] not in listed and not (p['parent'] and p['parent']['slug'] in listed)]
            if rest:
                t, pn, _ = group_html(v['id'], {"id": "other", "title": "Other topics", "icon": "book", "color": "#4f5d6a",
                                               "blurb": "Pages not yet placed in a group.", "pages": [p['slug'] for p in rest if not p['parent']] + [p['slug'] for p in rest if p['parent']]})
                tiles += t
                panels += pn
            tabs += f'<button type="button" role="tab" data-v="{v["id"]}" aria-selected="{"true" if vi == 0 else "false"}">{e(v["label"])}</button>'
            viewsh += f'<div class="view" data-v="{v["id"]}"{" hidden" if vi else ""}><div class="tiles">{tiles}</div>{panels}</div>'
        hubsec += (f'<section id="{sec["folder"]}"><div class="sh"><div><h2>{e(sec["title"])}</h2><p class="blurb">{sec.get("blurb", "")}</p></div>'
                   f'<div class="tabs" role="tablist" aria-label="Browse by">{tabs}</div></div>{viewsh}</section>')
    else:
        lis = ''.join(f'<li><a href="/{p["slug"]}" style="--c:{p["color"]}"><b>{e(p["nav"])}</b><span>{p["nq"]} MCQs, {p["ncards"]} flashcards</span></a></li>' for p in group)
        hubsec += (f'<section id="{sec["folder"]}" class="lab"><h2>{e(sec["title"])}</h2><p class="blurb">{sec.get("blurb", "")}</p>'
                   f'<p><a href="/flashcards?section={e(sec["folder"])}">Flashcards for all {e(sec["title"])} topics</a></p><ul class="lgrid">{lis}</ul></section>')
    items += group
ncards = sum(p['ncards'] for p in pages)
idx = [{"s": p['slug'], "t": p['nav'], "x": p['sec']['title'] + (' deep dive' if p['parent'] else ''), "c": p['color'], "k": p['kw'], "g": p['gl']} for p in items]
hubdesc = clip(f'{CFG["description"]} {len(pages)} topics, {total} MCQs and {ncards} flashcards.', 160)
jl = [{"@context": "https://schema.org", "@type": "WebSite", "name": CFG['name'], "url": SITE + "/", "description": hubdesc},
      {"@context": "https://schema.org", "@type": "ItemList", "name": CFG['name'] + " topics",
       "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": f'{SITE}/{p["slug"]}', "name": p['short']} for i, p in enumerate(items)]}]
SEARCHICON = '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></svg>'
hub = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(CFG["name"])}: {len(pages)} Topics, {total} MCQs and Flashcards</title>
<meta name="description" content="{e(hubdesc)}"><link rel="canonical" href="{SITE}/"><meta name="robots" content="index, follow, max-snippet:-1">{FAV}
<meta property="og:type" content="website"><meta property="og:site_name" content="{e(CFG["name"])}"><meta property="og:title" content="{e(CFG["name"])}"><meta property="og:description" content="{e(hubdesc)}"><meta property="og:url" content="{SITE}/">
<meta name="twitter:card" content="summary">{''.join(ld(x) for x in jl)}{FONTS}
<style>{BASECSS}{HUBCSS}</style></head><body>
<header class="h"><div><h1>{e(CFG["name"])}</h1><p>{CFG["intro"]}</p><p>{len(pages)} topics, {total} practice MCQs with explanations, {ncards} flashcards</p>
<div class="hs" role="search">{SEARCHICON}<input id="q" type="search" autocomplete="off" placeholder="Search a topic or term: anion gap, murmurs, warfarin..." aria-label="Search topics and terms"><div id="res" hidden></div></div>
<div class="hb"><a class="btn" href="/flashcards">Start flashcards</a><a class="ghost" href="/notes">My notes</a><a class="ghost" href="/{OFFZIP}" download data-online>Download for offline use</a><a class="ghost" id="cont" hidden href="/"></a></div><p data-online style="font-size:15px;opacity:.9;margin:10px 0 0">Offline copy: unzip the download and open <b>index.html</b>. It works without internet, including MCQs, flashcards and notes.</p></div></header>
<main>{hubsec}</main><footer>{CFG["footer"]}</footer>
<script type="application/json" id="idx">{json.dumps(idx, ensure_ascii=False).replace("</", "<\\/")}</script>
{HUBJS}</body></html>'''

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

# ---------- notes page ----------
npages = [{"s": p['slug'], "t": p['nav'], "c": p['color'], "x": p['sec']['title']} for p in pages]
nt = open(os.path.join(ROOT, 'notes_template.html'), encoding='utf-8').read()
nt = (nt.replace('{{BASECSS}}', BASECSS).replace('{{FONTS}}', FONTS).replace('{{FAV}}', FAV).replace('{{NAME}}', e(CFG['name']))
        .replace('{{FOOTER}}', CFG['footer']).replace('{{PAGES}}', json.dumps(npages, ensure_ascii=False).replace('</', '<\\/')))
open(os.path.join(OUT, 'notes.html'), 'w', encoding='utf-8').write(nt)

# ---------- offline copy (zip) ----------
import zipfile
def offline(html, name):
    def fix(mo):
        attr, path, rest = mo.group(1), mo.group(2), mo.group(3) or ''
        if path == '':
            target = 'index.html'
        elif '.' in path.split('/')[-1]:
            target = path
        else:
            target = path + '.html'
        return f'{attr}="{target}{rest}"'
    html = re.sub(r'(href|src)="/(?!/)([^"#?]*)([?#][^"]*)?"', fix, html)
    html = re.sub(r'href=\\"/([a-z0-9-]+)\\"', r'href=\\"\1.html\\"', html)
    html = html.replace("c.href='/'+lp.s", "c.href=lp.s+'.html'").replace('href="/\'+h.p.s+\'"', 'href="\'+h.p.s+\'.html"')
    # strip online-only bits (download links and offline hint)
    html = re.sub(r'(?: · )?<a [^>]*data-online[^>]*>.*?</a>', '', html, flags=re.S)
    html = re.sub(r'<p data-online[^>]*>.*?</p>', '', html, flags=re.S)
    if name == 'flashcards.html':
        html = html.replace("fetch('/decks.json').then(r=>r.json())", 'Promise.resolve(window.DECKS)')
        html = html.replace('</head>', '<script>window.DECKS=' + json.dumps(decks, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/') + '</script></head>', 1)
    return html
zpath = os.path.join(OUT, OFFZIP)
folder = 'Revision notes offline/'
with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for fn in sorted(os.listdir(OUT)):
        fp = os.path.join(OUT, fn)
        if fn in (OFFZIP, 'sitemap.xml', 'robots.txt', '404.html', 'decks.json') or os.path.isdir(fp):
            continue
        if fn.endswith('.html'):
            z.writestr(folder + fn, offline(open(fp, encoding='utf-8').read(), fn))
        else:
            z.write(fp, folder + fn)
    z.writestr(folder + 'READ ME FIRST.txt', f"{CFG['name']} (offline copy, built {TODAY})\n\nOpen index.html in any web browser to start. Everything works without internet:\nnotes pages, diagrams, MCQs, flashcards and your own notes.\n\nYour notes and flashcard progress are saved in the browser you use to open these files.\nTo move notes between the website and this copy, use Back up notes and Restore backup on the My notes page.\n\nFonts fall back to your system fonts when you are offline.\n")
print(f'Built {len(pages)} pages, {total} MCQs, {ncards} flashcards for {SITE}')
