"""Offline regression checks for the opt-in stable catalogue export."""
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'src-py/enrich_boosteroid_csv.py'


class StableCatalogueTests(unittest.TestCase):
    def test_repeat_and_sparse_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'input.csv'
            raw = root / 'raw'
            raw.mkdir()
            output = root / 'boosteroid-curated.csv'
            steam = root / 'boosteroid-only_steam_curated.csv'

            def write_source(entries):
                with source.open('w', encoding='utf-8-sig', newline='') as handle:
                    writer = csv.writer(handle, delimiter=';')
                    writer.writerow(['id', 'title', 'collection', 'platforms', 'store_urls'])
                    for identifier, title in entries:
                        writer.writerow([identifier, title, 'Catalogue', 'Steam',
                                         f'https://store.steampowered.com/app/{identifier}/'])

            def cache(identifier, timestamp):
                path = raw / f'{identifier}.json'
                path.write_text(json.dumps({identifier: {'success': True, 'data': {
                    'steam_appid': int(identifier), 'type': 'game', 'is_free': False,
                }}}), encoding='utf-8')
                os.utime(path, (timestamp, timestamp))

            def run(stable=True):
                args = [sys.executable, str(SCRIPT), '-i', str(source), '-j', str(raw),
                        '-o', str(output), '--force']
                if stable:
                    args.append('-S')
                subprocess.run(args, check=True, capture_output=True, text=True)

            def read(path):
                with path.open(encoding='utf-8-sig', newline='') as handle:
                    return {row['boosteroid_id']: row for row in csv.DictReader(handle, delimiter=';')}

            for identifier in ('1', '2', '3'):
                cache(identifier, 1700000000)
            write_source([('1', 'One'), ('2', 'Two'), ('3', 'Three')])
            run()
            initial = (output.read_bytes(), steam.read_bytes())
            for content in initial:
                self.assertTrue(content.startswith(b'\xef\xbb\xbf'))
                self.assertTrue(content.endswith(b'\n'))
                self.assertNotIn(b'\r', content)
            old = read(output)
            self.assertEqual(list(old), ['3', '2', '1'])
            for identifier in ('1', '2', '3'):
                cache(identifier, 1700000100)
            write_source([('3', 'Three'), ('1', 'One'), ('2', 'Two')])
            run()
            self.assertEqual(initial, (output.read_bytes(), steam.read_bytes()))

            cache('4', 1700000100)
            write_source([('2', 'Two changed'), ('4', 'Four'), ('1', 'One')])
            run()
            new = read(output)
            self.assertEqual(list(new), ['4', '2', '1'])
            self.assertEqual(new['1'], old['1'])
            self.assertEqual(new['2']['title'], 'Two changed')
            self.assertNotEqual(new['2']['collected_at'], old['2']['collected_at'])
            self.assertEqual(new, read(steam))
            self.assertNotIn('3', new)

            cache('1', 1700000200)
            run(stable=False)
            default = read(output)
            self.assertEqual(list(default), ['2', '4', '1'])
            self.assertNotEqual(default['1']['collected_at'], new['1']['collected_at'])

            # CRLF input remains accepted, including embedded quoted newlines.
            write_source([('1', 'One\r\ncontinued'), ('2', 'Two\rcontinued')])
            run()
            for path in (output, steam):
                self.assertNotIn(b'\r', path.read_bytes())
                self.assertEqual(read(path)['1']['title'], 'One\ncontinued')
                self.assertEqual(read(path)['2']['title'], 'Two\ncontinued')


if __name__ == '__main__':
    unittest.main()
