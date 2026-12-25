const {test} = require('node:test');
const assert = require('node:assert/strict');
const {inspect} = require('./probe');

test('only selected zone and search lists are inspected; actions are never invoked', async () => {
  const calls = [], output = [];
  const core = {services: {
    RoonApiTransport: {get_zones(cb) {cb(false, {zones: [
      {display_name:'Desk', zone_id:'1'}, {display_name:'Private', now_playing:{secret:true}}
    ]});}},
    RoonApiBrowse: {
      browse(args, cb) {calls.push(args); cb(false, {action:'list', list:{}});},
      load(args, cb) {cb(false, {items: calls.length === 1 ?
        [{item_key:'query', input_prompt:{prompt:'Search'}}] : [{item_key:'play', hint:'action'}]});}
    }
  }};
  await inspect(core, 'Mahler', 'Desk', async () => '1', row => output.push(row));
  assert.deepEqual(calls.map(c => [c.item_key, c.input]), [[undefined, undefined], ['query','Mahler']]);
  assert.equal(output[0].now_playing, null);
  assert.equal(JSON.stringify(output).includes('secret'), false);
});
