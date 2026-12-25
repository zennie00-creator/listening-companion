'use strict';

// Shows what Roon is playing on a small page: for this computer only, or for the home network with --lan.
// Read-only: get_zones, plus an album search when Roon shows a composer without performers.
const fs = require('node:fs');
const http = require('node:http');
const os = require('node:os');
const { parseArgs } = require('node:util');
const { openSession, openable, ALBUM_LABEL } = require('./probe');
const path = require('node:path');

const PORT = 8765;
const RETRY_MS = 5000;
const LINK = /\[\[[^|\[\]]*\|([^\[\]]*)\]\]/g;
const clean = text => String(text || '').replace(LINK, '$1').trim();

// Display text only. Roon does not say which edition or recording session this is.
function view(zones, wanted) {
  const order = ['playing', 'loading', 'paused'];
  return zones
    .filter(zone => zone.now_playing && order.includes(zone.state) && (!wanted || [zone.display_name, zone.zone_id].includes(wanted)))
    .sort((a, b) => order.indexOf(a.state) - order.indexOf(b.state))
    .map(zone => {
      const {three_line: lines = {}, seek_position: position, length} = zone.now_playing;
      return {zone: zone.display_name, state: zone.state, track: clean(lines.line1), artists: clean(lines.line2),
        album: clean(lines.line3), position: position ?? null, length: length ?? null};
    });
}

const words = text => clean(text).normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().match(/[\p{L}\p{N}]+/gu) || [];

// "Ludwig van Beethoven" with an album or track named "Beethoven: ..." is a composer, not a performer.
function composerOnly(row) {
  if (!row.artists || /[\/,;&]/.test(row.artists)) return false;
  const surname = words(row.artists).at(-1);
  return [row.album, row.track].some(title => title.includes(':') && words(title.split(':')[0]).includes(surname));
}

// Names shown on the one album with this exact title. Several such albums, or none, give ''.
async function albumPerformers(core, row) {
  const session = openSession(core, 'search');
  const found = await session.go({input: row.album, pop_all: true});
  const category = (found.items || []).find(item => openable(item) && ALBUM_LABEL.test(item.title));
  if (!category) return '';
  const albums = (await session.go({item_key: category.item_key})).items || [];
  const same = albums.filter(item => words(item.title).join(' ') === words(row.album).join(' '));
  if (same.length !== 1) return '';
  const composer = words(row.artists).join(' ');
  return clean(same[0].subtitle).split(/\s*[\/,;&]\s*/).filter(name => name && words(name).join(' ') !== composer).join(' / ');
}

// Looks each album up once, in the background, so the page never waits for a search.
function performerCache(lookup = albumPerformers) {
  const known = new Map();
  return (core, row) => {
    if (!row.album || !composerOnly(row)) return '';
    const key = JSON.stringify([row.album, row.artists]);
    if (!known.has(key)) {
      if (known.size >= 100) known.clear();
      known.set(key, '');
      lookup(core, row).then(names => known.set(key, names),
        () => setTimeout(() => known.delete(key), 60000).unref());
    }
    return known.get(key);
  };
}

function getZones(core) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('get_zones timed out')), 5000);
    core.services.RoonApiTransport.get_zones((error, body) => {
      clearTimeout(timer);
      if (error) reject(new Error(String(error))); else resolve(body.zones);
    });
  });
}

const PAGE = `<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>지금 듣는 곡</title><link rel="stylesheet" href="/style.css">
<main><h1>지금 듣는 곡</h1><p id="status" role="status">Roon 연결을 확인하고 있습니다.</p><div id="zones"></div>
<p class="note">Roon이 표시한 글자 그대로입니다. 판본과 녹음 연도는 알 수 없습니다. ‘감상 쓰기’를 누를 때만 그 곡의 앨범·연주자·곡명이 감상실 앱으로 전달되고, 저장은 앱에서 직접 합니다.</p></main>
<script src="/page.js"></script></html>`;

const STYLE = `:root{color-scheme:light dark;font-family:system-ui,sans-serif}
main{max-width:40rem;margin:3rem auto;padding:0 1.25rem}h1{font-size:1.1rem}
article{border-top:1px solid #8886;padding:1.25rem 0}h2{font-size:1.6rem;margin:.3rem 0;overflow-wrap:anywhere}
summary{cursor:pointer;padding:1rem 0;border-top:1px solid #8886}details h2{font-size:1.1rem}
p{margin:.3rem 0;overflow-wrap:anywhere}.meta,.note{font-size:.9rem;opacity:.75}.note{margin-top:2rem}
textarea.copy{position:fixed;top:0;opacity:0;font-size:16px}
button{font:inherit;padding:.5rem .9rem;margin-top:.7rem}a{display:inline-block;margin-right:1rem}`;

const SCRIPT = `'use strict';
const el = (tag, text, cls) => { const e = document.createElement(tag); e.textContent = text; if (cls) e.className = cls; return e; };
const time = s => Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0');
const states = {playing: '재생 중', loading: '불러오는 중', paused: '일시정지'};
const status = document.getElementById('status'), box = document.getElementById('zones');
let shown = '';
async function copyText(text) {
  if (navigator.clipboard) return navigator.clipboard.writeText(text);
  // Browsers offer the clipboard API only on https or this computer, not on a home network address.
  const area = el('textarea', text); area.readOnly = true; area.className = 'copy';
  document.body.append(area); area.select(); area.setSelectionRange(0, text.length);
  const done = document.execCommand('copy'); area.remove();
  if (!done) throw new Error('copy');
}
async function refresh() {
  try {
    const data = await (await fetch('/now')).json();
    status.textContent = data.message;
    const key = JSON.stringify(data.zones.map(z => [z.zone, z.state === 'paused', z.track, z.artists, z.album, z.performers, z.composerOnly]));
    if (key !== shown) {
      shown = key;
      const open = box.querySelector('details')?.open;
      const cards = data.zones.map(z => {
        const text = [z.album, [z.artists, z.performers].filter(Boolean).join(' / '), z.track].filter(Boolean).join('\\n');
        const card = el('article', ''), copy = el('button', '감상 기록용으로 복사');
        copy.onclick = async () => {
          try {
            await copyText(text);
            copy.textContent = '복사했습니다';
          } catch { copy.textContent = '복사하지 못했습니다. 글자를 직접 선택해 주세요'; }
          setTimeout(() => { copy.textContent = '감상 기록용으로 복사'; }, 3000);
        };
        card.append(el('p', '', 'meta'), el('h2', z.track || '제목 표시 없음'), el('p', z.artists), el('p', z.album));
        if (z.performers) card.append(el('p', '앨범 검색에서 찾은 연주자: ' + z.performers));
        else if (z.composerOnly) card.append(el('p', 'Roon이 작곡가만 표시했습니다. 연주자는 감상에 직접 적어 주세요.', 'meta'));
        if (data.app) {
          const link = el('a', '감상 쓰기'), url = new URL(data.app);
          url.searchParams.set('now', text); link.href = url; link.target = '_blank'; link.rel = 'noopener noreferrer';
          card.append(link);
        }
        card.append(copy);
        return card;
      });
      const playing = cards.filter((_, i) => data.zones[i].state !== 'paused'), paused = cards.filter((_, i) => data.zones[i].state === 'paused');
      box.replaceChildren(...playing);
      if (paused.length) {
        const rest = el('details', ''); rest.open = open ?? !playing.length;
        rest.append(el('summary', '일시정지한 곳 ' + paused.length), ...paused);
        box.append(rest);
      }
    }
    data.zones.forEach((z, i) => {
      const clock = z.position === null ? '' : ' · ' + time(z.position) + (z.length === null ? '' : ' / ' + time(z.length));
      box.querySelectorAll('article')[i].firstChild.textContent = z.zone + ' · ' + states[z.state] + clock;
    });
  } catch {
    status.textContent = '도구가 종료되었습니다. 터미널에서 다시 실행하세요.'; box.replaceChildren(); shown = '';
  }
  setTimeout(next, 3000);
}
// A page in the background asks nothing; it catches up when it is shown again.
function next() {
  if (!document.hidden) return refresh();
  document.addEventListener('visibilitychange', next, {once: true});
}
refresh();`;

const FILES = {'/': ['text/html', PAGE], '/style.css': ['text/css', STYLE], '/page.js': ['text/javascript', SCRIPT]};

// Names by which this device may be opened. With --lan: its own addresses and host name.
function hostNames(lan, interfaces = os.networkInterfaces(), name = os.hostname()) {
  if (!lan) return ['127.0.0.1', 'localhost'];
  const own = Object.values(interfaces).flat().filter(a => a.family === 'IPv4').map(a => a.address);
  const short = name.toLowerCase().replace(/\.local$/, '');
  return ['localhost', ...own, short, short + '.local'];
}

function createServer(currentCore, wanted, app = null, names = () => hostNames(false), performers = performerCache()) {
  // Several open pages share one request to Roon.
  let recent = null;
  const zonesOf = core => {
    if (!recent || recent.core !== core || Date.now() - recent.at > 2000) recent = {core, at: Date.now(), zones: getZones(core)};
    return recent.zones;
  };
  return http.createServer(async (req, res) => {
    const send = (code, type, body) => {
      res.writeHead(code, {'Content-Type': type + '; charset=utf-8', 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
        'Cross-Origin-Resource-Policy': 'same-origin', 'Referrer-Policy': 'no-referrer',
        'Content-Security-Policy': "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"});
      res.end(body);
    };
    // Another website can point its own name at this address; accept only our names.
    const { port } = req.socket.address();
    if (!names().some(name => `${name}:${port}` === (req.headers.host || '').toLowerCase())) return send(403, 'text/plain', 'Forbidden');
    if (req.method !== 'GET') return send(405, 'text/plain', 'Method not allowed');
    if (Object.hasOwn(FILES, req.url)) return send(200, ...FILES[req.url]);
    if (req.url !== '/now') return send(404, 'text/plain', 'Not found');
    const reply = (message, zones = []) => send(200, 'application/json', JSON.stringify({message, zones, app}));
    const core = currentCore();
    if (!core) return reply('Roon을 찾고 있습니다. 처음이라면 Roon 설정 → Extensions에서 승인하세요.');
    try {
      const all = await zonesOf(core);
      if (wanted && !all.some(z => [z.display_name, z.zone_id].includes(wanted))) return reply('지정한 구역을 찾지 못했습니다. 구역 이름을 확인하세요.');
      const zones = view(all, wanted).map(row => ({...row, composerOnly: composerOnly(row), performers: performers(core, row)}));
      reply(zones.length ? 'Roon에 연결되어 있습니다.' : '지금 재생 중인 곡이 없습니다.', zones);
    } catch {
      reply('Roon이 응답하지 않습니다. 잠시 후 다시 확인합니다.');
    }
  });
}

// The approval token stays in one file that only this user can read, so Roon asks once.
function stateFile(file = path.join(os.homedir(), '.listening-companion', 'roon-approval.json')) {
  return {
    load() { try { return JSON.parse(fs.readFileSync(file, 'utf8')); } catch { return {}; } },
    save(state) {
      fs.mkdirSync(path.dirname(file), {recursive: true, mode: 0o700});
      fs.writeFileSync(file, JSON.stringify(state), {mode: 0o600});
      fs.chmodSync(file, 0o600);
    }
  };
}

function parse(argv) {
  const { values, positionals } = parseArgs({args: argv, allowPositionals: true, options: {
    app: {type: 'string'}, server: {type: 'string'}, lan: {type: 'boolean', default: false},
    stats: {type: 'boolean', default: false}
  }});
  let app = null;
  if (values.app !== undefined) {
    const url = URL.canParse(values.app) ? new URL(values.app) : null;
    if (!url || url.username || !(url.protocol === 'https:' || (url.protocol === 'http:' && url.hostname === 'localhost'))) {
      throw new Error('--app에는 감상실 앱의 https 주소를 입력하세요.');
    }
    app = url.origin + url.pathname;
  }
  if (positionals.length > 1) throw new Error('사용법: npm run now -- ["구역 이름"] [--app https://감상실-앱-주소] [--lan] [--stats] [--server Roon서버주소[:포트]]');
  const server = values.server === undefined ? null : /^([A-Za-z0-9.-]+)(?::(\d{1,5}))?$/.exec(values.server);
  if (values.server !== undefined && (!server || Number(server[2]) > 65535)) throw new Error('--server에는 주소 또는 주소:포트를 입력하세요.');
  return {zone: positionals[0], app, lan: values.lan, stats: values.stats, server: server && {host: server[1], port: Number(server[2] || 9330)}};
}

// The SDK reports a connection that never opened through onerror only, so retry on either signal.
function stayConnected(roon, address, delay = RETRY_MS) {
  let timer = null;
  const retry = () => { timer ??= setTimeout(connect, delay); };
  function connect() {
    timer = null;
    roon.ws_connect({...address, onclose: retry, onerror: retry});
  }
  connect();
}

// Discovery keeps a failed connection in its table and would never try that server again.
function forgetFailed(roon, connection) {
  for (const [id, known] of Object.entries(roon._sood_conns || {})) if (known === connection) delete roon._sood_conns[id];
}

// Load of this program alone since the last reading. No titles, names or addresses.
function meter(read = () => ({time: process.hrtime.bigint(), cpu: process.cpuUsage(), rss: process.memoryUsage.rss()})) {
  let last = read(), traffic = [0, 0];
  return socket => {
    const now = read(), seconds = Number(now.time - last.time) / 1e9;
    const cpu = (now.cpu.user + now.cpu.system - last.cpu.user - last.cpu.system) / 1e6;
    const total = socket ? [socket.bytesRead, socket.bytesWritten] : [0, 0];
    // A new connection counts from zero again.
    const moved = total.map((bytes, i) => bytes < traffic[i] ? bytes : bytes - traffic[i]);
    last = now; traffic = total;
    return {seconds: Math.round(seconds), connected: Boolean(socket), cpu_percent_of_one_core: Number((cpu / seconds * 100).toFixed(2)),
      memory_mb: Math.round(now.rss / 1048576), roon_received_kb: Number((moved[0] / 1024).toFixed(1)), roon_sent_kb: Number((moved[1] / 1024).toFixed(1))};
  };
}

function main() {
  const options = parse(process.argv.slice(2));
  const Roon = require('node-roon-api');
  const Browse = require('node-roon-api-browse');
  const Transport = require('node-roon-api-transport');
  const state = stateFile();
  let core = null;
  const server = createServer(() => core, options.zone, options.app, () => hostNames(options.lan));
  server.on('error', error => { console.error(error.code === 'EADDRINUSE' ? `이미 실행 중입니다: http://localhost:${PORT}` : error.message); process.exit(1); });
  server.listen(PORT, options.lan ? '0.0.0.0' : '127.0.0.1', () => {
    const roon = new Roon({
      extension_id: 'org.listeningcompanion.now-playing', display_name: 'Listening Companion Now Playing',
      display_version: '0.2.0', publisher: 'Listening Companion', email: '', log_level: 'none',
      get_persisted_state: state.load, set_persisted_state: state.save,
      core_paired: paired => { core = paired; }, core_unpaired: () => { core = null; },
      moo_onerror: connection => forgetFailed(roon, connection)
    });
    roon.init_services({required_services: [Transport, Browse]});
    if (options.server) stayConnected(roon, options.server); else roon.start_discovery();
    const names = options.lan ? hostNames(true).filter(name => !['localhost', '127.0.0.1'].includes(name)) : ['localhost'];
    if (options.stats) {
      const measure = meter();
      setInterval(() => console.error('사용량 ' + JSON.stringify(measure(core?.moo?.transport?.ws?._socket))), 60000);
    }
    console.error('브라우저에서 여세요 (종료는 Ctrl+C):\n' + names.map(name => `  http://${name}:${PORT}`).join('\n'));
  });
}

module.exports = {view, composerOnly, albumPerformers, performerCache, createServer, stateFile, parse, hostNames, stayConnected, forgetFailed, meter};
if (require.main === module) {
  try { main(); } catch (error) { console.error(error.message); process.exitCode = 1; }
}
