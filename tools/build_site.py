"""Build static devdocs from reviewed implementation documentation."""
import html
import json
from pathlib import Path
import re
import shutil
from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[1]
site = ROOT / "website"
manifest = json.loads((site / "release.json").read_text(encoding="utf-8"))
version = manifest["version"]
download = manifest["download"]
renderer = MarkdownIt("commonmark").enable("table")
body = renderer.render((ROOT / "docs/API.md").read_text(encoding="utf-8"))
toc = []
def heading(match):
    anchor = f"section-{len(toc)}"
    title = match.group(1)
    toc.append(f'<a href="#{anchor}">{title}</a>')
    return f'<h2 id="{anchor}">{title}</h2>'
body = re.sub(r"<h2>(.*?)</h2>", heading, body)
header = '<header><a class="brand" href="/">Polaris Facesign</a><nav><a href="/devdocs">개발문서</a><a href="https://github.com/Tdotcoperation/facesign-server">GitHub</a><button id="theme" aria-label="테마 변경">◐</button></nav></header>'
document = '<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>개발문서 | Polaris Facesign</title><meta name="description" content="실제 구현 범위, 설치, 동의 기반 API, SDK와 검증 한계를 확인해 주세요."><link rel="stylesheet" href="/style.css"><script src="/theme.js" defer></script></head><body>'+header+'<main><div class="docs"><aside class="toc"><strong>개발문서</strong>'+''.join(toc)+'</aside><article><span class="tag">'+version+'</span><p><a class="button" href="'+html.escape(download)+'">Windows 서버 ZIP 다운로드</a></p>'+body+'<h2>검증 자료</h2><p><a href="/validation">실제 검증 결과</a> · <a href="/release-gates">정식 전환 기준</a> · <a href="/licenses">라이선스 검토</a></p></article></div></main><footer>Polaris Facesign · '+version+' · 실험용입니다.</footer></body></html>'
(site / "devdocs/index.html").write_text(document, encoding="utf-8")
for name, source in [("validation", "VALIDATION.md"), ("release-gates", "RELEASE-GATES.md"), ("licenses", "LICENSES.md")]:
    content = renderer.render((ROOT / "docs" / source).read_text(encoding="utf-8")).replace('href="RELEASE-GATES.md"', 'href="/release-gates"')
    page = '<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+name+' | Polaris Facesign</title><link rel="stylesheet" href="/style.css"><script src="/theme.js" defer></script></head><body>'+header+'<main class="report">'+content+'</main><footer>Polaris Facesign · '+version+'</footer></body></html>'
    (site / (name+'.html')).write_text(page, encoding="utf-8")
shutil.copyfile(ROOT / "assets/theme.js", site / "theme.js")
(site / "sdk").mkdir(exist_ok=True)
for name in ("facesign.js", "server.mjs"):
    shutil.copyfile(ROOT / "sdk" / name, site / "sdk" / name)
(site / "licenses").mkdir(exist_ok=True)
shutil.copyfile(ROOT / "licenses/lucide-LICENSE", site / "licenses/lucide-LICENSE.txt")
home = (site / "index.html").read_text(encoding="utf-8")
home = re.sub(r'https://github.com/Tdotcoperation/facesign-server/archive/[^"\s]+\.zip', download, home)
(site / "index.html").write_text(home, encoding="utf-8")
print("Generated documentation, license notices, SDK and download links.")
