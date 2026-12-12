"""Offline shared identity, grouping and schema-migration tests."""
import csv
import json
import tempfile
import unittest
from pathlib import Path

from test_cross_store_matches import raw, curated
from game_identity import assign_groups, normalized, identity_decision
import generate_catalogue_html as viewer
from enrich_boosteroid_csv import LEGACY_FIELDS, stable_catalogue_rows


class IdentityTests(unittest.TestCase):
    def test_generic_identity(self):
        for a, b in (
            ('BioShock™: Game (Epic)', 'bioshock game (Steam)'),
            ('Example IV (Xbox)', 'Example 4'),
            ('Example v (Xbox)', 'EXAMPLE V (Steam)'),
            ('Example GOTY (Xbox)', 'Example GOTY (Epic)'),
        ):
            self.assertEqual(identity_decision(a, b)[0], 'same_game')
        for a, b in (
            ('Example GOTY', 'Example'),
            ('Example RAW', 'Example ROW'),
            ('Example Remastered', 'Example'),
            ('Example Enhanced', 'Example Legacy'),
            ('Example IV', 'Example 3'),
            ('Example 2025', 'Example 2024'),
        ):
            self.assertEqual(identity_decision(a, b)[0], 'different_game')
        self.assertEqual(identity_decision('Example Story', 'Example Stories')[0], 'manual_review')
        self.assertEqual(identity_decision('Example 2', 'Example')[0], 'manual_review')

    def test_four_store_group_stable_and_conflicting_appids(self):
        rows = [dict(boosteroid_id=str(i), title='Example IV' + suffix,
                     steam_appid='10' if i == 1 else '')
                for i, suffix in enumerate(('', ' (Xbox)', ' (Epic)', ' (Rockstar)'), 1)]
        rows.append(dict(boosteroid_id='5', title='Example IV GOTY', steam_appid=''))
        assign_groups(rows)
        group = rows[0]['game_group_id']
        self.assertTrue(group)
        self.assertEqual({r['game_group_id'] for r in rows[:4]}, {group})
        self.assertEqual(rows[4]['game_group_id'], '')
        assign_groups(list(reversed(rows)))
        self.assertEqual(rows[0]['game_group_id'], group)
        rows[1]['steam_appid'] = '11'
        assign_groups(rows)
        self.assertTrue(all(not r['game_group_id'] for r in rows))

    def test_legacy_csv_migration_and_json_html(self):
        rows = [curated(raw('1', 'Example IV', 'steam'), '10'),
                curated(raw('2', 'Example 4 (Xbox)', 'xbox'))]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            for name, records in ((viewer.FULL_NAME, rows), (viewer.STEAM_NAME, rows[:1])):
                with (path / name).open('w', encoding='utf-8-sig', newline='') as handle:
                    writer = csv.DictWriter(handle, fieldnames=LEGACY_FIELDS, delimiter=';', extrasaction='ignore')
                    writer.writeheader()
                    writer.writerows(records)
            records = viewer.load_catalogue(path)
            group = records[0]['game_group_id']
            self.assertTrue(group)
            self.assertEqual(records[1]['game_group_id'], group)
            self.assertTrue(records[0]['steam_member'])
            self.assertFalse(records[1]['steam_member'])
            payload = viewer.encode_catalogue(records)
            self.assertEqual(payload['version'], 3)
            idx = payload['fields'].index('game_group_id')
            self.assertEqual([r[idx] for r in payload['entries']], [group, group])
            html, metrics = viewer.build(records)
            self.assertIn(viewer.compact_json(payload).encode('utf-8'), html)
            self.assertIn(b'Other storefront entries', html)
            self.assertEqual(metrics['multi_store_groups'], 1)
            rows[0]['collected_at'] = 'new'
            assign_groups(rows)
            stable_catalogue_rows(rows, path / viewer.FULL_NAME)
            self.assertEqual(next(r for r in rows if r['boosteroid_id'] == '1')['collected_at'], '')

    def test_new_csv_groups_must_be_consistent(self):
        rows = [curated(raw('1', 'Example', 'steam'), '10'),
                curated(raw('2', 'Example (Xbox)', 'xbox'))]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            def write_pair():
                for name, records in ((viewer.FULL_NAME, rows), (viewer.STEAM_NAME, rows[:1])):
                    with (path / name).open('w', encoding='utf-8-sig', newline='') as handle:
                        writer = csv.DictWriter(handle, fieldnames=viewer.FIELDS, delimiter=';')
                        writer.writeheader()
                        writer.writerows(records)
            write_pair()
            with self.assertRaisesRegex(ValueError, 'group identifier'):
                viewer.load_catalogue(path)
            assign_groups(rows)
            write_pair()
            self.assertEqual(viewer.load_catalogue(path)[1]['game_group_id'], rows[0]['game_group_id'])
