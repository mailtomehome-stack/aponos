import json, os, shutil, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(__file__))
import sync_site as S
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def fake_exe(ver):
    pad = b'\x00' * 7
    return b'MZ' + os.urandom(64) + 'ProductVersion'.encode('utf-16-le') + b'\x00\x00' + ver.encode('utf-16-le') + b'\x00\x00' + os.urandom(16)
class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        for f in ('index.html', 'version.json'):
            shutil.copy(os.path.join(ROOT, f), self.d)
    def tearDown(self):
        shutil.rmtree(self.d)
    def test_exe_version(self):
        for v in ('265.0', '1.5.82', '7'):
            self.assertEqual(S.exe_version(fake_exe(v)), v)
        with self.assertRaises(ValueError):
            S.exe_version(b'MZ' + os.urandom(100))
        with self.assertRaises(ValueError):
            S.exe_version(fake_exe('pas-un-numero'))
    def test_mo(self):
        self.assertEqual(S.mo(48672792), 46)
        self.assertEqual(S.mo(10), 1)
    def test_idempotent_sur_etat_courant(self):
        vj = json.load(open(os.path.join(self.d, 'version.json')))
        h = open(os.path.join(self.d, 'index.html'), encoding='utf-8').read()
        import re
        sha = re.search(r'Empreinte SHA-256 : ([0-9A-F]{64})', h).group(1)
        m = re.search(r'Version ([\d.]+) · (\d+) Mo', h)
        win = {'version': m.group(1), 'size': int(m.group(2)) * 1048576, 'sha256': sha}
        ch, vj2, h2 = S.apply_site(self.d, win, vj['android'])
        self.assertEqual(ch, []); self.assertEqual(h2, h); self.assertEqual(vj2, vj)
    def test_corrige_un_site_perime(self):
        # indépendant de l'état réel de la page : on la rend périmée, puis on vérifie qu'elle est corrigée
        import re
        p = os.path.join(self.d, 'index.html')
        h = re.sub(r'(<p class="ver">Version )[\d.]+', r'\g<1>1.5.56', open(p, encoding='utf-8').read(), count=1)
        open(p, 'w', encoding='utf-8').write(h)
        ch, vj, h2 = S.apply_site(self.d, {'version': '9266.0', 'size': 50 * 1048576, 'sha256': 'ab' * 32}, '9.5.83')
        self.assertIn('<p class="ver">Version 9.5.83', h2); self.assertNotIn('Version 1.5.56', h2)
        self.assertIn('Version 9266.0 · 50 Mo', h2); self.assertIn('AB' * 32, h2)
        self.assertEqual((vj['windows'], vj['android']), ('9266.0', '9.5.83'))
    def test_ne_touche_que_les_lignes_visees(self):
        # versions volontairement différentes de toute version réelle : exactement 3 lignes doivent changer, quel que soit l'état de la page
        h = open(os.path.join(self.d, 'index.html'), encoding='utf-8').read()
        ch, vj, h2 = S.apply_site(self.d, {'version': '9266.0', 'size': 50 * 1048576, 'sha256': 'cd' * 32}, '9.5.83')
        a, b = h.splitlines(), h2.splitlines()
        self.assertEqual(len(a), len(b))
        self.assertEqual(sum(1 for x, y in zip(a, b) if x != y), 3)   # version+taille Windows, empreinte, version Android
    def test_refuse_si_la_page_a_change_de_forme(self):
        p = os.path.join(self.d, 'index.html')
        open(p, 'w', encoding='utf-8').write(open(p, encoding='utf-8').read().replace('class="sum"', 'class="sum2"'))
        with self.assertRaises(SystemExit):
            S.apply_site(self.d, {'version': '266.0', 'size': 1048576, 'sha256': 'ef' * 32}, None)
if __name__ == '__main__':
    unittest.main(verbosity=2)
