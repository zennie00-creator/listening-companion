const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const os = require('node:os');
const path = require('node:path');
const {view, composerOnly, albumPerformers, performerCache, createServer, stateFile, parse, hostNames, stayConnected, forgetFailed, meter} = require('./now');

const zone = (name, state, line1, extra = {}) => ({display_name: name, zone_id: 'id-' + name, state,
  now_playing: line1 && {three_line: {line1, line2: '[[7|Artist A]] / Artist B', line3: 'Album'}, seek_position: 0, length: 60, image_key: 'k'}, ...extra});

async function serve(core, wanted, use, names) {
  const server = createServer(() => core, wanted, null, names);
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  const { port } = server.address();
  const get = (url, headers = {}, method = 'GET') => new Promise((resolve, reject) => http.request({port, host: '127.0.0.1', path: url, method, headers}, res => {
    let body = ''; res.on('data', d => { body += d; }); res.on('end', () => resolve({status: res.statusCode, headers: res.headers, body}));
  }).on('error', reject).end());
  try { await use(get, port); } finally { server.close(); }
}
const coreWith = zones => ({services: {RoonApiTransport: {get_zones: cb => cb(false, {zones})}}});

test('playing zones come first, stopped zones are left out and link markup is removed', () => {
  const rows = view([zone('A', 'paused', 'Two'), zone('B', 'stopped', 'Old'), zone('C', 'playing', 'One'), zone('D', 'playing')]);
  assert.deepEqual(rows.map(r => r.zone), ['C', 'A']);
  assert.deepEqual([rows[0].artists, rows[0].album, rows[0].position], ['Artist A / Artist B', 'Album', 0]);
  assert.equal(JSON.stringify(rows).includes('id-'), false);
});

test('missing lines stay empty, as with radio', () => {
  const [row] = view([{display_name: 'R', state: 'playing', now_playing: {three_line: {line1: 'Station'}}}]);
  assert.deepEqual([row.track, row.artists, row.album, row.position, row.length], ['Station', '', '', null, null]);
});

test('a chosen zone hides the others and a wrong name is reported', async () => {
  const core = coreWith([zone('A', 'playing', 'One'), zone('B', 'playing', 'Secret')]);
  await serve(core, 'A', async get => assert.equal((await get('/now')).body.includes('Secret'), false));
  await serve(core, 'X', async get => assert.deepEqual(JSON.parse((await get('/now')).body).zones, []));
});

test('other host names and writes are refused, and no cross-site access is granted', async () => {
  await serve(coreWith([zone('A', 'playing', 'One')]), undefined, async get => {
    assert.equal((await get('/now', {host: 'evil.example'})).status, 403);
    assert.equal((await get('/now', {}, 'POST')).status, 405);
    assert.equal((await get('/constructor')).status, 404);
    const ok = await get('/now');
    assert.equal(ok.status, 200);
    assert.equal(ok.headers['access-control-allow-origin'], undefined);
  });
});

test('no connection and a Roon error give a message without tracks', async () => {
  await serve(null, undefined, async get => assert.match(JSON.parse((await get('/now')).body).message, /승인/));
  const broken = {services: {RoonApiTransport: {get_zones: cb => cb('NetworkError')}}};
  await serve(broken, undefined, async get => assert.match(JSON.parse((await get('/now')).body).message, /응답하지/));
});

test('get_zones is the only transport request', () => {
  const source = fs.readFileSync(path.join(__dirname, 'now.js'), 'utf8');
  assert.deepEqual([...source.matchAll(/RoonApiTransport\.(\w+)/g)].map(m => m[1]), ['get_zones']);
});

test('the approval file is private and survives a restart', () => {
  const file = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'lc-')), 'sub', 'state.json');
  assert.deepEqual(stateFile(file).load(), {});
  stateFile(file).save({tokens: {a: 'b'}});
  assert.deepEqual(stateFile(file).load(), {tokens: {a: 'b'}});
  assert.equal(fs.statSync(file).mode & 0o777, 0o600);
});

test('the app address must be https, or this computer, and loses any query', () => {
  assert.deepEqual(parse(['청음실', '--app', 'https://app.example/?a=1#x']), {zone: '청음실', app: 'https://app.example/', lan: false, stats: false, server: null});
  assert.equal(parse(['--app', 'http://localhost:8501']).app, 'http://localhost:8501/');
  assert.equal(parse([]).app, null);
  for (const bad of ['http://app.example', 'javascript:alert(1)', 'https://u:p@app.example', 'x']) assert.throws(() => parse(['--app', bad]));
});

test('home network access is off by default and covers only this device\'s names', async () => {
  const nets = {lo: [{family: 'IPv4', address: '127.0.0.1'}], wlan0: [{family: 'IPv4', address: '192.168.50.9'}, {family: 'IPv6', address: 'fe80::1'}]};
  assert.deepEqual(hostNames(false, nets, 'Pi'), ['127.0.0.1', 'localhost']);
  assert.deepEqual(hostNames(true, nets, 'Pi.local'), ['localhost', '127.0.0.1', '192.168.50.9', 'pi', 'pi.local']);
  await serve(coreWith([]), undefined, async (get, port) => {
    assert.equal((await get('/now', {host: `Pi.local:${port}`})).status, 200);
    assert.equal((await get('/now', {host: `evil.example:${port}`})).status, 403);
  }, () => hostNames(true, nets, 'pi'));
});

test('a fixed server address is parsed and retried after a refusal and after a drop', async () => {
  assert.deepEqual(parse(['--server', '192.168.50.2']).server, {host: '192.168.50.2', port: 9330});
  assert.deepEqual(parse(['--lan', '--server', 'roon.local:9100']).server, {host: 'roon.local', port: 9100});
  for (const bad of ['http://x', 'a b', 'x:99999']) assert.throws(() => parse(['--server', bad]));
  let tries = 0;
  await new Promise(done => stayConnected({ws_connect({host, onclose, onerror}) {
    assert.equal(host, 'h');
    tries++;
    if (tries === 1) { onerror(); onerror(); } else if (tries === 2) onclose(); else done();
  }}, {host: 'h', port: 1}, 5));
  assert.equal(tries, 3);
});

test('a failed discovered connection is forgotten so the next scan can retry it', () => {
  const failed = {}, good = {}, roon = {_sood_conns: {a: failed, b: good}};
  forgetFailed(roon, failed);
  assert.deepEqual(Object.keys(roon._sood_conns), ['b']);
});

test('usage is measured per interval and restarts with a new connection', () => {
  const readings = [[0n, 0, 0], [60n, 300000, 50], [120n, 300000, 50]].map(([s, user, mb]) => ({time: s * 1000000000n, cpu: {user, system: 0}, rss: mb * 1048576}));
  const measure = meter(() => readings.shift());
  assert.deepEqual(measure({bytesRead: 10240, bytesWritten: 2048}), {seconds: 60, connected: true, cpu_percent_of_one_core: 0.5,
    memory_mb: 50, roon_received_kb: 10, roon_sent_kb: 2});
  const second = measure({bytesRead: 1024, bytesWritten: 0});
  assert.deepEqual([second.cpu_percent_of_one_core, second.roon_received_kb], [0, 1]);
});

const concerto = {artists: 'Ludwig van Beethoven', album: 'Beethoven: Violin Concerto', track: 'I. Allegro'};

test('a lone composer is recognised; performers and pop artists are not', () => {
  assert.equal(composerOnly(concerto), true);
  assert.equal(composerOnly({...concerto, artists: 'Violinist / Ludwig van Beethoven'}), false);
  assert.equal(composerOnly({artists: 'Singer Name', album: 'Album', track: 'Song: Part 1'}), false);
  assert.equal(composerOnly({artists: '', album: 'Beethoven: X', track: ''}), false);
});

function albumCore(albums) {
  const calls = []; let items = [];
  return {calls, services: {RoonApiBrowse: {
    browse(o, cb) {
      calls.push(o);
      items = o.input ? [{title: 'Albums', hint: 'list', item_key: 'c'}] : albums.map(([title, subtitle], i) => ({title, subtitle, hint: 'list', item_key: 'a' + i}));
      cb(false, {action: 'list', list: {title: 'x', count: items.length}});
    },
    load: (o, cb) => cb(false, {items})
  }}};
}

test('performers come from the only album with the same title', async () => {
  const core = albumCore([['Beethoven: Violin Concerto', '[[1|Example Violinist]], [[2|Ludwig van Beethoven]], [[3|Example Orchestra]]'], ['Other', 'Someone']]);
  assert.equal(await albumPerformers(core, concerto), 'Example Violinist / Example Orchestra');
  assert.deepEqual(core.calls.map(c => c.item_key), [undefined, 'c']); // no album or action is opened
  assert.equal(core.calls.some(c => 'zone_or_output_id' in c), false);
  const same = ['Beethoven: Violin Concerto', 'A'];
  assert.equal(await albumPerformers(albumCore([same, same]), concerto), '');
  assert.equal(await albumPerformers(albumCore([[same[0], 'Ludwig van Beethoven']]), concerto), '');
});

test('each album is searched once and only when performers are missing', async () => {
  let searches = 0;
  const find = performerCache(async () => { searches++; return 'Example Violinist'; });
  assert.equal(find({}, concerto), '');
  await new Promise(setImmediate);
  assert.equal(find({}, concerto), 'Example Violinist');
  assert.equal(find({}, {artists: 'Singer', album: 'Album', track: 'Song'}), '');
  assert.equal(searches, 1);
});

test('several open pages share one request to Roon', async () => {
  let requests = 0;
  const core = {services: {RoonApiTransport: {get_zones: cb => { requests++; cb(false, {zones: []}); }}}};
  await serve(core, undefined, async get => { await Promise.all([get('/now'), get('/now'), get('/now')]); });
  assert.equal(requests, 1);
});
