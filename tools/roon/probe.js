'use strict';

const { performance } = require('node:perf_hooks');

async function request(service, method, ...args) {
  let timer;
  const start = performance.now();
  try {
    return await new Promise((resolve, reject) => {
      timer = setTimeout(() => reject(new Error(method + ' timed out')), 8000);
      service[method](...args, (error, body) => error ? reject(new Error(String(error))) : resolve(body));
    });
  } finally {
    clearTimeout(timer);
    console.error(method, Math.round(performance.now() - start), 'ms');
  }
}

async function inspect(core, query, zoneName, ask, show) {
  const transport = core.services.RoonApiTransport;
  const browse = core.services.RoonApiBrowse;
  const { zones } = await request(transport, 'get_zones');
  const matching = zones.filter(zone => zone.display_name === zoneName || zone.zone_id === zoneName);
  if (matching.length === 1) {
    const zone = matching[0];
    show({zone_id: zone.zone_id, state: zone.state, now_playing: zone.now_playing || null});
  } else {
    show({select_zone: zones.map(({display_name, zone_id}) => ({display_name, zone_id}))});
  }
  const session = {hierarchy: 'search', multi_session_key: 'listening-companion-probe'};
  let navigation = {pop_all: true};
  let searched = false;
  while (true) {
    const page = await request(browse, 'browse', {...session, ...navigation});
    if (page.action !== 'list' || !page.list || page.list.hint === 'action_list') {
      show({stopped_at: page.action});
      return;
    }
    const { items } = await request(browse, 'load', {...session, offset: 0, count: 50});
    show({list: page.list, items});
    const prompts = items.filter(i => i.input_prompt && !i.input_prompt.is_password &&
      !['action', 'action_list'].includes(i.hint));
    if (!searched && prompts.length === 1) {
      navigation = {item_key: prompts[0].item_key, input: query};
      searched = true;
      continue;
    }
    if (!searched && !prompts.length && navigation.pop_all) {
      navigation = {input: query};
      searched = true;
      continue;
    }
    const choice = await ask('목록을 열 번호 (1부터), 종료는 Enter: ');
    if (!choice.trim()) return;
    const item = items[Number(choice) - 1];
    if (!item || !item.item_key || item.hint !== 'list' || item.input_prompt) {
      show({stopped_at: 'Only list navigation is allowed'});
      return;
    }
    navigation = {item_key: item.item_key};
  }
}

async function main() {
  const [query, zone] = process.argv.slice(2);
  if (!query || !zone) throw new Error('사용법: npm start -- "검색어" "구역 이름 또는 ID"');
  const Roon = require('node-roon-api');
  const Browse = require('node-roon-api-browse');
  const Transport = require('node-roon-api-transport');
  const rl = require('node:readline/promises').createInterface({input: process.stdin, output: process.stderr});
  let state = {};
  const roon = new Roon({
    extension_id: 'org.listeningcompanion.metadata-probe', display_name: 'Listening Companion Metadata Probe',
    display_version: '0.1.0', publisher: 'Listening Companion', email: '', log_level: 'none',
    get_persisted_state: () => state, set_persisted_state: value => { state = value; },
    core_unpaired: () => process.exit(1),
    core_paired: async core => {
      try {
        await inspect(core, query, zone, question => rl.question(question), row => console.log(JSON.stringify({...row, observedAt: new Date().toISOString()})));
        process.exitCode = 0;
      } catch (error) {
        console.error(error.message);
        process.exitCode = 1;
      } finally {
        rl.close();
        process.exit(process.exitCode);
      }
    }
  });
  roon.init_services({required_services: [Browse, Transport]});
  console.error('Roon 설정 → Extensions에서 승인하세요. 종료는 Ctrl+C입니다.');
  roon.start_discovery();
}
module.exports = {inspect};
if (require.main === module) main().catch(error => {console.error(error.message); process.exitCode = 1;});
