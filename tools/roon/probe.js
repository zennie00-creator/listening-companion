'use strict';

const { performance } = require('node:perf_hooks');
const { parseArgs } = require('node:util');

const PAGE = 50;
const MAX_ITEMS = 200;
const SEARCH_LABEL = /search|검색/i;
const SETTINGS_LABEL = /settings|설정/i;
const ALBUM_LABEL = /^(albums|앨범)$/i;
// Roon also lists its best match as a category, so only known labels may appear in the summary.
const CATEGORY_LABEL = /^(artists|albums|tracks|works|composers|performers|playlists|genres|labels|tags|internet radio|아티스트|앨범|트랙|작품|작곡가|재생목록|장르)$/i;

// Every request goes through here. No zone is ever sent to Browse: Roon requires
// zone_or_output_id for playback, so leaving it out is a second guard next to openable().
async function request(service, method, ...args) {
  let timer;
  const start = performance.now();
  try {
    return await new Promise((resolve, reject) => {
      timer = setTimeout(() => reject(Object.assign(new Error(method + ' timed out'), {status: 'timeout'})), 8000);
      service[method](...args, (error, body) => error ?
        reject(Object.assign(new Error(String(error)), {status: 'provider_error'})) : resolve(body));
    });
  } finally {
    clearTimeout(timer);
    if (require.main === module) console.error(method, Math.round(performance.now() - start), 'ms');
  }
}

const openable = item => Boolean(item && item.item_key && item.hint === 'list' && !item.input_prompt);
const isSearchPrompt = item => Boolean(item.item_key && item.input_prompt && !item.input_prompt.is_password &&
  !['action', 'action_list'].includes(item.hint) &&
  (SEARCH_LABEL.test(item.input_prompt.prompt || '') || SEARCH_LABEL.test(item.title || '')));

async function inspectZone(core, zoneName, show) {
  const { zones } = await request(core.services.RoonApiTransport, 'get_zones');
  const matching = zones.filter(zone => zone.display_name === zoneName || zone.zone_id === zoneName);
  if (matching.length === 1) {
    const zone = matching[0];
    show({zone_id: zone.zone_id, state: zone.state, now_playing: zone.now_playing || null});
  } else {
    show({select_zone: zones.map(({display_name, zone_id}) => ({display_name, zone_id}))});
  }
}

// A session has its own key, and browse and load must both carry it.
function openSession(core, hierarchy) {
  const service = core.services.RoonApiBrowse;
  const session = {hierarchy, multi_session_key: 'lc-probe-' + Math.random().toString(36).slice(2)};
  return {
    async go(navigation) {
      const page = await request(service, 'browse', {...session, ...navigation});
      if (page.action === 'message') return {status: page.is_error ? 'error' : 'message', message: page.message};
      if (page.action !== 'list' || !page.list) return {status: page.action};
      if (page.list.hint === 'action_list') return {status: 'action_list', pushed: true};
      const items = [];
      while (items.length < MAX_ITEMS) {
        const { items: next } = await request(service, 'load', {...session, offset: items.length, count: PAGE});
        items.push(...next);
        if (next.length < PAGE || items.length >= page.list.count) break;
      }
      return {status: 'list', pushed: true, list: page.list, items};
    },
    back: () => request(service, 'browse', {...session, pop_levels: 1})
  };
}

// Reads each result category, and optionally the track list of the first albums.
async function readResults(session, page, {query, path, albums, show}) {
  const report = {query, path, status: page.status, message: page.message, categories: []};
  if (page.status !== 'list') return report;
  show({query, path, list: page.list, items: page.items});
  for (const category of page.items.filter(openable)) {
    const row = {title: CATEGORY_LABEL.test(category.title) ? category.title : '(제목 가림)'};
    report.categories.push(row);
    try {
      const opened = await session.go({item_key: category.item_key});
      row.status = opened.status;
      if (opened.status === 'list') {
        const trail = [...path, category.title];
        const usable = opened.items.filter(item => item.item_key && item.hint !== 'header');
        show({query, path: trail, list: opened.list, items: opened.items});
        Object.assign(row, {total: opened.list.count, loaded: opened.items.length, usable: usable.length,
          distinct_display: new Set(usable.map(item => JSON.stringify([item.title, item.subtitle]))).size,
          with_subtitle: usable.filter(item => item.subtitle).length,
          with_image: usable.filter(item => item.image_key).length,
          fields: [...new Set(usable.flatMap(Object.keys))].sort()});
        if (ALBUM_LABEL.test(category.title)) {
          for (const album of usable.filter(openable).slice(0, albums)) {
            const detail = await session.go({item_key: album.item_key});
            if (detail.status === 'list') {
              show({query, path: [...trail, album.title], list: detail.list, items: detail.items});
              row.albums_opened = (row.albums_opened || 0) + 1;
            }
            if (detail.pushed) await session.back();
          }
        }
      }
      if (opened.pushed) await session.back();
    } catch (error) {
      row.status = error.status || 'error';
      row.error = error.message;
      report.status = 'incomplete';
      return report; // The server-side position is unknown now; later keys could be misread.
    }
  }
  if (!report.categories.some(row => row.usable)) report.status = 'no_results';
  return report;
}

// Search hierarchy: input and pop_all belong in the same call. Sending the input after
// a separate reset returns a "No Results" placeholder.
async function searchHierarchy(core, query, options) {
  const session = openSession(core, 'search');
  const page = await session.go({input: query, pop_all: true});
  return [await readResults(session, page, {...options, query, path: ['search']})];
}

// General Browse: find search boxes one level below the root (Library, streaming services).
async function searchPrompts(core, query, options) {
  const session = openSession(core, 'browse');
  const root = await session.go({pop_all: true});
  if (root.status !== 'list') return [{query, path: ['browse'], status: root.status, message: root.message, categories: []}];
  const reports = [];
  for (const [index, section] of root.items.entries()) {
    if (!openable(section) || SETTINGS_LABEL.test(section.title)) continue;
    const path = ['browse', section.title];
    try {
      const top = await session.go({pop_all: true}); // fresh keys for every section
      const current = top.items && top.items[index];
      if (!openable(current) || current.title !== section.title) throw new Error('Browse root changed');
      const page = await session.go({item_key: current.item_key});
      const prompt = page.status === 'list' && page.items.find(isSearchPrompt);
      if (!prompt) continue;
      const found = await session.go({item_key: prompt.item_key, input: query});
      reports.push(await readResults(session, found, {...options, query, path: [...path, prompt.title]}));
    } catch (error) {
      reports.push({query, path, status: error.status || 'error', message: error.message, categories: []});
    }
  }
  return reports.length ? reports : [{query, path: ['browse'], status: 'no_search_prompt', categories: []}];
}

async function inspect(core, {queries, zone, path = 'search', albums = 0}, show) {
  if (zone) await inspectZone(core, zone, show);
  const summary = [];
  const routes = {search: [searchHierarchy], browse: [searchPrompts], both: [searchHierarchy, searchPrompts]}[path];
  for (const query of queries) {
    for (const route of routes) {
      try {
        summary.push(...await route(core, query, {albums, show}));
      } catch (error) {
        summary.push({query, path: [route === searchHierarchy ? 'search' : 'browse'],
          status: error.status || 'error', message: error.message, categories: []});
      }
    }
  }
  return summary;
}

function parse(argv) {
  const { values, positionals } = parseArgs({args: argv, allowPositionals: true, options: {
    also: {type: 'string', multiple: true, default: []},
    path: {type: 'string', default: 'search'},
    albums: {type: 'string', default: '0'}
  }});
  const [query, zone, ...rest] = positionals;
  const albums = Number(values.albums);
  if (!query || !query.trim() || rest.length || !['search', 'browse', 'both'].includes(values.path) ||
      !Number.isInteger(albums) || albums < 0 || albums > 5) {
    throw new Error('사용법: npm start -- "검색어" ["구역 이름 또는 ID"] [--also "다른 검색어"] [--path search|browse|both] [--albums 0-5]');
  }
  return {queries: [query, ...values.also], zone, path: values.path, albums};
}

function main() {
  const options = parse(process.argv.slice(2));
  const Roon = require('node-roon-api');
  const Browse = require('node-roon-api-browse');
  const Transport = require('node-roon-api-transport');
  let state = {};
  const roon = new Roon({
    extension_id: 'org.listeningcompanion.metadata-probe', display_name: 'Listening Companion Metadata Probe',
    display_version: '0.2.0', publisher: 'Listening Companion', email: '', log_level: 'none',
    get_persisted_state: () => state, set_persisted_state: value => { state = value; },
    core_unpaired: () => process.exit(1),
    core_paired: async core => {
      let code = 0;
      try {
        const summary = await inspect(core, options,
          row => console.log(JSON.stringify({...row, observedAt: new Date().toISOString()})));
        // stderr, so a tee'd capture on stdout keeps only observations.
        console.error('\n요약 (음반 제목과 식별자 없음):\n' + JSON.stringify(summary, null, 2));
        if (!summary.some(row => row.status === 'list')) code = 2;
      } catch (error) {
        console.error(error.message);
        code = 1;
      }
      process.stdout.write('', () => process.exit(code));
    }
  });
  roon.init_services({required_services: [Browse, Transport]});
  console.error('Roon 설정 → Extensions에서 승인하세요. 종료는 Ctrl+C입니다.');
  roon.start_discovery();
}

module.exports = {inspect, parse, openSession, openable, ALBUM_LABEL};
if (require.main === module) {
  try { main(); } catch (error) { console.error(error.message); process.exitCode = 1; }
}
