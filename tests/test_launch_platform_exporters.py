"""Offline checks of identical browser export platform helpers (no network)."""
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


class LaunchPlatformExporterTests(unittest.TestCase):
    def test_both_exporters_resolve_platforms(self):
        blocks = []
        for name in ('src-js/export_boosteroid_catalogue.js', 'src-ext/exporter.js'):
            source = (ROOT / name).read_text(encoding='utf-8')
            start = source.index('  function platformLookup(')
            end = source.index('  function makeCsv(', start)
            blocks.append(source[start:end])
            self.assertEqual(source.count("getJson('/api/v1/boostore/applications/platforms', headers)"), 1)
        self.assertEqual(*blocks)
        node = shutil.which('node')
        if not node:
            self.skipTest('Node not available for offline JavaScript helper execution')
        script = blocks[0] + """
const assert = require('node:assert/strict');
const names = platformLookup({data:[{id:6,name:'Steam'},{id:18,name:'Xbox'},{id:8,name:'Epic Games Store'}]});
assert.equal(launchPlatforms({id:1150,platform:[6],stores:null},names),'Steam');
assert.equal(launchPlatforms({id:2501,platform:[18],stores:null},names),'Xbox');
assert.equal(launchPlatforms({id:58,platform:[6],stores:{steam:'https://store.steampowered.com/app/1/'}},names),'Steam');
assert.equal(launchPlatforms({id:2292,platform:[6],stores:{fanatical:'x',steam:'y'}},names),'Steam');
assert.equal(launchPlatforms({platform:[6,18,6,99]},names),'Steam|Xbox');
assert.equal(launchPlatforms({platform:[99]},names),'');
assert.equal(launchPlatforms({},names),'');
assert.equal(launchPlatforms({platform:[6]},platformLookup(null)),'');
"""
        subprocess.run([node, '-e', script], check=True, capture_output=True)
