"""Restore hash-verified source assets before generating the public site."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote
import hashlib, json, os, re, subprocess, tomllib

root = Path(__file__).resolve().parent
manifest = json.loads((root / 'assets-manifest.json').read_text())
base_url = tomllib.loads((root / 'hugo.toml').read_text())['baseURL'].rstrip('/')

def matches(path, digest):
    return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest

def restore(entry):
    path = entry['path']
    digest = entry['sha256']
    dest = root / 'static' / path
    dest.parent.mkdir(parents=True, exist_ok=True)
    if matches(dest, digest):
        return None
    archive = path.startswith('assets/ibs-archive/')
    public = base_url + '/' + quote(path, safe='/')
    source = entry['url']
    candidates = [public, source]
    if archive:
        candidates = [public, entry.get('fallback', source), source,
                      source + '?download=1', source + '?archive=20261206',
                      source.replace('https://www.ibs.re.kr/', 'https://ibs.re.kr/')]
    tmp = dest.with_suffix(dest.suffix + '.download')
    try:
        for url in dict.fromkeys(candidates):
            tmp.unlink(missing_ok=True)
            args = ['curl','-LfSs','--connect-timeout','10','--max-time','45',url,'-o',str(tmp)]
            if not archive:
                args[1:1] = ['--retry','2','--retry-all-errors']
            result = subprocess.run(args, capture_output=True)
            if result.returncode == 0 and matches(tmp, digest):
                os.replace(tmp, dest)
                print('Verified ' + path, flush=True)
                return None
    finally:
        tmp.unlink(missing_ok=True)
    if not archive:
        raise RuntimeError('Unable to restore archived asset: ' + path)
    dest.unlink(missing_ok=True)
    print('::warning::IBS temporarily unavailable for ' + path, flush=True)
    return '/' + quote(path, safe='/')

with ThreadPoolExecutor(max_workers=6) as pool:
    missing = set(filter(None, pool.map(restore, manifest)))

# A transient error on the old site must not take down the new site. Do not
# publish a dead link or a substitute PDF; keep the URL in source for retries.
if missing:
    fragments = root / 'assets' / 'ibs-page-archive'
    for doc in sorted(fragments.glob('*.html')):
        original = doc.read_text()
        changed = re.sub(
            r'<a href="([^"]+)">([\s\S]*?)</a>',
            lambda m: '<span>' + m[2] + '</span> <small>[temporarily unavailable]</small>'
            if m[1] in missing else m[0], original)
        changed = re.sub(
            r'<img\b[^>]*\bsrc="([^"]+)"[^>]*>',
            lambda m: '<small>[image temporarily unavailable]</small>'
            if m[1] in missing else m[0], changed)
        if changed != original:
            doc.write_text(changed)
print(f'Hugo assets ready: {len(manifest) - len(missing)} verified; {len(missing)} pending.')
