"""Offline regression checks for private cross-store discovery and preview."""

import sys
import unittest
from pathlib import Path
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src-py'))
from enrich_boosteroid_csv import FIELDS
from audit_cross_store_matches import audit, apply_review, safe_cover, normalize_title


def raw(key, title, platforms, url='', developer='Studio', publisher='Publisher'):
    return dict(id=key, title=title, platforms=platforms, store_urls=url,
                developer=developer, publisher=publisher, collection='Catalogue')


def curated(row, appid=''):
    result = dict.fromkeys(FIELDS, '')
    result.update(boosteroid_id=row['id'], title=row['title'],
                  boosteroid_collection=row['collection'], steam_appid=appid,
                  api_status='ok' if appid else 'not_steam',
                  content_type='game' if appid else '',
                  is_free='false', store_url=row['store_urls'],
                  availability='true' if appid else 'unknown_not_steam')
    if appid:
        result.update(short_description='Description', price_current='19.99',
                      controller_support='full', steam_tags='Action',
                      cover_image=f'https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/{appid}/header.jpg?t=123')
    return result


class CrossStoreTests(unittest.TestCase):
    def setUp(self):
        self.source = {'1': raw('1', 'Example (Xbox)', 'xbox', 'https://xbox.com/example'),
                       '2': raw('2', 'Example', 'steam', 'https://store.steampowered.com/app/10/')}
        self.full = {k: curated(v, '10' if k == '2' else '') for k, v in self.source.items()}
        self.steam = {'2': self.full['2']}

    def report(self):
        return audit(self.source, self.full, self.steam)

    def decision(self):
        m = self.report()[0]['candidates'][0]
        return dict(version=1, denied=[], approved=[dict(
            target_id='1', donor_id='2', fingerprint=m['fingerprint'],
            fields=['short_description', 'cover_image'], evidence='Reviewed game identity',
            permission='Documented permission for private test')])

    def test_explicit_reuse_preserves_store_and_steam_rows(self):
        records = self.report()
        self.assertEqual(records[0]['status'], 'reviewable')
        result, applied = apply_review(records, self.full, self.decision())
        self.assertEqual(result['2'], self.full['2'])
        self.assertEqual(self.full['1']['short_description'], '')
        self.assertEqual(result['1']['short_description'], 'Description')
        self.assertEqual(result['1']['cover_image'], self.full['2']['cover_image'])
        self.assertEqual(applied[0]['copied_fields'], ['short_description', 'cover_image'])
        for key in FIELDS:
            if key not in ('short_description', 'cover_image'):
                self.assertEqual(result['1'][key], self.full['1'][key])

    def test_no_automatic_copy_and_denial(self):
        records = self.report()
        result, applied = apply_review(records, self.full,
                                       dict(version=1, approved=[], denied=['1']))
        self.assertEqual(result, self.full)
        self.assertEqual(applied, [])
        review = self.decision()
        review['denied'] = ['1']
        with self.assertRaises(ValueError):
            apply_review(records, self.full, review)

    def test_stale_review_and_unapproved_fields_rejected(self):
        decision = self.decision()
        self.source['1']['store_urls'] += '/changed'
        with self.assertRaises(ValueError):
            apply_review(self.report(), self.full, decision)
        decision = self.decision()
        decision['approved'][0]['fields'] = ['price_current']
        with self.assertRaises(ValueError):
            apply_review(self.report(), self.full, decision)

    def test_title_only_and_conflicting_companies(self):
        self.source['1']['developer'] = ''
        self.source['1']['publisher'] = ''
        self.assertEqual(self.report()[0]['status'], 'insufficient_evidence')
        self.source['1']['developer'] = 'Different'
        self.source['1']['publisher'] = 'Publisher'
        self.assertEqual(self.report()[0]['status'], 'insufficient_evidence')

    def test_ambiguous_and_variant(self):
        self.source['3'] = raw('3', 'Example (Steam)', 'steam', 'https://store.steampowered.com/app/11/')
        self.full['3'] = curated(self.source['3'], '11')
        self.steam['3'] = self.full['3']
        self.assertEqual(self.report()[0]['status'], 'ambiguous')
        del self.source['3'], self.full['3'], self.steam['3']
        for k in ('1', '2'):
            self.source[k]['title'] = self.full[k]['title'] = 'Example Beta'
        self.assertEqual(self.report()[0]['status'], 'insufficient_evidence')

    def test_invalid_cached_identity_and_snapshot(self):
        self.full['2']['api_status'] = 'appid_redirect'
        self.assertEqual(self.report()[0]['status'], 'insufficient_evidence')
        self.full['1']['title'] = 'Stale'
        with self.assertRaises(ValueError):
            self.report()

    def test_image_url_validation(self):
        valid = self.full['2']['cover_image']
        self.assertTrue(safe_cover(valid, '10'))
        for url in (valid.replace('/10/', '/11/'), valid.replace('https:', 'http:'),
                    valid + '&signature=secret', valid.replace('shared.akamai.steamstatic.com', 'evil.example'),
                    valid.replace('https://', 'https://user:pass@')):
            self.assertFalse(safe_cover(url, '10'))

    def test_normalization_preserves_editions(self):
        self.assertEqual(normalize_title('Example Deluxe Edition (Xbox)'), 'example deluxe edition')
        self.assertEqual(normalize_title('Example (Epic)'), 'example')


if __name__ == '__main__':
    unittest.main()
