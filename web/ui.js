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
api('/api/options').then(data => {
  for (const state of data.states) $('state').add(new Option(state.replace(/^US-/, ''), state));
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
function renderRows(rows) {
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
    const params = new URLSearchParams({
      state: $('state').value, month: $('month').value, minimum: $('minimum').value,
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
