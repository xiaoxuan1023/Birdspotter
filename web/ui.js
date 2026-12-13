const $ = id => document.getElementById(id);
const modes = {
  hotspots: {
    title: 'Birds to find', action: 'Find hotspots',
    algorithms: {heap: 'Heap', sort: 'Full sort'}
  },
  new: {
    title: 'Birds you’ve seen', action: 'Discover birds',
    algorithms: {adjacency: 'Adjacency list', scan: 'Full scan'}
  },
  similar: {
    title: 'Compare one bird by state and month', action: 'Compare distributions',
    algorithms: {inverted: 'Inverted index', scan: 'Full scan'}
  }
};
const months = ['All months', ...Array.from({length:12}, (_, i) =>
  new Date(2025, i, 1).toLocaleString('en-US', {month:'long'}))];
const selections = {hotspots: [], new: [], similar: []};
let mode = 'hotspots';
let request = 0;
let search = 0;
let timer;
let options = [];
function element(tag, value, className = '') {
  const node = document.createElement(tag);
  node.textContent = value;
  node.className = className;
  return node;
}
async function api(url) {
  const response = await fetch(url);
  const data = await response.json();
  if (!response.ok) throw Error(data.error || 'Query failed.');
  return data;
}
function status(message = '', error = false) {
  $('message').textContent = message;
  $('message').className = error ? 'error' : '';
}
function resetResults() {
  request++;
  clearDistribution();
  $('results').replaceChildren();
  $('comparison').hidden = true;
  $('run').disabled = $('compare').disabled = false;
  status();
}
function closeSearch() {
  search++;
  clearTimeout(timer);
  options = [];
  $('matches').hidden = true;
  $('browse').setAttribute('aria-expanded', 'false');
  $('matches').replaceChildren();
}
function renderBirds() {
  resetResults();
  closeSearch();
  $('query').value = '';
  $('selected').replaceChildren();
  selections[mode].forEach((bird, i) => {
    const chip = element('span', bird.common, 'chip');
    const remove = element('button', '×');
    remove.type = 'button';
    remove.setAttribute('aria-label', 'Remove ' + bird.common);
    remove.onclick = () => {
      selections[mode].splice(i, 1);
      renderBirds();
    };
    chip.append(remove);
    $('selected').append(chip);
  });
}
function choose(bird) {
  const chosen = selections[mode];
  if (mode === 'similar') selections[mode] = [bird];
  else if (!chosen.some(b => b.common === bird.common)) {
    if (chosen.length >= 20) throw Error('Select up to 20 species.');
    chosen.push(bird);
  }
  renderBirds();
}
function setMode(next) {
  mode = next;
  const config = modes[mode];
  document.querySelectorAll('[data-mode]').forEach(tab => {
    const active = tab.dataset.mode === mode;
    tab.classList.toggle('active', active);
    tab.setAttribute('aria-pressed', active);
  });
  $('title').textContent = config.title;
  $('run').textContent = config.action;
  $('minimum-label').firstChild.textContent = mode === 'hotspots' ? 'Min. checklists' : 'Min. detections';
  $('minimum').value = mode === 'hotspots' ? 20 : 5;
  $('shared-label').hidden = $('min-shared').disabled = mode !== 'new';
  $('all-label').hidden = mode !== 'hotspots';
  document.querySelectorAll('.location-field').forEach(field => field.hidden = mode === 'similar');
  $('algorithm').replaceChildren();
  for (const [value, label] of Object.entries(config.algorithms)) $('algorithm').add(new Option(label, value));
  renderBirds();
}
document.querySelectorAll('[data-mode]').forEach(tab => tab.onclick = () => setMode(tab.dataset.mode));
months.slice(1).forEach((month, i) => $('month').add(new Option(month, i + 1)));
const stateNames = new Map([
  ['AL', 'Alabama'], ['AK', 'Alaska'], ['AZ', 'Arizona'], ['AR', 'Arkansas'],
  ['CA', 'California'], ['CO', 'Colorado'], ['CT', 'Connecticut'], ['DE', 'Delaware'],
  ['DC', 'District of Columbia'], ['FL', 'Florida'], ['GA', 'Georgia'], ['HI', 'Hawaii'],
  ['ID', 'Idaho'], ['IL', 'Illinois'], ['IN', 'Indiana'], ['IA', 'Iowa'],
  ['KS', 'Kansas'], ['KY', 'Kentucky'], ['LA', 'Louisiana'], ['ME', 'Maine'],
  ['MD', 'Maryland'], ['MA', 'Massachusetts'], ['MI', 'Michigan'], ['MN', 'Minnesota'],
  ['MS', 'Mississippi'], ['MO', 'Missouri'], ['MT', 'Montana'], ['NE', 'Nebraska'],
  ['NV', 'Nevada'], ['NH', 'New Hampshire'], ['NJ', 'New Jersey'], ['NM', 'New Mexico'],
  ['NY', 'New York'], ['NC', 'North Carolina'], ['ND', 'North Dakota'], ['OH', 'Ohio'],
  ['OK', 'Oklahoma'], ['OR', 'Oregon'], ['PA', 'Pennsylvania'], ['RI', 'Rhode Island'],
  ['SC', 'South Carolina'], ['SD', 'South Dakota'], ['TN', 'Tennessee'], ['TX', 'Texas'],
  ['UT', 'Utah'], ['VT', 'Vermont'], ['VA', 'Virginia'], ['WA', 'Washington'],
  ['WV', 'West Virginia'], ['WI', 'Wisconsin'], ['WY', 'Wyoming']
]);
function resolveState(value, states) {
  const query = value.trim().replace(/\s+/g, ' ').toUpperCase();
  if (!query || query === 'ALL STATES') return '';
  const code = states.find(state => {
    const short = state.replace(/^US-/, '');
    return [state, short, stateNames.get(short)?.toUpperCase()].includes(query);
  });
  if (!code) throw Error('Enter a state with data, or leave the field blank.');
  return code;
}
function setStateSuggestions(id, states) {
  const options = states.map(state => {
    const code = state.replace(/^US-/, '');
    const option = document.createElement('option');
    option.value = stateNames.get(code) || code;
    option.label = code;
    return option;
  });
  $(id).replaceChildren(...options);
}
let queryStates = [];
const stateOptions = api('/api/options').then(data => {
  queryStates = data.states;
  setStateSuggestions('state-options', queryStates);
}).catch(error => status(error.message, true));
const lookup = query => api('/api/search?q=' + encodeURIComponent(query));
async function showBirds(focusFirst = false) {
  closeSearch();
  const id = search;
  const query = $('query').value.trim();
  try {
    const birds = await lookup(query);
    if (id !== search) return;
    options = birds;
    const list = document.createDocumentFragment();
    for (const bird of birds) {
      const button = element('button', bird.common + ' · ' + bird.scientific);
      button.type = 'button';
      button.onclick = () => {
        try {
          choose(bird);
          $('query').focus();
        } catch (error) { status(error.message, true); }
      };
      list.append(button);
    }
    $('matches').append(list);
    $('matches').hidden = !birds.length;
    $('browse').setAttribute('aria-expanded', String(birds.length > 0));
    $('matches').scrollTop = 0;
    if (!birds.length) status('No matching species.');
    else if (focusFirst) $('matches').firstChild.focus();
  } catch (error) { if (id === search) status(error.message, true); }
}
$('browse').onclick = () => {
  if (!$('matches').hidden) return closeSearch();
  $('query').focus();
  showBirds();
};
$('query').oninput = () => {
  closeSearch();
  resetResults();
  if ($('query').value.trim()) timer = setTimeout(showBirds, 140);
};
$('query').onkeydown = event => {
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    if (options.length) $('matches').firstChild.focus();
    else showBirds(true);
  }
};
const searchBox = document.querySelector('.search');
searchBox.addEventListener('keydown', event => {
  if (event.key === 'Escape') {
    closeSearch();
    $('query').focus();
  } else if ($('matches').contains(event.target)) {
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      event.target.nextElementSibling?.focus();
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      (event.target.previousElementSibling || $('query')).focus();
    }
  }
});
searchBox.addEventListener('focusout', event => {
  if (event.relatedTarget && !searchBox.contains(event.relatedTarget)) closeSearch();
});
document.addEventListener('click', event => {
  if (!event.target.closest('.search')) closeSearch();
});
let distributionVersion = 0;
let distributionBins = [];
function clearDistribution() {
  distributionVersion++;
  distributionBins = [];
  $('distribution').hidden = true;
  $('plot').replaceChildren();
  $('legend').replaceChildren();
}
async function loadDistribution() {
  const version = ++distributionVersion;
  const target = selections.similar[0];
  const partner = $('partner').selectedOptions[0];
  const params = new URLSearchParams();
  params.append('bird', target.scientific || target.common);
  params.append('bird', partner.value);
  distributionBins = [];
  $('plot').textContent = 'Loading reporting rates…';
  $('legend').replaceChildren(element('span', target.common), element('span', partner.text));
  try {
    const bins = await api('/api/distribution?' + params);
    if (version !== distributionVersion) return;
    distributionBins = bins;
    setStateSuggestions('region-options', [...new Set(bins.map(bin => bin.state))]);
    drawDistribution();
  } catch (error) {
    if (version === distributionVersion) {
      $('plot').textContent = error.message === 'Not found'
        ? 'Restart app.py to enable charts.' : error.message;
    }
  }
}
function reportingRates(bins, byMonth, state) {
  const totals = new Map();
  for (const bin of bins) {
    if (byMonth && state && bin.state !== state) continue;
    const key = byMonth ? bin.month : bin.state;
    const group = totals.get(key) || {count: 0, first: 0, second: 0};
    group.count += bin.checklists;
    group.first += bin.first;
    group.second += bin.second;
    totals.set(key, group);
  }
  const keys = byMonth ? Array.from({length: 12}, (_, i) => i + 1) : [...totals.keys()];
  return keys.map(key => {
    const group = totals.get(key);
    return {
      label: byMonth ? months[key].slice(0, 3) : key.replace(/^US-/, ''),
      rates: group ? [group.first / group.count, group.second / group.count] : null
    };
  });
}
function rateLabel(value) {
  return value > 0 && value < 0.0005 ? '<0.1%' : (value * 100).toFixed(1) + '%';
}
function monthlyChart(rows, names) {
  const frame = element('div', '', 'chart-scroll');
  function svgNode(tag, attributes, label) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    if (label) node.textContent = label;
    return node;
  }
  const svg = svgNode('svg', {viewBox:'0 0 840 278', role:'img', 'aria-label':'Monthly reporting rates'});
  const peak = Math.max(...rows.flatMap(row => row.rates || [0]));
  const ceiling = [0.01,0.02,0.04,0.1,0.2,0.4,0.6,0.8,1].find(limit => limit >= peak) || 1;
  const x = i => 68 + i * 67;
  const y = rate => 240 - 214 * rate / ceiling;
  for (let tick = 0; tick <= 4; tick++) {
    const rate = tick * ceiling / 4;
    svg.append(svgNode('line', {x1:60, x2:816, y1:y(rate), y2:y(rate), stroke:'#ddd'}));
    svg.append(svgNode('text', {x:51,y:y(rate)+5,'text-anchor':'end'}, Number((rate*100).toFixed(2))+'%'));
  }
  rows.forEach((row, i) => {
    svg.append(svgNode('text', {x:x(i), y:266,'text-anchor':'middle'}, row.label));
    if (!row.rates) svg.append(svgNode('text', {x:x(i),y:235,'text-anchor':'middle'}, '—'));
  });
  names.forEach((name, series) => {
    let path = '';
    let connected = false;
    const color = series ? '#777' : '#111';
    const points = [];
    rows.forEach((row, i) => {
      if (!row.rates) { connected = false; return; }
      const cx = x(i), cy = y(row.rates[series]);
      path += (connected ? 'L' : 'M') + cx + ' ' + cy;
      connected = true;
      const point = series
        ? svgNode('rect', {x:cx-3.5,y:cy-3.5,width:7,height:7,fill:'white',stroke:color,'stroke-width':2})
        : svgNode('circle', {cx,cy,r:4.5,fill:color});
      point.append(svgNode('title', {}, name + ' · ' + row.label + ' · ' + rateLabel(row.rates[series])));
      points.push(point);
    });
    svg.append(svgNode('path', {d:path,fill:'none',stroke:color,'stroke-width':2.5,
      'stroke-dasharray':series ? '8 5' : 'none'}), ...points);
  });
  frame.append(svg);
  return frame;
}
function ratesTable(rows, names, byMonth) {
  const table = element('table', '', 'rates');
  const header = table.createTHead().insertRow();
  for (const label of [byMonth ? 'Month' : 'State', ...names]) header.append(element('th', label));
  const body = table.createTBody();
  const peak = Math.max(0.001, ...rows.flatMap(row => row.rates || [0]));
  for (const row of rows) {
    const tr = body.insertRow();
    tr.append(element('th', row.label));
    names.forEach((_, index) => {
      const cell = tr.insertCell();
      if (!row.rates) { cell.textContent = '—'; return; }
      const bar = element('span', '', 'rate-bar');
      bar.style.width = (100 * row.rates[index] / peak) + '%';
      if (row.rates[index] > 0) cell.append(bar);
      cell.append(element('span', rateLabel(row.rates[index])));
    });
  }
  return table;
}
function drawDistribution() {
  const byMonth = $('view').value === 'month';
  $('region-label').hidden = !byMonth;
  if (!distributionBins.length) return;
  const names = [selections.similar[0].common, $('partner').selectedOptions[0].text];
  let region = '';
  try {
    if (byMonth) region = resolveState($('region').value, [...new Set(distributionBins.map(bin => bin.state))]);
  } catch (error) {
    $('plot').textContent = error.message;
    return;
  }
  const rows = reportingRates(distributionBins, byMonth, region);
  const plot = $('plot');
  plot.replaceChildren();
  const table = ratesTable(rows, names, byMonth);
  if (byMonth) {
    plot.append(monthlyChart(rows, names));
    if (rows.some(row => !row.rates)) plot.append(element('small', '— No checklist data'));
    const details = element('details', '');
    details.append(element('summary', 'Monthly rates'), table);
    plot.append(details);
  } else {
    const scroll = element('div', '', 'state-scroll');
    scroll.append(table);
    plot.append(scroll);
  }
}
$('partner').onchange = loadDistribution;
$('view').onchange = drawDistribution;
$('region').oninput = drawDistribution;

function renderRows(rows) {
  clearDistribution();
  if (mode === 'similar' && rows.length) {
    const choices = rows.map(row => new Option(row.common, row.scientific));
    $('partner').replaceChildren(...choices);
    $('view').value = 'month';
    $('region').value = '';
    $('distribution').hidden = false;
    loadDistribution();
  }
  $('results').replaceChildren();
  rows.forEach((row, index) => {
    const card = element('article', '', 'card');
    const info = element('div', '', 'info');
    const sites = mode === 'hotspots';
    info.append(element('h3', sites ? row.name : row.common));
    const metric = element('div', '', 'metric');
    card.append(element('span', index + 1, 'rank'), info, metric);
    if (sites) {
      const count = row.checklists.toLocaleString('en-US');
      const percent = value => (100 * value).toFixed(1) + '%';
      metric.textContent = row.target_count ? row.coverage + '/' + row.target_count : percent(row.frequency);
      metric.append(element('small', row.target_count ? 'Species found' : 'Reporting rate'));
      const detail = row.bird_details
        ? row.bird_details.map(b => b.common + ' ' + b.seen + '/' + count + ' (' + percent(b.frequency) + ')').join(' · ')
        : row.seen.toLocaleString('en-US') + ' of ' + count + ' checklist groups';
      info.append(element('div', row.state + ' · ' + detail, 'caption'));
      if (!row.locality_id.startsWith('LDEMO')) {
        const link = element('a', 'eBird ↗');
        link.href = row.ebird_url;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        card.append(link);
      }
    } else {
      info.append(element('div', row.scientific, 'scientific'));
      metric.textContent = row.score.toFixed(3);
      metric.append(element('small', mode === 'new' ? 'Mean Jaccard' : 'Cosine similarity'));
      const evidence = row.evidence.slice(0, 3).map(item => mode === 'new'
        ? item.common + ' (' + item.shared.toLocaleString('en-US') + ')'
        : item.state.replace(/^US-/, '') + ' in ' + months[item.month]);
      info.append(element('div', (mode === 'new' ? 'Shared checklist groups: ' : 'Top overlaps: ') + evidence.join(' · '), 'caption'));
      const button = element('button', 'Find hotspots', 'link');
      button.onclick = () => {
        selections.hotspots = [row];
        setMode('hotspots');
        run();
      };
      card.append(button);
    }
    $('results').append(card);
  });
}
async function run(compare = false) {
  if (!$('recommend').reportValidity()) return;
  const query = $('query').value.trim();
  let id = ++request;
  try {
    if (query) {
      const birds = options.length ? options : await lookup(query);
      if (id !== request) return;
      const bird = birds.length === 1 ? birds[0] : birds.find(b =>
        [b.common, b.scientific].some(name => name.toLowerCase() === query.toLowerCase()));
      if (!bird) throw Error(birds.length ? 'Select a species from the list.' : 'No matching species.');
      choose(bird);
      id = ++request;
    }
    if (!selections[mode].length) throw Error('Choose a bird first.');
    if (mode !== 'similar') await stateOptions;
    if (id !== request) return;
    const state = mode === 'similar' ? '' : resolveState($('state').value, queryStates);
    const params = new URLSearchParams({
      state, month: $('month').value, minimum: $('minimum').value,
      top: $('top').value, min_shared: $('min-shared').value || 5,
      algorithm: $('algorithm').value, require_all: $('require-all').checked ? 1 : 0, feature: mode
    });
    selections[mode].forEach(b => params.append('bird', b.scientific || b.common));
    $('run').disabled = $('compare').disabled = true;
    status('Searching…');
    const path = compare ? 'compare' : mode === 'hotspots' ? 'recommend' : mode;
    const result = await api('/api/' + path + '?' + params);
    if (id !== request) return;
    status();
    if (compare) {
      const times = Object.entries(result.timings_ms).map(([key, ms]) =>
        modes[mode].algorithms[key] + ' ' + ms.toFixed(2) + ' ms');
      $('comparison').textContent = [result.identical ? 'Same ranking' : 'Rankings differ',
        ...times, 'Median of ' + result.repetitions + ' runs'].join(' · ');
      $('comparison').hidden = false;
    } else {
      renderRows(result);
      if (!result.length) status('No results. Try broader filters.');
    }
  } catch (error) {
    if (id === request) status(error.message, true);
  } finally {
    if (id === request) $('run').disabled = $('compare').disabled = false;
  }
}
$('recommend').oninput = event => { if (event.target !== $('query')) resetResults(); };
$('recommend').onsubmit = event => { event.preventDefault(); run(); };
$('compare').onclick = () => run(true);
setMode('hotspots');
