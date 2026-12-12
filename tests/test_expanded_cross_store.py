"""Offline expanded matching tests; no new API calls."""
import unittest
from test_cross_store_matches import raw, curated
from discover_cross_store_groups import (normalized, first_word, discover, confirmed_groups,
                                         numeric_conflicts, effective_decision)


class ExpandedMatchingTests(unittest.TestCase):
    def setUp(self):
        self.source = {
            '1': raw('1', 'Example®: Game', 'steam', 'https://store.steampowered.com/app/10/'),
            '2': raw('2', 'Example Game (Xbox)', 'xbox'),
            '3': raw('3', 'Example Game (Epic)', 'epic'),
            '4': raw('4', 'Example Game (Rockstar)', 'rockstar'),
            '5': raw('5', 'Example Game II', 'xbox'),
            '6': raw('6', 'The Example Remake', 'steam', 'https://store.steampowered.com/app/11/'),
        }
        self.full = {k: curated(v, {'1': '10', '6': '11'}.get(k, '')) for k, v in self.source.items()}
        self.steam = {k: self.full[k] for k in ('1', '6')}

    def run_discovery(self, previous=()):
        return discover(self.source, self.full, self.steam, previous)

    def test_four_store_group_and_first_word(self):
        groups, rows = self.run_discovery()
        self.assertEqual(groups['example game'], ['1', '2', '3', '4'])
        broad = [r for r in rows if r['target_id'] == '5']
        self.assertEqual({r['donor_id'] for r in broad}, {'1', '6'})
        self.assertTrue(all(r['match_strategy'] == 'first_word' for r in broad))
        by_donor = {r['donor_id']: r for r in broad}
        self.assertEqual(by_donor['1']['automatic_confidence'], 'low')
        self.assertEqual(by_donor['1']['rule_decision'], 'manual_review')
        self.assertEqual(by_donor['6']['audit_status'], 'edition_conflict')
        self.assertEqual(by_donor['6']['rule_decision'], 'different_game')
        self.assertTrue(all(not r['manual_decision'] for r in rows))
        self.assertEqual(first_word('The Example'), 'example')
        self.assertNotEqual(normalized('Example II'), normalized('Example III'))

    def test_review_transfer_and_confirmed_groups(self):
        _, rows = self.run_discovery()
        for row in rows:
            if row['target_id'] in {'2', '3', '4'}:
                row['manual_decision'] = 'same_game'
        _, repeated = self.run_discovery(rows)
        self.assertEqual(sum(r['manual_decision'] == 'same_game' for r in repeated), 3)
        self.assertEqual(confirmed_groups(repeated)[0]['ids'], ['1', '2', '3', '4'])
        self.source['2']['developer'] = 'Changed'
        with self.assertRaises(ValueError):
            self.run_discovery(rows)

    def test_multiple_donors_and_conflicts(self):
        self.source['7'] = raw('7', 'Example Game (Steam)', 'steam', 'https://store.steampowered.com/app/12/')
        self.full['7'] = self.steam['7'] = curated(self.source['7'], '12')
        _, rows = self.run_discovery()
        self.assertEqual({r['donor_id'] for r in rows if r['target_id'] == '2'}, {'1', '7'})
        for row in rows:
            if row['target_id'] == '2':
                row['manual_decision'] = 'same_game'
            elif row['target_id'] == '3':
                row['manual_decision'] = 'different_game' if row['donor_id'] == '7' else 'same_game'
        group = confirmed_groups(rows)[0]
        self.assertTrue(group['multiple_steam_appids'])
        self.assertEqual(group['conflicting_rejections'], [['3', '7']])

    def test_numeric_conflicts_only_when_explicit_and_aligned(self):
        for left, right in (
            ('F1 Manager 2023', 'F1 Manager 2024'),
            ('Black Ops 4', 'Black Ops 6'),
            ('Age of Empires II', 'Age of Empires IV'),
            ('Diablo III', 'Diablo 4'),
            ('FIFA 23', 'FIFA 24'),
        ):
            with self.subTest(left=left, right=right):
                self.assertTrue(numeric_conflicts(left, right))
        for left, right in (
            ('Diablo III', 'Diablo 3'),
            ('Game 2', 'Game'),
            ('Game 2', 'Game 2 3'),
            ('Game 2024', 'Game'),
            ('Game 2 (Xbox)', 'Game II (Epic)'),
            ('Game Alpha', 'Game Beta'),
            ('F1 Manager 2024', 'F1 Manager 2024'),
        ):
            with self.subTest(left=left, right=right):
                self.assertEqual(numeric_conflicts(left, right), [])

    def test_conflict_keeps_manual_record_but_excludes_positive_edge(self):
        self.source['5']['title'] = self.full['5']['title'] = 'Example Game II'
        self.source['1']['title'] = self.full['1']['title'] = 'Example Game III'
        _, rows = self.run_discovery()
        pair = next(r for r in rows if r['target_id'] == '5' and r['donor_id'] == '1')
        self.assertEqual(pair['audit_status'], 'numeric_conflict')
        pair['manual_decision'] = 'same_game'
        _, refreshed = self.run_discovery(rows)
        pair = next(r for r in refreshed if r['target_id'] == '5' and r['donor_id'] == '1')
        self.assertEqual(pair['manual_decision'], 'same_game')
        self.assertEqual(effective_decision(pair), 'different_game')
        self.assertEqual(confirmed_groups(refreshed), [])
