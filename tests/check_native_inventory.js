// Offline logic and parity check; no browser or network calls.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const paths = ['src-js/export_boosteroid_catalogue.js', 'src-ext/exporter.js'];
const helpers = paths.map(path => {
  const script = fs.readFileSync(path, 'utf8');
  new Function(script);
  const start = script.indexOf('  function inspectFields(games) {');
  const end = script.indexOf('  async function getJson', start);
  assert.ok(start >= 0 && end > start);
  return script.slice(start, end);
});
assert.equal(helpers[0], helpers[1]);
const inspect = new Function(helpers[0] + '\nreturn inspectFields;')();
const result = inspect([
  {id: 1, name: 'Never serialized', headerImage: 'https://example.com/?signature=secret',
   controller: true, description: 'Secret text', authorization: 'secret', unknownSecret: 'secret'},
  {id: 2, controller: false, headerImage: null, artwork: {token: 'secret'}}
]);
assert.deepEqual(JSON.parse(JSON.stringify(result)), {
  artwork: {object: 1}, controller: {boolean: 2}, description: {string: 1},
  headerImage: {string: 1, null: 1}, id: {number: 2}, name: {string: 1}
});
assert.ok(!JSON.stringify(result).includes('secret'));
console.log('Native discovery parity and sanitized inventory passed.');
