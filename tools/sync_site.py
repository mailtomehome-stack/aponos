#!/usr/bin/env python3
"""Aligne le site sur les fichiers réellement publiés dans la version « telechargements ».

Source de vérité : les fichiers de la publication GitHub, jamais la mémoire de quelqu'un.
  - Windows : Aponos-Setup.exe -> version (ressource ProductVersion de l'exécutable), taille, empreinte SHA-256.
  - Android : android-version.txt (déposé par la fabrication de l'APK) -> version.
Écrit : version.json (clés « windows » et « android ») et les lignes correspondantes de index.html.
Ne touche à rien d'autre. Échoue bruyamment plutôt que d'écrire une valeur douteuse. Idempotent."""
import argparse, hashlib, json, os, re, subprocess, sys

TAG = 'telechargements'
VERSION_RE = re.compile(r'^\d+(\.\d+)*$')

def sh(*cmd):
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode:
        raise SystemExit('ERREUR : %s\n%s' % (' '.join(cmd[:4]), r.stderr.decode('utf-8', 'replace')[:600]))
    return r.stdout

def fetch_asset(repo, asset):
    """Télécharge un fichier de la publication par l'API REST (le téléchargement « gh release » passe par GraphQL, parfois bloqué)."""
    return sh('gh', 'api', '-H', 'Accept: application/octet-stream', 'repos/%s/releases/assets/%d' % (repo, asset['id']))

def exe_version(data):
    """Lit ProductVersion dans la ressource de version (UTF-16) d'un exécutable Windows."""
    key = 'ProductVersion'.encode('utf-16-le')
    i = 0
    while True:
        i = data.find(key, i)
        if i < 0:
            raise ValueError('ProductVersion introuvable dans l’exécutable')
        j = i + len(key)
        while data[j:j+2] == b'\x00\x00':   # remplissage entre la clé et la valeur
            j += 2
        if data[j:j+1] == b'\x00':
            j += 1
        k = j
        while k + 1 < len(data) and data[k:k+2] != b'\x00\x00':
            k += 2
        try:
            val = data[j:k].decode('utf-16-le').strip()
        except UnicodeDecodeError:
            val = ''
        if VERSION_RE.match(val):
            return val
        i += 2

def mo(size):
    return max(1, round(size / 1048576))

def replace_once(html, pattern, repl, label):
    n = len(re.findall(pattern, html))
    if n != 1:
        raise SystemExit('ERREUR : %s — %d correspondance(s) dans index.html au lieu d’une seule ; rien n’est écrit.' % (label, n))
    return re.sub(pattern, lambda m: repl, html)

def apply_site(root, win, android):
    """win = {version,size,sha256} ou None ; android = version ou None. Retourne la liste des changements."""
    changes = []
    vpath = os.path.join(root, 'version.json')
    ipath = os.path.join(root, 'index.html')
    with open(vpath, encoding='utf-8') as f:
        vj = json.load(f)
    with open(ipath, encoding='utf-8') as f:
        html = f.read()
    html0 = html
    if win:
        if vj.get('windows') != win['version']:
            changes.append('version.json windows %s -> %s' % (vj.get('windows'), win['version']))
            vj['windows'] = win['version']
        html = replace_once(html, r'<p class="ver">Version [\d.]+ · \d+ Mo</p>',
                            '<p class="ver">Version %s · %d Mo</p>' % (win['version'], mo(win['size'])), 'carte Windows (version et taille)')
        html = replace_once(html, r'<p class="sum">Empreinte SHA-256 : [0-9A-Fa-f]{64}</p>',
                            '<p class="sum">Empreinte SHA-256 : %s</p>' % win['sha256'].upper(), 'carte Windows (empreinte)')
    if android:
        if vj.get('android') != android:
            changes.append('version.json android %s -> %s' % (vj.get('android'), android))
            vj['android'] = android
        html = replace_once(html, r'<p class="ver">Version [\d.]+</p>', '<p class="ver">Version %s</p>' % android, 'carte Android (version)')
    if html != html0:
        changes.append('index.html mis à jour')
    return changes, vj, html

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default='.')
    ap.add_argument('--repo', default=os.environ.get('GITHUB_REPOSITORY', 'mailtomehome-stack/aponos'))
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    rel = json.loads(sh('gh', 'api', 'repos/%s/releases/tags/%s' % (a.repo, TAG)))
    assets = {x['name']: x for x in rel['assets']}
    spath = os.path.join(a.root, 'etat-publication.json')
    state = json.load(open(spath, encoding='utf-8')) if os.path.exists(spath) else {}
    win = None
    x = assets.get('Aponos-Setup.exe')
    if x:
        st = state.get('exe') or {}
        if st.get('size') == x['size'] and st.get('updated_at') == x['updated_at'] and st.get('sha256') and st.get('version'):
            win = {'version': st['version'], 'size': x['size'], 'sha256': st['sha256']}
        else:
            data = fetch_asset(a.repo, x)
            if len(data) != x['size']:
                raise SystemExit('ERREUR : taille téléchargée %d ≠ taille publiée %d.' % (len(data), x['size']))
            win = {'version': exe_version(data), 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest().upper()}
            state['exe'] = {'size': x['size'], 'updated_at': x['updated_at'], 'version': win['version'], 'sha256': win['sha256']}
    android = None
    y = assets.get('android-version.txt')
    if y:
        android = fetch_asset(a.repo, y).decode('utf-8').strip()
        if not VERSION_RE.match(android):
            raise SystemExit('ERREUR : android-version.txt illisible (%r).' % android)
    changes, vj, html = apply_site(a.root, win, android)
    if state != (json.load(open(spath, encoding='utf-8')) if os.path.exists(spath) else {}):
        changes.append('etat-publication.json mis à jour')
    print('Changements :' if changes else 'Aucun changement : le site est déjà aligné.')
    for c in changes:
        print(' -', c)
    if changes and not a.dry_run:
        json.dump(vj, open(os.path.join(a.root, 'version.json'), 'w', encoding='utf-8'), ensure_ascii=False)
        open(os.path.join(a.root, 'version.json'), 'a', encoding='utf-8').write('\n')
        open(os.path.join(a.root, 'index.html'), 'w', encoding='utf-8').write(html)
        json.dump(state, open(spath, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        open(spath, 'a', encoding='utf-8').write('\n')
    out = os.environ.get('GITHUB_OUTPUT')
    if out:
        open(out, 'a').write('changed=%s\n' % ('true' if changes and not a.dry_run else 'false'))

if __name__ == '__main__':
    main()
