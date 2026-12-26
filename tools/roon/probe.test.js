const {test} = require('node:test');
const assert = require('node:assert/strict');
const {inspect, parse} = require('./probe');

// Synthetic Browse server: a stack of levels per session, keys valid only on the current level.
// It reproduces the reported Roon behaviour that search input sent without pop_all finds nothing.
// Synthetic behaviour is not evidence about a real Roon Server.
const list = (title, children, extra = {}) => ({title, hint: 'list', children, ...extra});
const action = title => ({title, hint: 'action_list', children: [{title: 'Play Now', hint: 'action'}]});
const album = (title, subtitle) => list(title, [action('Play Album'), action('1. Allegro')], {subtitle, image_key: 'img'});

function fakeCore({results = () => [], root = [], fail = () => null, zones = []} = {}) {
  const calls = [], sessions = new Map();
  let serial = 0;
  const level = (title, items, hint) => {
    const id = ++serial;
    return {list: {title, count: items.length, hint}, items: items.map((item, i) => ({...item, item_key: item.item_key === null ? undefined : `${id}:${i}`}))};
  };
  const strip = ({children, ...item}) => item;
  const key = o => o.hierarchy + '/' + o.multi_session_key;
  const browse = {
    browse(o, cb) {
      calls.push(o);
      const error = fail(o, calls);
      if (error) return cb(error);
      const reply = lvl => cb(false, {action: 'list', list: lvl.list});
      const base = () => level('Explore', o.hierarchy === 'browse' ? root : []);
      let stack = sessions.get(key(o));
      if (o.hierarchy === 'search' && o.input !== undefined && !o.item_key) {
        const found = o.pop_all ? results(o.input) : [];
        stack = [level('Search', found.length ? found : [{title: 'No Results'}])];
      } else if (o.pop_all || !stack) stack = [base()];
      else if (o.pop_levels) stack = stack.slice(0, -o.pop_levels);
      else if (o.item_key) {
        const item = stack.at(-1).items.find(i => i.item_key === o.item_key);
        if (!item) return cb('InvalidItemKey');
        if (item.input_prompt) stack = [...stack, level('Search', results(o.input))];
        else if (!item.children) return cb(false, {action: 'none'});
        else stack = [...stack, level(item.title, item.children, item.hint === 'action_list' ? 'action_list' : undefined)];
      }
      sessions.set(key(o), stack);
      reply(stack.at(-1));
    },
    load(o, cb) {
      const top = sessions.get(key(o)).at(-1);
      cb(false, {items: top.items.slice(o.offset, o.offset + o.count).map(strip), offset: o.offset, list: top.list});
    }
  };
  return {calls, core: {services: {RoonApiBrowse: browse, RoonApiTransport: {get_zones: cb => cb(false, {zones})}}}};
}

const mahler = query => query === 'Mahler' ? [
  list('Artists', [list('Gustav Mahler', [])]),
  list('Albums', [album('Mahler: Symphony No. 2', 'Conductor A'), album('Mahler: Symphony No. 2', 'Conductor B')]),
  list('Tracks', [action('I. Allegro maestoso')])
] : [];

async function run(fake, options) {
  const rows = [];
  const summary = await inspect(fake.core, {queries: ['Mahler'], ...options}, row => rows.push(row));
  return {rows, summary};
}

test('search sends input and pop_all together and reads every category', async () => {
  const fake = fakeCore({results: mahler});
  const {rows, summary} = await run(fake);
  assert.deepEqual([fake.calls[0].input, fake.calls[0].pop_all, fake.calls[0].item_key], ['Mahler', true, undefined]);
  assert.equal(summary[0].status, 'list');
  assert.deepEqual(summary[0].categories.map(c => [c.title, c.status, c.usable]),
    [['Artists', 'list', 1], ['Albums', 'list', 2], ['Tracks', 'list', 1]]);
  // Row shape used by the recommendation branch: list.title and items.
  assert.equal(rows.find(r => r.list.title === 'Albums').items[1].subtitle, 'Conductor B');
});

test('the synthetic server returns No Results when input follows a separate reset', async () => {
  const {core} = fakeCore({results: mahler});
  const session = {hierarchy: 'search', multi_session_key: 'old'};
  const call = (method, o) => new Promise(done => core.services.RoonApiBrowse[method]({...session, ...o}, (_, body) => done(body)));
  await call('browse', {pop_all: true});
  await call('browse', {input: 'Mahler'});
  assert.equal((await call('load', {offset: 0, count: 50})).items[0].title, 'No Results');
});

test('actions are never opened and no zone is sent to Browse', async () => {
  const fake = fakeCore({results: mahler, root: [list('Library', [{title: 'Search', input_prompt: {prompt: 'Search'}}])],
    zones: [{display_name: 'Desk', zone_id: 'z1'}]});
  const opened = [];
  const {browse} = fake.core.services.RoonApiBrowse;
  fake.core.services.RoonApiBrowse.browse = (o, cb) => browse(o, (error, body) => {
    if (body?.list) opened.push([body.list.title, body.list.hint]);
    cb(error, body);
  });
  await run(fake, {zone: 'Desk', path: 'both', albums: 2});
  assert.equal(opened.some(([title, hint]) => hint === 'action_list' || title === 'Play Album'), false);
  assert.equal(fake.calls.some(o => 'zone_or_output_id' in o), false);
});

test('no result, provider message, and provider error stay separate', async () => {
  assert.equal((await run(fakeCore())).summary[0].status, 'no_results');
  const message = {services: {RoonApiBrowse: {browse: (_, cb) => cb(false, {action: 'message', message: 'x', is_error: true})}}};
  assert.equal((await run({core: message})).summary[0].status, 'error');
  const down = await run(fakeCore({fail: () => 'NetworkError'}));
  assert.deepEqual([down.summary[0].status, down.summary[0].message], ['provider_error', 'NetworkError']);
});

test('a failure inside a category stops that search and is not reported as success', async () => {
  const {summary} = await run(fakeCore({results: mahler, fail: (o, calls) => calls.length === 4 ? 'InvalidItemKey' : null}));
  assert.equal(summary[0].status, 'incomplete');
  assert.equal(summary[0].categories.at(-1).error, 'InvalidItemKey');
});

test('general Browse finds section search boxes and leaves settings and passwords alone', async () => {
  const box = extra => ({title: 'Search', input_prompt: {prompt: 'Search', ...extra}});
  const fake = fakeCore({results: mahler, root: [
    list('Library', [box()]), list('Genres', [list('Jazz', [])]), list('TIDAL', [box()]),
    list('Account', [box({is_password: true})]), list('Settings', [box()])
  ]});
  const {summary} = await run(fake, {path: 'browse'});
  assert.deepEqual(summary.map(r => [r.path[1], r.status]), [['Library', 'list'], ['TIDAL', 'list']]);
  assert.equal(fake.calls.filter(o => o.input).length, 2);
});

test('album track lists are read only when asked, within the limit', async () => {
  assert.equal((await run(fakeCore({results: mahler}))).summary[0].categories[1].albums_opened, undefined);
  const {rows, summary} = await run(fakeCore({results: mahler}), {albums: 1});
  assert.equal(summary[0].categories[1].albums_opened, 1);
  assert.equal(summary[0].categories[2].usable, 1); // the position is restored for the next category
  assert.ok(rows.some(r => r.items.some(i => i.title === '1. Allegro')));
});

test('long lists are paged up to the cap and the total is kept', async () => {
  const many = () => [list('Albums', Array.from({length: 230}, (_, i) => album('A' + i, 'B')))];
  const {summary} = await run(fakeCore({results: many}));
  assert.deepEqual([summary[0].categories[0].total, summary[0].categories[0].loaded], [230, 200]);
});

test('summary has no album titles or identifiers, and other zones stay private', async () => {
  const {rows, summary} = await run(fakeCore({results: mahler, zones: [
    {display_name: 'Desk', zone_id: 'z1', state: 'stopped'}, {display_name: 'Private', zone_id: 'z2', now_playing: {secret: true}}
  ]}), {zone: 'Desk', albums: 1});
  assert.equal(rows[0].now_playing, null);
  assert.equal(JSON.stringify(rows).includes('secret'), false);
  assert.equal(/Symphony|Conductor|\d+:\d+|z1/.test(JSON.stringify(summary)), false);
});

test('arguments keep the earlier query and zone order', () => {
  assert.deepEqual(parse(['Mahler', '청음실', '--also', '말러', '--path', 'both', '--albums', '1']),
    {queries: ['Mahler', '말러'], zone: '청음실', path: 'both', albums: 1});
  assert.equal(parse(['Mahler']).zone, undefined);
  for (const bad of [[], ['a', 'b', 'c'], ['a', '--path', 'play'], ['a', '--albums', '9']]) assert.throws(() => parse(bad));
});

test('a best match shown as a category has its title hidden, and repeated display rows are counted', async () => {
  const results = () => [list('Private Album', [album('Private Album', 'Someone')]),
    list('Albums', [album('Same', 'Artist'), album('Same', 'Artist'), album('Other', 'Artist')])];
  const {rows, summary} = await run(fakeCore({results}));
  assert.deepEqual(summary[0].categories.map(c => [c.title, c.usable, c.distinct_display]),
    [['(제목 가림)', 1, 1], ['Albums', 3, 2]]);
  assert.equal(JSON.stringify(summary).includes('Private'), false);
  assert.ok(JSON.stringify(rows).includes('Private Album')); // the local capture keeps it
});
