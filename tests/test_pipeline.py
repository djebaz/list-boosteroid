"""Offline smoke checks; never contact Boosteroid or Steam."""
import ast
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'src-py'

class PipelineSmokeTests(unittest.TestCase):
    def run_script(self, name, *args):
        result = subprocess.run([sys.executable, str(SCRIPTS / name), *map(str, args)],
                                cwd=tempfile.gettempdir(), capture_output=True,
                                text=True, encoding='utf-8', errors='replace')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def test_python_syntax(self):
        for path in list(SCRIPTS.rglob('*.py')) + list((ROOT / 'tools/legacy').rglob('*.py')):
            with self.subTest(path=path.name):
                ast.parse(path.read_text(encoding='utf-8-sig'))

    def test_cli_help_without_network(self):
        for name in ('fetch_steam_appdetails.py', 'enrich_boosteroid_csv.py',
                     'audit_steam_availability.py'):
            with self.subTest(name=name):
                self.assertIn('usage:', self.run_script(name, '--help'))

    def test_reviewed_appid_crosses_pipeline_without_replacing_source_link(self):
        sys.path.insert(0, str(SCRIPTS))
        from generate_catalogue_html import build, load_catalogue
        from refresh_steam_prices import source_apps
        from validate_catalogue_publish import validate
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / 'source.csv'
            raw_bytes = (b'id;title;platforms;store_urls;is_free;collection\n'
                         b"1150;Assassin's Creed Valhalla (Steam);;;false;Install\n"
                         b"30001;Assassin's Creed Valhalla (Xbox);xbox;;false;Install\n")
            source.write_bytes(raw_bytes)
            plan = json.loads(self.run_script('fetch_steam_appdetails.py', '-i', source,
                                             '-o', root / 'empty-cache', '--plan'))
            self.assertEqual((plan['selected_appids'], plan['cached_selected_appids']), (1, 0))
            self.assertEqual(set(source_apps(source)[0]), {'2208920'})

            cache = root / 'raw'
            cache.mkdir()
            cached_app = cache / '2208920.json'
            def cache_title(title):
                cached_app.write_text(json.dumps({'2208920': {'success': True, 'data': {
                    'steam_appid': 2208920, 'name': title, 'type': 'game', 'is_free': False,
                    'short_description': 'Recovered Steam metadata'}}}), encoding='utf-8')
            cache_title("Assassin's Creed Valhalla")
            output = root / 'boosteroid-curated.csv'
            self.run_script('enrich_boosteroid_csv.py', '-i', source, '-j', cache, '-o', output)
            records = load_catalogue(root)
            record, sibling = records
            self.assertTrue(record['steam_member'])
            self.assertFalse(sibling['steam_member'])
            self.assertEqual((record['steam_appid'], record['store_url'], record['short_description']),
                             ('2208920', '', 'Recovered Steam metadata'))
            html, _, payload = build(records, include_payload=True)
            encoded = json.loads(payload)
            self.assertEqual(encoded['recovered_steam'], {'1150': '2208920'})
            self.assertEqual(encoded['games'][0][2][encoded['shared_fields'].index('short_description')], 0)
            validate(html)
            self.assertEqual(source.read_bytes(), raw_bytes)

            cache_title("Assassin's Creed Odyssey")
            self.run_script('enrich_boosteroid_csv.py', '-i', source, '-j', cache, '-o', output, '--force')
            rejected, sibling = load_catalogue(root)
            self.assertEqual(rejected['api_status'], 'variant_appid')
            self.assertNotIn('recovered_steam', json.loads(build([rejected, sibling], include_payload=True)[2]))

    def test_launch_platforms_without_store_links(self):
        sys.path.insert(0, str(SCRIPTS))
        from generate_catalogue_html import build, load_catalogue
        from steam_identity import resolve_source
        from validate_catalogue_publish import validate
        self.assertEqual(resolve_source(dict(id='1', title='Example', platforms='',
            launch_platforms='Steam', store_urls=''), {}), (True, '', 'unresolved'))
        self.assertEqual(resolve_source(dict(id='2', title='Example', platforms='steam',
            launch_platforms='Xbox', store_urls=''), {}), (False, '', 'unresolved'))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / 'input.csv'
            source.write_text(
                'id;title;platforms;store_urls;is_free;collection;launch_platforms\n'
                '2501;1000xRESIST;;;false;Catalogue;Xbox\n'
                '1150;Assassin\'s Creed Valhalla;;;false;Install;Steam\n'
                '999;Unknown;;;false;Catalogue;\n', encoding='utf-8')
            output = root / 'boosteroid-curated.csv'
            self.run_script('enrich_boosteroid_csv.py', '-i', source, '-j', root, '-o', output)
            records = load_catalogue(root)
            by_id = {r['boosteroid_id']: r for r in records}
            self.assertEqual(by_id['2501']['launch_platforms'], 'Xbox')
            self.assertEqual(by_id['2501']['store_url'], '')
            self.assertFalse(by_id['2501']['steam_member'])
            self.assertTrue(by_id['1150']['steam_member'])
            html, _, payload = build(records, include_payload=True)
            self.assertEqual(json.loads(payload)['launch_platforms'], {'2501': 'Xbox', '1150': 'Steam'})
            validate(html)

    def test_english_source_pipeline(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / 'input.csv'
            fields = ['id', 'title', 'platforms', 'store_urls', 'is_free']
            with source.open('w', encoding='utf-8-sig', newline='') as handle:
                writer = csv.DictWriter(handle, fieldnames=fields, delimiter=';')
                writer.writeheader()
                writer.writerows([
                    dict(id='1', title='Example', platforms='fanatical|steam',
                         store_urls='https://store.steampowered.com/app/10', is_free='false'),
                    dict(id='2', title='Other', platforms='epic-games-store',
                         store_urls='', is_free='false')])
            cache = root / 'cache'
            plan = json.loads(self.run_script('fetch_steam_appdetails.py', '-i', source,
                                             '-o', cache, '--plan'))
            self.assertEqual(plan['source_steam_rows'], 1)
            self.assertEqual(plan['source_unique_appids'], 1)
            self.assertFalse(cache.exists())
            raw = root / 'raw'
            raw.mkdir()
            (raw / '10.json').write_text(json.dumps({'10': {'success': True, 'data': {
                'steam_appid': 10, 'name': 'Example', 'type': 'game', 'is_free': False,
                'genres': [{'id': '1', 'description': 'Action'}],
                'short_description': '<p>Short<br>summary</p>',
                'about_the_game': ('<h2>Features</h2><p>First <b>paragraph</b><br>Next line</p>'
                                   '<ul><li><p>One</p></li><li>\n <p><b>Two</b> &amp; three</p></li>'
                                   '<li><p> </p></li></ul>'
                                   '<script>hidden</script><style>hidden</style>'
                                   '<h3>More features</h3><p>Last<br><br>Another paragraph</p>'
                                   '<p><i>Italic</i> <strong><em>Both</em></strong> '
                                   '&lt;img src=x onerror=alert(1)&gt; &amp; text\n wraps</p>'
                                   '<ol><li>First</li><li> </li><li>Second</li></ol>')}}}), encoding='utf-8')
            output = root / 'output.csv'
            summary = json.loads(self.run_script('enrich_boosteroid_csv.py', '-i', source,
                                                '-j', raw, '-o', output))
            self.assertEqual(summary['rows'], 2)
            self.assertEqual(summary['columns'], 44)
            with output.open(encoding='utf-8-sig', newline='') as handle:
                records = list(csv.DictReader(handle, delimiter=';'))
            self.assertEqual(records[0]['title'], 'Example')
            self.assertEqual(records[0]['short_description'], 'Short summary')
            self.assertEqual(records[0]['long_description'],
                             '@boosteroid-description-v1\n<major>Features</major>\n\n'
                             'First<bold> paragraph</bold>\nNext line\n\n'
                             '• One\n• <bold>Two</bold> &amp; three\n\n'
                             '<minor>More features</minor>\n\nLast\n\nAnother paragraph\n\n'
                             '<italic>Italic</italic><bold-italic> Both</bold-italic> '
                             '&lt;img src=x onerror=alert(1)&gt; &amp; text wraps\n\n'
                             '1. First\n2. Second')
            self.assertEqual(records[1]['api_status'], 'not_steam')
            with (root / 'boosteroid-only_steam_curated.csv').open(encoding='utf-8-sig', newline='') as handle:
                self.assertEqual(len(list(csv.DictReader(handle, delimiter=';'))), 1)

if __name__ == '__main__':
    unittest.main()
