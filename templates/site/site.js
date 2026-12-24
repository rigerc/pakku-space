(() => {
  'use strict';
  // An icon that fails to load makes way for the initials behind it.
  const failed = (image) => image.complete && image.naturalWidth === 0;
  document.addEventListener('error', (event) => { if (event.target.matches?.('.icon img')) event.target.remove(); }, true);
  for (const image of document.querySelectorAll('.icon img')) if (image.currentSrc && failed(image)) image.remove();

  const byId = (id) => document.getElementById(id);
  const all = (selector, root = document) => [...root.querySelectorAll(selector)];
  const head = byId('head');
  const search = byId('q');
  const lineSelect = byId('line');
  const sideSelect = byId('side');
  const lineName = lineSelect?.ariaLabel;
  const views = all('.views button');
  const network = byId('network');
  const chosenLine = byId('chosen');
  const tabs = all('.tab');
  const strip = byId('strip');
  // The lines of each list: '' for categories (or packs), 'needs' for mods that others need, 'quests' for chapters.
  const lineSets = { '': [], needs: [], quests: [], ...JSON.parse(byId('lines').textContent) };

  // Search ignores case, accents, punctuation and apostrophes: "farmers delight" finds Farmer's Delight.
  const fold = (text) => text.normalize('NFKD').replace(/\p{M}|['’‘`´]/gu, '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
  const textOf = (item, parts) => fold([...item.querySelectorAll(parts)].map((part) => part.textContent).join(' '));

  const sections = all('.section').map((element) => {
    const counted = element.querySelector('[data-counted]') !== null;
    const isQuests = element.dataset.section === 'quests';
    return {
      element,
      id: element.dataset.section,
      list: element.querySelector('[data-lines]') !== null,
      items: all('[data-item]', element).map((item) => {
        const title = (item.querySelector('.name') || item).textContent;
        const name = fold(title);
        const main = isQuests ? textOf(item, '.name, .desc, .task') : name;
        return {
          element: item,
          name,
          // Short names that authors add in brackets, such as "Just Enough Items (JEI)".
          short: [...title.matchAll(/\(([^)]+)\)/g)].map((match) => fold(match[1])),
          // The name without spaces, from each word on: "refinedstorage" is found, but "emi" is not in "Held Item Info".
          tails: name.split(' ').map((_, index, words) => words.slice(index).join('')),
          main,
          // Projects are found by name only, so that no result means that the pack does not have it.
          text: isQuests ? `${main} ${textOf(item, '.reward')}` : name,
          side: item.dataset.side,
          lines: { [isQuests ? 'quests' : '']: (item.dataset.lines || '').split(' '), needs: [...(item.dataset.needs || '').split(' '), item.dataset.id] },
          id: item.dataset.id,
          group: item.dataset.under || '',
          counts: !counted || 'counted' in item.dataset,
        };
      }),
      shown: 0,
      // What the search alone finds, without the line and the side.
      free: 0,
      sided: element.querySelector('[data-side]') !== null,
      named: !isQuests && element.querySelector('.name') !== null,
      // The list from A to Z, with its letters. Only long lists have them.
      book: element.querySelector('.letter') ? [...element.querySelector('.list > ul').children] : [],
    };
  });
  if (!sections.length) return;

  const state = { q: '', tab: sections[0].id, view: '', line: '', side: '' };
  // The line that was chosen on each map, for when the reader comes back to it.
  const remembered = {};
  // The mods and the quests each have lines.
  const quests = sections.find((section) => section.id === 'quests');
  const mapped = sections.find((section) => section.list && section !== quests);
  // The lines on show: '' for categories, 'needs' or 'quests'.
  const mapName = () => (quests && state.tab === quests.id ? 'quests' : state.view);
  const isOnMap = (section) => Boolean(section.list) && (section === quests) === (mapName() === 'quests');
  const everything = lineSelect?.options[0].textContent;
  const needed = new Map(views.length ? mapped.items.filter((item) => item.id).map((item) => [item.id, item]) : []);
  const nameOf = (item) => item.element.querySelector('.name').textContent;

  // The Dependencies view: links in the rows.
  if (views.length) {
    for (const { element, id, lines } of mapped.items) {
      const targets = [...lines.needs];
      for (const link of all('.needs a', element)) {
        link.href = `#view=needs&line=${link.className === 'by' ? id : targets.shift()}`;
        link.target = '_self';
      }
    }
  }

  // One heading per group, made when it is first shown.
  const headings = new Map();
  function heading(id) {
    if (!headings.has(id)) {
      const element = document.createElement('li');
      element.className = 'group';
      element.innerHTML = '<h3 tabindex="-1"><span></span> <span class="n"></span></h3><p class="note"></p><button type="button"></button>';
      element.querySelector('span').textContent = id ? `Built on ${nameOf(needed.get(id))}` : 'Everything else';
      element.querySelector('button').addEventListener('click', () => {
        change({ line: state.line ? '' : id });
        (state.line ? element.querySelector('h3') : search).focus({ preventScroll: true });
      });
      headings.set(id, element);
    }
    return headings.get(id);
  }

  const label = (id) => {
    if (mapName() === 'needs') return needed.has(id) ? `the mods built on ${nameOf(needed.get(id))}` : '';
    return lineSets[mapName()].find((line) => line.id === id)?.label || '';
  };
  const tabName = (id) => tabs.find((tab) => tab.dataset.tab === id)?.firstChild.textContent.trim() || 'projects';
  const setCount = (element, count) => { element.querySelector('.n').textContent = count; };

  // Exact names come first, then names with the search as a whole word and other names. Quests are also found
  // by their description and tasks, and last by their rewards.
  function rank({ name, short, tails, main }, query) {
    if (name === query || short.includes(query) || tails[0] === query.replaceAll(' ', '')) return 0;
    const at = ` ${name} `.indexOf(` ${query} `);
    if (at >= 0) return at === 0 ? 1 : 2;
    if (name.startsWith(query)) return 3;
    if (name.includes(query)) return 4;
    return main.includes(query) ? 5 : 6;
  }

  function apply() {
    const query = fold(state.q);
    const terms = query.split(' ').filter(Boolean);
    const joined = terms.join('');
    const lineCounts = {};
    const map = mapName();
    for (const section of sections) {
      const onMap = isOnMap(section);
      section.shown = 0;
      section.free = 0;
      for (const item of section.items) {
        const found = terms.every((term) => item.text.includes(term)) || item.tails.some((tail) => tail.startsWith(joined));
        if (found && item.counts) section.free += 1;
        // Client and Server each include what is needed on both.
        const base = found && (!state.side || !item.side || item.side === state.side || item.side === 'BOTH');
        const lines = item.lines[map];
        // A mod does not count as built on itself.
        if (base && onMap) for (const id of lines) if (id !== item.id) lineCounts[id] = (lineCounts[id] || 0) + 1;
        const visible = base && (!state.line || !onMap || lines.includes(state.line));
        if (item.element.hidden === visible) item.element.hidden = !visible;
        if (visible && item.counts) section.shown += 1;
      }
      for (const group of all('[data-group]', section.element)) {
        const count = all('[data-item]:not([hidden])', group).length;
        group.hidden = count === 0;
        setCount(group, count);
      }
      arrange(section, query, lineCounts);
      section.element.hidden = section.id !== state.tab;
    }
    const lines = lineSets[map];
    const current = sections.find((section) => section.id === state.tab);
    const onMap = isOnMap(current);
    document.body.classList.toggle('no-lines', !current.list);
    document.body.classList.toggle('by-needs', map === 'needs');
    document.body.classList.toggle('on-quests', map === 'quests');
    for (const button of views) button.setAttribute('aria-pressed', String(button.dataset.view === state.view));

    for (const tab of tabs) {
      setCount(tab, sections.find((section) => section.id === tab.dataset.tab).shown);
      tab.setAttribute('aria-pressed', String(tab.dataset.tab === state.tab));
    }
    // The network introduces the pack, so it makes way as soon as the reader looks for something.
    if (network) network.hidden = Boolean(state.q || state.line || state.side || state.view || state.tab !== sections[0].id);
    // The chosen line runs on above the list. Mods that others need and chapters have headings of their own.
    const chosen = onMap && !map && lines.find((line) => line.id === state.line);
    chosenLine.hidden = !chosen;
    if (chosen) {
      chosenLine.className = `theme chosen ${chosen.css}`;
      chosenLine.querySelector('span').textContent = chosen.label;
      setCount(chosenLine, lineCounts[chosen.id] || 0);
    }
    if (lineSelect) {
      const shown = [...lines];
      if (state.line && !lines.some((line) => line.id === state.line)) shown.push({ id: state.line, label: nameOf(needed.get(state.line)) });
      lineSelect.replaceChildren(lineSelect.options[0], ...shown.map(({ id, label: name }) => new Option(`${name} (${lineCounts[id] || 0})`, id)));
      lineSelect.options[0].textContent = map === 'quests' ? 'All chapters' : everything;
      lineSelect.value = state.line;
      lineSelect.ariaLabel = { quests: 'Chapter', needs: 'Built on' }[map] || lineName;
    }
    if (sideSelect) {
      sideSelect.value = state.side;
      sideSelect.hidden = !current.sided;
    }
    if (search.value !== state.q) search.value = state.q;

    const noun = tabName(state.tab).toLowerCase();
    const one = noun.replace(/s$/, '');
    byId('status').textContent = showEmpty(current, noun, one) || `${current.shown} ${current.shown === 1 ? one : noun}`;
    showLetters(current);
    measure();
  }

  // Puts the rows in order: best match first in a search, in groups by dependency, or else from A to Z.
  function arrange(section, query, lineCounts) {
    if (section === quests) return arrangeQuests(query);
    // The chosen line belongs to the other map: this one is put in order when it is shown again.
    if (section.list && !isOnMap(section)) return;
    if (!section.items[0]?.element.matches('.row')) return;
    const grouped = Boolean(state.view && section === mapped);
    const order = query || (grouped ? `${state.view} ${state.line}` : '');
    if (query || order !== (section.order || '')) {
      // A search moves only the rows that it shows.
      const rows = query ? section.items.filter((item) => !item.element.hidden) : [...section.items];
      const first = (item) => (item.id && (item.id === state.line || (!state.line && item.id === item.group)) ? 0 : 1);
      if (query) rows.sort((a, b) => rank(a, query) - rank(b, query));
      else if (grouped) rows.sort((a, b) => first(a) - first(b));
      const list = section.element.querySelector('ul');
      for (const element of headings.values()) if (list.contains(element)) element.remove();
      for (const element of section.book) if (element.matches('.letter')) element.remove();
      if (query) list.prepend(...(grouped && state.line ? [heading(state.line)] : []), ...rows.map((row) => row.element));
      else if (grouped && state.line) list.append(heading(state.line), ...rows.map((row) => row.element));
      else if (grouped) {
        const groups = new Map([...lineSets.needs.map((line) => line.id), ''].map((id) => [id, []]));
        for (const row of rows) groups.get(row.group).push(row.element);
        for (const [id, elements] of groups) list.append(heading(id), ...elements);
      } else list.append(...(!order && section.book.length ? section.book : rows.map((row) => row.element)));
      section.order = order;
    }
    if (!grouped) return;
    for (const [id, element] of headings) {
      if (!element.isConnected) continue;
      const count = section.items.filter((item) => !item.element.hidden && (state.line || item.group === id)).length;
      const total = lineCounts[id] || 0;
      setCount(element, id ? total : count);
      element.hidden = count === 0;
      // Some mods on a line are listed under a nearer one, so a group can be smaller than its line.
      const own = id && !needed.get(id).element.hidden ? 1 : 0;
      const away = id && !state.line ? total - (count - own) : 0;
      element.querySelector('.note').textContent = away > 0 ? `${away} listed under other mods` : '';
      const button = element.querySelector('button');
      button.textContent = state.line ? 'Show all mods' : `Show all ${total}`;
      button.hidden = !state.line && away <= 0;
    }
  }

  // Quests stay in chapters, except in a search, where the best match comes first.
  const book = quests ? all('.group, .row', quests.element) : [];
  function arrangeQuests(query) {
    if (query !== (quests.order || '')) {
      const list = quests.element.querySelector('ul');
      const rows = quests.items.filter((item) => !item.element.hidden).sort((a, b) => rank(a, query) - rank(b, query));
      if (query) list.prepend(...rows.map((row) => row.element));
      else list.append(...book);
      quests.order = query;
    }
    let chapter;
    for (const element of book) {
      if (element.matches('.group')) {
        chapter = element;
        chapter.hidden = true;
      } else if (!element.hidden && !query) chapter.hidden = false;
    }
  }

  // Letters stand only in a list from A to Z. A letter without rows stays in the strip, disabled, and so do all
  // of them in a search: the search field must not move while someone types.
  let letters = [];
  function showLetters(section) {
    letters = [];
    for (const element of section.order ? [] : section.book) {
      if (element.matches('.letter')) {
        letters.push(element);
        element.hidden = true;
      } else if (!element.hidden) letters.at(-1).hidden = false;
    }
    strip.hidden = !section.book.length || Boolean(state.view && section === mapped);
    if (strip.hidden) return;
    if (strip.dataset.section !== section.id) {
      strip.dataset.section = section.id;
      strip.replaceChildren(...section.book.filter((element) => element.matches('.letter')).map((element) => {
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = element.querySelector('h3').textContent;
        button.addEventListener('click', () => {
          element.scrollIntoView();
          element.querySelector('h3').focus({ preventScroll: true });
        });
        return button;
      }));
    }
    [...strip.children].forEach((button, index) => { button.disabled = !letters[index] || letters[index].hidden; });
    setStop(strip);
  }
  // Marks the letter that the reader has scrolled to.
  function markLetter() {
    if (strip.hidden) return;
    const reached = letters.filter((element) => !element.hidden && element.getBoundingClientRect().top <= zone + 8).at(-1);
    const button = strip.children[letters.indexOf(reached)];
    const old = strip.querySelector('[aria-current]');
    if (button === (old || undefined)) return;
    old?.removeAttribute('aria-current');
    button?.setAttribute('aria-current', 'true');
    if (button) strip.scrollLeft = button.offsetLeft - (strip.clientWidth - button.offsetWidth) / 2;
  }

  // A mod under the pointer, or with the focus, lights up on its other lines.
  function trace(stop) {
    const twins = stop?.dataset.mod ? all('.stop[data-mod]', network).filter((other) => other.dataset.mod === stop.dataset.mod) : [];
    const tracing = twins.length > 1;
    network.classList.toggle('tracing', tracing);
    for (const element of all('.near', network)) element.classList.remove('near');
    if (tracing) for (const twin of twins) for (const element of [twin, twin.closest('.theme')]) element.classList.add('near');
  }
  if (network) {
    let waiting = 0;
    // A short wait, so that the lines do not flicker while the pointer crosses them.
    network.addEventListener('pointerover', (event) => {
      if (event.pointerType !== 'mouse') return;
      clearTimeout(waiting);
      waiting = setTimeout(trace, 90, event.target.closest('.stop'));
    });
    network.addEventListener('pointerleave', () => { clearTimeout(waiting); trace(null); });
    network.addEventListener('focusin', (event) => { if (event.target.matches(':focus-visible')) trace(event.target.closest('.stop')); });
    network.addEventListener('focusout', () => trace(null));
  }

  // Says what an empty list means, and returns it. Below any list, offers the tabs where the search finds more.
  const clearWords = byId('clearFilters').textContent;
  function showEmpty(current, noun, one) {
    const empty = current.shown === 0 && !current.element.querySelector('[data-item]:not([hidden])');
    const query = state.q.trim();
    const others = sections.filter((section) => section !== current && section.shown > 0);
    byId('empty').hidden = !empty;
    offer(byId('elsewhere'), empty ? others : [], 'See');
    offer(byId('also'), !empty && query ? others.filter((section) => section.named) : [], 'Also');
    if (!empty) return '';
    const onLine = state.line && isOnMap(current);
    const onSide = state.side && current.sided;
    let text = `No ${noun} match “${query}”.`;
    if (!query) text = `No ${noun} match these filters.`;
    else if (current.named && !current.free) text = `No ${one} in ${document.body.matches('.front') ? 'these packs' : 'this pack'} is named “${query}”.`;
    else if (current.free && onLine && !onSide) text = `No ${one}${current.named ? ' named' : ' about'} “${query}” in ${label(state.line)}.`;
    else if (current.free) text = `No ${one}${current.named ? ' named' : ' about'} “${query}” matches these filters.`;
    byId('emptyText').textContent = text;
    byId('clearSearch').hidden = !state.q;
    // Only helps if the filters are what hides the results.
    byId('clearFilters').hidden = !(onLine || onSide) || !current.free;
    byId('clearFilters').textContent = query ? `See ${current.free} in all ${noun}` : clearWords;
    return text;
  }
  function offer(place, others, word) {
    place.hidden = !others.length;
    place.replaceChildren(...others.map((section) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = `${word} ${section.shown} in ${tabName(section.id)}`;
      button.addEventListener('click', () => { change({ tab: section.id }); search.focus(); });
      return button;
    }));
  }

  // The letters are one stop for the Tab key; the arrow keys move inside.
  function setStop(group, wanted) {
    const buttons = all('button:not(:disabled)', group);
    const stop = wanted || buttons.find((button) => button.matches('[aria-current]')) || buttons[0];
    for (const button of buttons) button.tabIndex = button === stop ? 0 : -1;
  }
  strip.setAttribute('role', 'toolbar');
  strip.addEventListener('focusin', (event) => setStop(strip, event.target));
  strip.addEventListener('keydown', (event) => {
    const buttons = all('button:not(:disabled)', strip);
    const at = buttons.indexOf(document.activeElement);
    const to = { ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: buttons.length - 1 }[event.key];
    if (at < 0 || to === undefined) return;
    event.preventDefault();
    buttons[(to + buttons.length) % buttons.length].focus();
  });

  // Everything that scrolls to an element, the Tab key too, stops short of the bar and the letters below it.
  let zone = 0;
  function measure() {
    const bar = head.offsetHeight + (parseFloat(getComputedStyle(head).top) || 0) + 8;
    zone = bar + (strip.hidden ? 0 : strip.offsetHeight + 8);
    document.documentElement.style.setProperty('--bar', `${bar}px`);
    document.documentElement.style.setProperty('--zone', `${zone}px`);
    stick();
  }
  // Over the list the bar needs more of its own colour to stay readable.
  function stick() {
    head.classList.toggle('stuck', byId('main').getBoundingClientRect().top < head.getBoundingClientRect().bottom);
    markLetter();
  }

  // After a change, goes back to where the new list starts, or to the top if there is no search left.
  function toStart(values = {}) {
    if (values.q === '' && network && !network.hidden) return window.scrollTo(0, 0);
    const start = byId('main').getBoundingClientRect().top + window.scrollY - zone + (strip.hidden ? 0 : strip.offsetHeight + 8);
    if (window.scrollY > start || (network && !network.hidden && !('q' in values))) window.scrollTo(0, Math.max(0, start));
  }

  function change(values) {
    const before = mapName();
    remembered[before] = state.line;
    Object.assign(state, values);
    // Each map has lines of its own.
    if (!('line' in values) && mapName() !== before) state.line = remembered[mapName()] || '';
    apply();
    toStart(values);
    const kept = Object.entries(state).filter(([key, value]) => value && !(key === 'tab' && value === sections[0].id));
    const address = new URLSearchParams(kept).toString();
    if (address === location.hash.slice(1)) return;
    // Back undoes a choice, but not every letter that was typed.
    history['q' in values ? 'replaceState' : 'pushState'](null, '', address ? `#${address}` : location.pathname + location.search);
  }

  function readAddress() {
    if (location.hash === '#main' || openQuest()) return;
    const values = new URLSearchParams(location.hash.slice(1));
    const allowed = (value, options) => (options.includes(value) ? value : '');
    state.q = values.get('q') || '';
    state.tab = allowed(values.get('tab'), sections.map((section) => section.id)) || sections[0].id;
    state.view = allowed(values.get('view'), views.map((button) => button.dataset.view));
    const names = lineSets[mapName()].map((line) => line.id);
    state.line = allowed(values.get('line'), mapName() === 'needs' ? [...needed.keys()] : names);
    state.side = sideSelect ? allowed(values.get('side'), [...sideSelect.options].map((option) => option.value)) : '';
    apply();
  }

  // An address such as #quest/create/brass leads to one quest, whatever was searched or chosen before.
  function openQuest() {
    const target = location.hash.startsWith('#quest/') && byId(location.hash.slice(1));
    if (!target) return false;
    Object.assign(state, { q: '', tab: quests.id, line: '', side: '' });
    apply();
    if (target.matches('.quest')) open(target, true);
    target.scrollIntoView();
    target.querySelector('h3, h4').focus({ preventScroll: true });
    return true;
  }

  const chooseLine = (line) => change({ line, tab: (isOnMap(mapped || quests) ? mapped || quests : quests)?.id || state.tab });
  for (const button of views) button.addEventListener('click', () => change({ view: button.dataset.view, tab: mapped.id }));
  // A line that is chosen on the network moves to the top of the list, where the browser can show that.
  const moves = document.startViewTransition && !matchMedia('(prefers-reduced-motion: reduce)').matches;
  function follow(button) {
    const target = chosenLine.querySelector('.pill');
    const choose = () => {
      chooseLine(button.dataset.choose);
      target.focus({ preventScroll: true });
    };
    if (!moves) return choose();
    const pill = button.closest('.theme').querySelector('.pill');
    pill.style.viewTransitionName = 'line';
    document.startViewTransition(() => {
      pill.style.viewTransitionName = '';
      target.style.viewTransitionName = 'line';
      choose();
    }).finished.finally(() => { target.style.viewTransitionName = ''; });
  }
  for (const button of all('[data-choose]')) button.addEventListener('click', () => follow(button));
  for (const button of all('[data-go]')) button.addEventListener('click', () => change({ tab: button.dataset.go }));
  for (const button of all('.pill:disabled')) button.disabled = false;
  chosenLine.querySelector('button').addEventListener('click', () => { change({ line: '' }); byId('main').focus({ preventScroll: true }); });
  // A row opens to show what is cut off or left out. In a compact list, the title of a quest is a button for it.
  function open(row, on) {
    row.classList.toggle('open', on);
    row.querySelector('.more')?.setAttribute('aria-expanded', String(on));
  }
  const more = all('.quest .name').map((name) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'more';
    button.textContent = name.textContent;
    button.ariaExpanded = 'false';
    name.replaceChildren(button);
    return button;
  });
  const isCut = (row) => all('.desc:not(.none), .links', row).some((part) => !part.offsetParent || part.scrollHeight > part.clientHeight + 2);
  byId('main').addEventListener('click', (event) => {
    const row = event.target.closest('.row');
    if (!row || event.target.closest('a, button:not(.more)') || String(getSelection())) return;
    if (row.matches('.quest') ? !isCompact() : !row.matches('.open') && !isCut(row)) return;
    open(row, !row.matches('.open'));
  });
  // Compact rows are the reader's own preference: kept for the next page, and not part of the address.
  const compact = byId('compact');
  const isCompact = () => document.documentElement.classList.contains('compact');
  compact.checked = isCompact();
  const enableMore = () => { for (const button of more) button.disabled = !isCompact(); };
  enableMore();
  compact.addEventListener('change', () => {
    // The first row in view stays where it is while the rows above it change height.
    const section = sections.find((item) => item.id === state.tab).element;
    const top = (row) => row.getBoundingClientRect().top;
    const row = all('[data-item]:not([hidden])', section).find((item) => top(item) >= zone - 1);
    const before = row && top(row);
    const inList = row && top(section) < zone;
    document.documentElement.classList.toggle('compact', compact.checked);
    enableMore();
    measure();
    if (inList) window.scrollBy(0, top(row) - before);
    try { localStorage.setItem('pack-pages-rows', isCompact() ? 'compact' : ''); } catch { /* Lasts until the page closes. */ }
  });
  for (const tab of tabs) tab.addEventListener('click', () => change({ tab: tab.dataset.tab }));
  lineSelect?.addEventListener('change', () => chooseLine(lineSelect.value));
  sideSelect?.addEventListener('change', () => change({ side: sideSelect.value }));
  search.addEventListener('input', () => change({ q: search.value }));
  search.addEventListener('keydown', (event) => {
    if ((event.key !== 'Enter' && event.key !== 'ArrowDown') || event.isComposing) return;
    const row = sections.find((section) => section.id === state.tab).element.querySelector('.row:not([hidden])');
    const target = row?.querySelector('a.name, .more:not(:disabled), h4, .links a');
    if (!target) return;
    event.preventDefault();
    target.focus();
  });
  // The address keeps the search and the filters: #main would replace them.
  document.querySelector('.skip').addEventListener('click', (event) => {
    event.preventDefault();
    byId('main').focus({ preventScroll: true });
    window.scrollTo(0, byId('main').getBoundingClientRect().top + window.scrollY - zone);
  });
  byId('clearSearch').addEventListener('click', () => { change({ q: '' }); search.focus(); });
  byId('clearFilters').addEventListener('click', () => { change({ line: '', side: '' }); search.focus(); });
  // On wide screens descriptions keep to one line; the pointer shows the rest.
  byId('main').addEventListener('mouseover', (event) => {
    const text = event.target.closest('.desc');
    if (!text) return;
    const cut = text.scrollHeight > text.clientHeight + 2;
    text.title = cut ? text.textContent : '';
    text.style.cursor = cut ? 'pointer' : '';
  });
  document.addEventListener('keydown', (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.key === '/' && !document.activeElement.matches('input:not([type="checkbox"]), select, textarea')) {
      event.preventDefault();
      search.focus();
    } else if (event.key === 'Escape' && document.activeElement === search && state.q) {
      event.preventDefault();
      change({ q: '' });
    }
  });
  window.addEventListener('hashchange', () => {
    readAddress();
    if (location.hash === '#main' || location.hash.startsWith('#quest/')) return;
    toStart();
    // A link in a row leads to another list: the reader goes on from its heading.
    if (state.view && state.line) headings.get(state.line)?.querySelector('h3').focus({ preventScroll: true });
  });
  window.addEventListener('scroll', stick, { passive: true });
  window.addEventListener('resize', measure);
  document.fonts?.ready.then(measure);
  readAddress();
})();
