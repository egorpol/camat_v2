// Interactive 3-pane collation review page (camat.review_page v2).
(() => {
  const DATA = JSON.parse(document.getElementById('review-data').textContent);
  const KEY = 'camat-review:' + DATA.storage_key;
  const PREFILLED = DATA.prefilled || {};
  let saved = {};
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) || '{}');
    if (raw && typeof raw === 'object') saved = raw;
  } catch (e) {
    saved = {};
  }

  const cards = [...document.querySelectorAll('.card')];
  let lastBatch = [];

  cards.forEach(card => {
    const id = card.dataset.id;
    const hasSavedPick = Object.prototype.hasOwnProperty.call(saved, id + '_pick');
    const initialPick = hasSavedPick ? saved[id + '_pick'] : (PREFILLED[id] || '');
    card.querySelectorAll('input[type=radio]').forEach(radio => {
      if (initialPick && radio.value === initialPick) radio.checked = true;
      radio.addEventListener('change', () => {
        lastBatch = [];
        updateBatchUndo();
        store();
      });
    });
    const clearBtn = card.querySelector('.clear-pick');
    if (clearBtn) {
      clearBtn.addEventListener('click', () => {
        card.querySelectorAll('input[type=radio]').forEach(r => { r.checked = false; });
        lastBatch = [];
        updateBatchUndo();
        store();
      });
    }
    const area = card.querySelector('textarea');
    if (area) {
      area.value = saved[id + '_note'] || '';
      area.addEventListener('input', store);
    }
  });

  function store() {
    const next = { ...saved };
    cards.forEach(card => {
      const id = card.dataset.id;
      const checked = card.querySelector('input[type=radio]:checked');
      if (checked) next[id + '_pick'] = checked.value;
      else next[id + '_pick'] = '';
      const area = card.querySelector('textarea');
      if (area) next[id + '_note'] = area.value;
    });
    saved = next;
    try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch (e) { /* storage disabled */ }
    render();
  }

  function sanitizeMeta(raw) {
    return (raw || '')
      .replace(/\(/g, '[')
      .replace(/\)/g, ']')
      .replace(/[|:]/g, ' ')
      .replace(/\s+/g, ' ')
      .trim();
  }

  function sanitizeHeader(raw) {
    return (raw || '')
      .split(/\r?\n/)
      .map(line => (/^\s*-\s/.test(line) ? '# ' + line.trimStart() : line))
      .join('\n');
  }

  function reviewSummary() {
    const lines = [sanitizeHeader(DATA.summary_header || (DATA.title + ':'))];
    cards.forEach(card => {
      const id = card.dataset.id;
      const m = sanitizeMeta(card.dataset.measure);
      const cat = sanitizeMeta(card.dataset.cat);
      const sha = (card.dataset.proposalHash || '').trim();
      const checked = card.querySelector('input[type=radio]:checked');
      const area = card.querySelector('textarea');
      const note = area ? area.value.trim().replace(/\s+/g, ' ') : '';
      const loc = m ? `m.${m}, ${cat}` : cat;
      const shaTag = sha ? ` [sha:${sha}]` : '';
      lines.push(`- ${id} (${loc})${shaTag}: ${checked ? checked.value : '(no answer)'}${note ? ' | ' + note : ''}`);
    });
    return lines.join('\n');
  }

  const filterButtons = [...document.querySelectorAll('[data-filter]')];
  const unansweredFilter = document.querySelector('[data-filter="unanswered"]');
  const jumpBtn = document.getElementById('jump');
  const batchSelect = document.getElementById('batch-choice');
  const batchApplyBtn = document.getElementById('batch-apply');
  const batchUndoBtn = document.getElementById('batch-undo');
  let activeFilter = 'all';

  const isUnanswered = card => !card.querySelector('input[type=radio]:checked');

  function matches(card) {
    if (activeFilter === 'encoding') return card.dataset.printNote !== 'true';
    if (activeFilter.startsWith('cat:')) return card.dataset.cat === activeFilter.slice(4);
    if (activeFilter.startsWith('sev:')) return card.dataset.sev === activeFilter.slice(4) && card.dataset.printNote !== 'true';
    if (activeFilter === 'unanswered') return isUnanswered(card);
    return true;
  }

  function updateBatchUndo() {
    if (batchUndoBtn) batchUndoBtn.disabled = lastBatch.length === 0;
  }

  function render() {
    const unanswered = cards.filter(isUnanswered).length;
    if (unansweredFilter) unansweredFilter.textContent = `Unanswered (${unanswered})`;
    document.getElementById('prog').textContent = `${cards.length - unanswered} / ${cards.length} decided`;
    document.getElementById('out').textContent = reviewSummary();
    cards.forEach(card => {
      card.classList.toggle('hidden', !matches(card));
      card.classList.toggle('decided', !isUnanswered(card));
    });
    if (jumpBtn) jumpBtn.disabled = !cards.some(c => matches(c) && isUnanswered(c));
    if (batchApplyBtn && batchSelect) {
      const val = batchSelect.value;
      const eligible = Boolean(val) && cards.some(c => matches(c) && isUnanswered(c) && c.querySelector(`input[type=radio][value="${CSS.escape(val)}"]`));
      batchApplyBtn.disabled = !eligible;
    }
    updateBatchUndo();
  }

  filterButtons.forEach(btn => {
    btn.setAttribute('aria-pressed', String(btn.dataset.filter === activeFilter));
    btn.addEventListener('click', () => {
      activeFilter = btn.dataset.filter;
      filterButtons.forEach(b => {
        const on = b === btn;
        b.classList.toggle('active', on);
        b.setAttribute('aria-pressed', String(on));
      });
      render();
    });
  });

  if (batchSelect) {
    batchSelect.addEventListener('change', render);
  }
  if (batchApplyBtn && batchSelect) {
    batchApplyBtn.addEventListener('click', () => {
      const val = batchSelect.value;
      const changed = [];
      cards.forEach(card => {
        if (!matches(card) || !isUnanswered(card)) return;
        const target = card.querySelector(`input[type=radio][value="${CSS.escape(val)}"]`);
        if (target) {
          target.checked = true;
          changed.push(card.dataset.id);
        }
      });
      if (changed.length) {
        lastBatch = changed;
        store();
      }
    });
  }
  if (batchUndoBtn) {
    batchUndoBtn.addEventListener('click', () => {
      if (!lastBatch.length) return;
      const undoSet = new Set(lastBatch);
      cards.forEach(card => {
        if (!undoSet.has(card.dataset.id)) return;
        card.querySelectorAll('input[type=radio]').forEach(r => { r.checked = false; });
      });
      lastBatch = [];
      store();
    });
  }

  const toolbar = document.querySelector('.toolbar');
  if (toolbar && typeof ResizeObserver !== 'undefined') {
    new ResizeObserver(() => {
      document.documentElement.style.setProperty('--toolbar-offset', (toolbar.offsetHeight + 8) + 'px');
    }).observe(toolbar);
  }

  if (jumpBtn) {
    jumpBtn.addEventListener('click', () => {
      const card = cards.find(c => matches(c) && isUnanswered(c));
      if (card) {
        card.focus({ preventScroll: true });
        card.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    });
  }

  const proposedCheckbox = document.getElementById('show-proposed');
  if (proposedCheckbox) {
    proposedCheckbox.addEventListener('change', () => {
      document.getElementById('cards').classList.toggle('hide-proposed', !proposedCheckbox.checked);
    });
  }

  const expandDiffs = document.getElementById('expand-diffs');
  if (expandDiffs) {
    expandDiffs.addEventListener('change', () => {
      document.querySelectorAll('.xmldiff').forEach(diff => {
        diff.open = expandDiffs.checked || diff.hasAttribute('data-default-open');
      });
    });
  }

  const copyBtn = document.getElementById('copy');
  const copyStatus = document.getElementById('copy-status');
  if (copyBtn) {
    copyBtn.addEventListener('click', async () => {
      const txt = reviewSummary();
      render();
      try {
        await navigator.clipboard.writeText(txt);
        copyStatus.textContent = 'Copied to clipboard.';
        setTimeout(() => { copyStatus.textContent = ''; }, 2200);
      } catch (e) {
        copyStatus.textContent = 'Select and copy the summary box below.';
      }
    });
  }

  // Lightbox with keyboard Left/Right switching between Facsimile / Current / Proposed
  const dlg = document.getElementById('dlg');
  const zoomImage = dlg.querySelector('img');
  const caption = document.getElementById('zoom-caption');
  let zoomFigures = [];
  let zoomIndex = 0;

  function showZoomPanel(step = 0) {
    if (!zoomFigures.length) return;
    zoomIndex = (zoomIndex + step + zoomFigures.length) % zoomFigures.length;
    const image = zoomFigures[zoomIndex];
    zoomImage.src = image.src;
    zoomImage.alt = image.alt;
    const capEl = image.closest('figure') && image.closest('figure').querySelector('figcaption');
    const capText = capEl ? capEl.textContent.trim() : '';
    caption.textContent = `${zoomIndex + 1} / ${zoomFigures.length}${capText ? ' · ' + capText : ''}`;
  }

  document.querySelectorAll('.card figure img').forEach(image => {
    image.addEventListener('click', () => {
      zoomFigures = [...image.closest('.card').querySelectorAll('figure img')].filter(im => im.getClientRects().length);
      zoomIndex = Math.max(0, zoomFigures.indexOf(image));
      showZoomPanel(0);
      dlg.showModal();
    });
    image.addEventListener('keydown', event => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        image.click();
      }
    });
  });

  document.getElementById('prev').addEventListener('click', () => showZoomPanel(-1));
  document.getElementById('next').addEventListener('click', () => showZoomPanel(1));
  document.getElementById('close-zoom').addEventListener('click', () => dlg.close());
  dlg.addEventListener('keydown', event => {
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      event.preventDefault();
      showZoomPanel(event.key === 'ArrowLeft' ? -1 : 1);
    }
  });
  dlg.addEventListener('click', event => {
    if (event.target === dlg || event.target === zoomImage) dlg.close();
  });

  render();
})();
