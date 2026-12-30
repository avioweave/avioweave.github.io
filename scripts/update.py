#!/usr/bin/env python3
"""Refresh the AvioWeave hub from GitHub and regenerate README.md and index.html.

    python3 scripts/update.py            # re-read GitHub (needs the gh CLI, signed in), then regenerate
    python3 scripts/update.py --offline  # regenerate from repos.json only

Writes README.md and index.html here, and the organization front page ../.github/profile/README.md
when the avioweave/.github repository is checked out next to this one.

repos.json is the single data file. Hand-edited fields per repo: name, group, title, blurb, alt.
Everything else (description, demo, version, image, topics, pushed) is filled in from GitHub.

A new public repository in the avioweave organization is added automatically to the "New" group with its GitHub
description as the blurb; move it to the right group (and shorten the blurb) in repos.json, then
run the script again. A repo that is no longer public is dropped, so private work never shows up.

Thumbnails: each repo's GitHub social preview, saved as img/<repo>.jpg (400 x 200). Resizing uses
Pillow when it is installed, otherwise macOS `sips`; with neither, the old thumbnail is kept.
Standard library only otherwise.
"""
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'repos.json')
HUB_URL = 'https://avioweave.github.io/'
PROFILE = os.path.join(os.path.dirname(ROOT), '.github', 'profile', 'README.md')
THUMB = (400, 200)
PREVIEW_ALT = ('AvioWeave: open-source flight simulation in your browser. A light airplane flies over a river valley '
               'at sunset, beside a yoke, a headset and a chart.')
NEW_GROUP = {'id': 'new', 'title': 'New', 'blurb': 'Recently published, not sorted into a group yet.'}


def gh(*args):
    out = subprocess.run(['gh', *args], capture_output=True, text=True)
    if out.returncode:
        return None
    return out.stdout


def http_status(url):
    status = 0
    for method in ('HEAD', 'GET', 'GET'):  # retry: a slow Pages response is not a missing demo
        req = urllib.request.Request(url, method=method, headers={'User-Agent': 'avioweave-hub-update'})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status
        except urllib.error.HTTPError as e:
            status = e.code
        except Exception:
            status = 0
    return status


def version_key(tag):
    nums = re.findall(r'\d+', tag)
    return tuple(int(n) for n in nums[:4])


def latest_tag(owner, name):
    out = gh('api', f'repos/{owner}/{name}/tags?per_page=100', '--jq', '.[].name')
    tags = [t for t in (out or '').split() if re.match(r'^v?\d', t)]
    return max(tags, key=version_key) if tags else ''


def resize(src, dst):
    try:
        from PIL import Image
        with Image.open(src) as im:
            im = im.convert('RGB')
            w, h = im.size
            want = THUMB[0] / THUMB[1]
            if abs(w / h - want) > 0.01:  # crop to 2:1 around the center
                if w / h > want:
                    nw = int(h * want)
                    im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
                else:
                    nh = int(w / want)
                    im = im.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
            im.resize(THUMB, Image.LANCZOS).save(dst, 'JPEG', quality=80, optimize=True, progressive=True)
        return True
    except ImportError:
        pass
    if shutil.which('sips'):
        r = subprocess.run(['sips', '-s', 'format', 'jpeg', '-s', 'formatOptions', '80', '-z',
                            str(THUMB[1]), str(THUMB[0]), src, '--out', dst], capture_output=True)
        return r.returncode == 0
    return False


def fetch_thumb(repo, url):
    dst = os.path.join(ROOT, 'img', f"{repo['name']}.jpg")
    if repo.get('imageSource') == url and os.path.exists(dst):
        return
    with tempfile.NamedTemporaryFile(suffix='.img', delete=False) as tmp:
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'avioweave-hub-update'})
            with urllib.request.urlopen(req, timeout=60) as r:
                tmp.write(r.read())
            tmp.close()
            if resize(tmp.name, dst):
                repo['imageSource'] = url
                print(f"  thumbnail {repo['name']}")
            else:
                print(f"  ! could not resize the thumbnail for {repo['name']} (install Pillow)")
        finally:
            os.unlink(tmp.name)


def refresh(data):
    owner, exclude = data['owner'], set(data.get('exclude', []))
    raw = gh('repo', 'list', owner, '--limit', '1000', '--visibility', 'public', '--json',
             'name,description,homepageUrl,url,openGraphImageUrl,usesCustomOpenGraphImage,pushedAt,'
             'repositoryTopics,isArchived,isFork')
    if raw is None:
        sys.exit('gh repo list failed: install the GitHub CLI and run `gh auth login`, or use --offline')
    live = {r['name']: r for r in json.loads(raw) if r['name'] not in exclude and not r['isFork']}
    known = {r['name']: r for r in data['repos']}
    for name in sorted(set(known) - set(live)):
        print(f"- dropping {name}: not a public repository any more")
    repos = [r for r in data['repos'] if r['name'] in live]
    for name in sorted(set(live) - set(known)):
        print(f"+ new repository {name}: added to the New group, sort it in repos.json")
        title = 'AvioWeave ' + ' '.join(w.upper() if w in ('usb', 'hotas') else w.capitalize() for w in name.split('-'))
        repos.append({'name': name, 'group': 'new', 'title': title,
                      'blurb': (live[name]['description'] or '').strip(), 'alt': ''})
    for repo in repos:
        g = live[repo['name']]
        print(f"  {repo['name']}")
        repo['url'] = g['url']
        repo['description'] = (g['description'] or '').strip()
        repo['topics'] = [t['name'] for t in (g.get('repositoryTopics') or [])]
        repo['pushed'] = g['pushedAt'][:10]
        repo['archived'] = g['isArchived']
        pages = gh('api', f"repos/{owner}/{repo['name']}/pages", '--jq', '.html_url')
        demo = (pages or '').strip() or (g['homepageUrl'] or '').strip()
        repo['demo'] = demo if demo and http_status(demo) == 200 else ''
        repo['version'] = latest_tag(owner, repo['name'])
        if g['usesCustomOpenGraphImage'] and g['openGraphImageUrl']:
            fetch_thumb(repo, g['openGraphImageUrl'])
        repo['image'] = f"img/{repo['name']}.jpg" if os.path.exists(os.path.join(ROOT, 'img', f"{repo['name']}.jpg")) else ''
        if not repo['image']:
            repo.pop('imageSource', None)
    data['repos'] = repos
    if any(r['group'] == 'new' for r in repos) and not any(g['id'] == 'new' for g in data['groups']):
        data['groups'].append(dict(NEW_GROUP))
    if not any(r['group'] == 'new' for r in repos):
        data['groups'] = [g for g in data['groups'] if g['id'] != 'new']


def grouped(data):
    for g in data['groups']:
        rs = [r for r in data['repos'] if r['group'] == g['id']]
        if rs:
            yield g, rs


def readme_table(data):
    out = []
    for g, rs in grouped(data):
        out.append(f"### {g['title']}\n\n{g['blurb']}\n\n| Repository | What it is | Live demo |\n| --- | --- | --- |")
        for r in rs:
            demo = f"[Open]({r['demo']})" if r.get('demo') else ''
            ver = f" `{r['version']}`" if r.get('version') else ''
            out.append(f"| [{r['title']}](https://github.com/{data['owner']}/{r['name']}){ver} | {r['blurb']} | {demo} |")
        out.append('')
    return '\n'.join(out).rstrip() + '\n'


def write_readme(data, path):
    if not os.path.exists(path):
        return
    text = open(path, encoding='utf-8').read()
    start, end = '<!-- repos:start (generated by scripts/update.py from repos.json) -->', '<!-- repos:end -->'
    i, j = text.index(start) + len(start), text.index(end)
    count = len(data['repos'])
    text = text[:i] + '\n' + readme_table(data) + text[j:]
    text = re.sub(r'<!-- count -->\d+<!-- /count -->', f'<!-- count -->{count}<!-- /count -->', text)
    open(path, 'w', encoding='utf-8').write(text)


def e(s):
    return html.escape(str(s), quote=True)


def card(owner, r):
    links = []
    if r.get('demo'):
        links.append(f'<a href="{e(r["demo"])}">Live demo<span class="vh"> of {e(r["title"])}</span></a>')
    links.append(f'<a href="https://github.com/{owner}/{e(r["name"])}">Source<span class="vh"> of {e(r["title"])}</span></a>')
    img = (f'<img src="{e(r["image"])}" alt="{e(r.get("alt") or r["title"])}" width="{THUMB[0]}" height="{THUMB[1]}" loading="lazy" decoding="async">'
           if r.get('image') else f'<div class="noimg" aria-hidden="true">{e(r["title"].replace("AvioWeave ", ""))}</div>')
    ver = f' <span class="ver">{e(r["version"])}</span>' if r.get('version') else ''
    main = r.get('demo') or f"https://github.com/{owner}/{r['name']}"
    return f'''<li class="card" id="{e(r["name"])}">
<a class="thumb" href="{e(main)}" tabindex="-1" aria-hidden="true">{img}</a>
<div class="body">
<h3><a href="{e(main)}">{e(r["title"])}</a>{ver}</h3>
<p>{e(r["blurb"])}</p>
<p class="links">{" · ".join(links)}</p>
</div>
</li>'''


def write_index(data):
    owner = data['owner']
    count = len(data['repos'])
    sections = []
    nav = []
    for g, rs in grouped(data):
        nav.append(f'<a href="#{e(g["id"])}">{e(g["title"])}</a>')
        cards = '\n'.join(card(owner, r) for r in rs)
        sections.append(f'''<section id="{e(g["id"])}" aria-labelledby="h-{e(g["id"])}">
<h2 id="h-{e(g["id"])}">{e(g["title"])}</h2>
<p class="gb">{e(g["blurb"])}</p>
<ul class="grid">
{cards}
</ul>
</section>''')
    desc = (f'AvioWeave is a family of {count} small, reusable, open-source libraries and apps for flight '
            'simulation in the browser: USB cockpit hardware over WebHID and WebUSB, flight instruments, 3D aircraft '
            'and people, a sim of a real US county, and a free ground school.')
    page = f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AvioWeave: browser flight simulation, one small library at a time</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{HUB_URL}">
<meta property="og:type" content="website">
<meta property="og:title" content="AvioWeave: open-source flight simulation in your browser">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{HUB_URL}">
<meta property="og:site_name" content="AvioWeave">
<meta property="og:image" content="{HUB_URL}brand/social-preview.jpg">
<meta property="og:image:width" content="1280">
<meta property="og:image:height" content="640">
<meta property="og:image:alt" content="{e(PREVIEW_ALT)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="AvioWeave">
<meta name="twitter:description" content="{e(desc)}">
<meta name="twitter:image" content="{HUB_URL}brand/social-preview.jpg">
<meta name="twitter:image:alt" content="{e(PREVIEW_ALT)}">
<link rel="icon" href="brand/favicon.ico" sizes="any">
<link rel="icon" href="brand/avioweave-icon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="brand/apple-touch-icon.png">
<link rel="manifest" href="manifest.webmanifest">
<meta name="theme-color" content="#000922">
<style>
:root{{--bg:#f7f8fa;--fg:#14181f;--mut:#566070;--card:#fff;--line:#dde2ea;--acc:#0b5fbf;color-scheme:light dark}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0f1318;--fg:#e8ecf2;--mut:#9aa6b6;--card:#171c23;--line:#2a323d;--acc:#7cb6ff}}}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}}
a{{color:var(--acc)}}
.wrap{{max-width:1180px;margin:0 auto;padding:0 20px}}
header{{padding:40px 0 8px}}
h1{{font-size:2.2rem;margin:0 0 6px;letter-spacing:-.01em;display:flex;align-items:center;gap:14px}}
h1 img{{width:56px;height:56px;border-radius:12px}}
.lede{{font-size:1.1rem;max-width:62ch;margin:0 0 12px}}
.cta a{{display:inline-block;margin:4px 8px 4px 0;padding:6px 12px;border:1px solid var(--line);border-radius:6px;background:var(--card);text-decoration:none}}
nav.groups{{display:flex;flex-wrap:wrap;gap:6px 14px;padding:12px 0;font-size:.95rem}}
.search{{display:flex;align-items:center;gap:10px;padding:10px 0 16px;border-bottom:1px solid var(--line)}}
.search input{{flex:0 1 320px;padding:7px 10px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg);font:inherit}}
.qcount{{color:var(--mut);font-size:.9rem}}
section{{padding:20px 0 8px;scroll-margin-top:8px}}
h2{{font-size:1.4rem;margin:0 0 2px}}
.gb{{color:var(--mut);margin:0 0 14px;max-width:75ch}}
.grid{{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:16px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden;display:flex;flex-direction:column;scroll-margin-top:12px}}
.card:target{{outline:3px solid var(--acc);outline-offset:2px}}
.thumb img,.noimg{{display:block;width:100%;height:auto;aspect-ratio:2/1;object-fit:cover;background:var(--line)}}
.noimg{{display:flex;align-items:center;justify-content:center;font-weight:600;color:var(--mut)}}
.body{{padding:12px 14px 14px;display:flex;flex-direction:column;flex:1}}
h3{{font-size:1.05rem;margin:0 0 4px}}
h3 a{{color:inherit;text-decoration:none}}
h3 a:hover{{text-decoration:underline}}
.ver{{font:500 .75rem ui-monospace,Menlo,monospace;color:var(--mut);margin-left:4px}}
.body p{{margin:0 0 8px}}
.links{{margin-top:auto!important;font-size:.95rem}}
.vh{{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}}
footer{{color:var(--mut);font-size:.9rem;padding:24px 0 40px;border-top:1px solid var(--line);margin-top:24px}}
</style>
</head>
<body>
<header class="wrap">
<h1><img src="brand/avioweave-icon-rounded.svg" alt="" width="56" height="56">AvioWeave</h1>
<p class="lede">A family of <!-- count -->{count}<!-- /count --> small, reusable, open-source pieces for flight simulation in the browser. Real USB cockpit hardware over WebHID and WebUSB, flight instruments, 3D aircraft and people, a sim of a real US county, and a free ground school. Plain JavaScript, no drivers, no desktop software. Take one piece or all of them.</p>
<p class="cta"><a href="https://avioweave.github.io/sim/">Try the sim</a><a href="https://github.com/{owner}">AvioWeave on GitHub</a></p>
<nav class="groups" aria-label="Groups">{" ".join(nav)}</nav>
<p class="search"><label for="q" class="vh">Filter repositories</label><input type="search" id="q" placeholder="Filter by name or description\u2026" autocomplete="off"><span id="qcount" class="qcount" role="status" aria-live="polite"></span></p>
</header>
<main class="wrap">
{chr(10).join(sections)}
</main>
<script>
(function(){{
  var q = document.getElementById('q');
  var count = document.getElementById('qcount');
  var cards = Array.prototype.slice.call(document.querySelectorAll('.card'));
  var sections = Array.prototype.slice.call(document.querySelectorAll('main > section'));
  var total = cards.length;
  function text(card){{
    return (card.dataset.search || (card.dataset.search = card.textContent.toLowerCase()));
  }}
  function filter(){{
    var v = q.value.trim().toLowerCase();
    var shown = 0;
    cards.forEach(function(card){{
      var match = !v || text(card).indexOf(v) !== -1;
      card.hidden = !match;
      if (match) shown++;
    }});
    sections.forEach(function(sec){{
      var any = sec.querySelectorAll('.card:not([hidden])').length > 0;
      sec.hidden = !any;
    }});
    count.textContent = v ? (shown + ' of ' + total + ' match \u201c' + q.value + '\u201d') : '';
  }}
  q.addEventListener('input', filter);
}})();
</script>
<footer class="wrap">
<p>Made by <a href="https://github.lewismoten.com/">Lewis Moten</a>. Each repository has its own MIT license and README. AvioWeave name, icons, logos and social preview images are © Lewis Moten; see <a href="https://github.com/avioweave/brand-kit/blob/main/TRADEMARKS.md">TRADEMARKS</a>. This page is generated from <a href="https://github.com/{owner}/avioweave.github.io/blob/main/repos.json">repos.json</a>.</p>
</footer>
</body>
</html>
'''
    open(os.path.join(ROOT, 'index.html'), 'w', encoding='utf-8').write(page)


def main():
    data = json.load(open(DATA, encoding='utf-8'))
    if '--offline' not in sys.argv:
        refresh(data)
    known = {g['id'] for g in data['groups']}
    for r in data['repos']:
        if r['group'] not in known:
            sys.exit(f"{r['name']}: unknown group {r['group']!r} in repos.json")
    with open(DATA, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write('\n')
    write_readme(data, os.path.join(ROOT, 'README.md'))
    write_readme(data, PROFILE)
    write_index(data)
    print(f"{len(data['repos'])} repositories in {len(list(grouped(data)))} groups -> README.md, index.html")


if __name__ == '__main__':
    main()
