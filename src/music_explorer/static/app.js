(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const element = (tag, text) => { const node = document.createElement(tag); node.textContent = text; return node; };
  let state, selected = null, limit = 100, currentPreview = null;
  const reasonLabels = {
    positive_similarity: 'Proximité avec les préférences positives',
    negative_penalty: 'Prise en compte des préférences négatives',
    diversity: 'Diversité de la sélection', novelty: 'Découverte',
    synthetic_ui_fixture: 'Exemple synthétique d’interface — classement non évalué'
  };
  const format = value => Number.isFinite(value) ? value.toLocaleString('fr-FR', {maximumFractionDigits: 3}) : '—';
  function matches(record) {
    const query = $('search').value.toLocaleLowerCase();
    if (![record.title, ...record.artists].join(' ').toLocaleLowerCase().includes(query)) return false;
    if ($('genre').value && !record.genres.includes($('genre').value)) return false;
    const tempo = record.features.tempo_bpm;
    const low = $('minTempo').value, high = $('maxTempo').value;
    if ((low !== '' || high !== '') && !Number.isFinite(tempo)) return false;
    return (low === '' || tempo >= Number(low)) && (high === '' || tempo <= Number(high));
  }
  function titleButton(record) {
    const button = element('button', record.title); button.type = 'button';
    button.setAttribute('aria-controls', 'details'); button.onclick = () => choose(record);
    return button;
  }
  function render() {
    const byId = new Map(state.catalog.map(r => [r.recording_id, r]));
    const records = state.catalog.filter(matches);
    $('count').textContent = records.length + ' enregistrements correspondent aux filtres.';
    $('recommendations').replaceChildren();
    for (const recommendation of state.recommendations.recommendations) {
      const record = byId.get(recommendation.recording_id);
      if (!record || !matches(record)) continue;
      const card = element('article', ''); card.className = 'card';
      const heading = element('h3', ''); heading.append(titleButton(record));
      card.append(element('span', '#' + recommendation.rank + ' · score ' + format(recommendation.score)), heading,
        element('p', record.artists.join(', ')), element('small', record.genres.join(' · ') || 'Genre non renseigné'));
      $('recommendations').append(card);
    }
    if (!$('recommendations').children.length) $('recommendations').append(element('p', 'Aucune recommandation dans cette sélection.'));
    $('catalog').replaceChildren();
    for (const record of records.slice(0, limit)) {
      const row = element('tr', ''), first = element('td', ''), button = titleButton(record);
      first.append(button); row.append(first);
      for (const text of [record.artists.join(', '), record.genres.join(' · '), format(record.features.tempo_bpm),
        record.available === null ? 'Inconnue' : record.available ? 'Disponible' : 'Indisponible']) row.append(element('td', text));
      row.onclick = event => { if (!event.target.closest('button,a')) button.click(); };
      $('catalog').append(row);
    }
    $('more').hidden = records.length <= limit;
  }
  function stopPreview() {
    const frame = $('playerFrame').querySelector('iframe');
    if (frame) { frame.src = 'about:blank'; frame.remove(); }
    currentPreview = null; $('player').hidden = true; document.body.classList.remove('playing');
  }
  function previewSource(record) {
    if (record.analysis_source?.provider === 'qobuz' && /^\d+$/.test(record.analysis_source.provider_id))
      return {id: record.analysis_source.provider_id, actual: true};
    const ids = record.provider_ids.qobuz || [];
    if (!record.analysis_source && ids.length === 1 && /^\d+$/.test(ids[0])) return {id: ids[0], actual: false};
    return null;
  }
  function choose(record) {
    selected = record;
    const panel = $('details'); panel.replaceChildren(element('h2', record.title), element('p', record.artists.join(', ')),
      element('p', record.album || 'Album non renseigné'));
    const recommendation = state.recommendations.recommendations.find(r => r.recording_id === record.recording_id);
    panel.append(element('h3', 'Pourquoi cette proposition ?'));
    if (!recommendation?.reasons.length) panel.append(element('p', 'Aucune explication fournie pour ce morceau du catalogue.'));
    else {
      const list = element('ul', '');
      for (const reason of recommendation.reasons) list.append(element('li', (reasonLabels[reason.code] || reason.code) + ('value' in reason ? ' · ' + format(reason.value) : '')));
      panel.append(list);
    }
    const actions = element('div', ''); actions.className = 'feedback';
    for (const [action, label] of [['like', 'J’aime'], ['dislike', 'Ça ne me plaît pas'], ['not_now', 'Pas maintenant']]) {
      const button = element('button', label); button.type = 'button'; button.onclick = () => feedback(record, action, button); actions.append(button);
    }
    panel.append(actions, element('p', '« Pas maintenant » reste un retour neutre ; il n’est pas assimilé à un rejet.'));
    const source = previewSource(record);
    if (!source) { stopPreview(); panel.append(element('p', 'Aucun extrait de source non ambiguë n’est configuré pour ce morceau.')); return; }
    if (currentPreview === source.id) return;
    stopPreview(); currentPreview = source.id;
    $('player').hidden = false; document.body.classList.add('playing');
    $('playerTitle').textContent = record.title + ' — ' + record.artists.join(', ');
    $('playerNote').textContent = source.actual ? 'Extrait Qobuz de la source analysée. Appuie sur ▶ pour écouter, selon disponibilité.' : 'Extrait du catalogue Qobuz ; l’identité du mastering n’est pas garantie. Appuie sur ▶ pour écouter.';
    const frame = document.createElement('iframe');
    frame.title = 'Extrait Qobuz : ' + record.title; frame.referrerPolicy = 'no-referrer'; frame.allow = 'autoplay';
    frame.src = 'https://widget.qobuz.com/track/' + encodeURIComponent(source.id) + '?display=compact';
    $('playerFrame').append(frame);
  }
  async function feedback(record, action, button) {
    button.disabled = true;
    try {
      const response = await fetch('/api/feedback', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({recording_id: record.recording_id, event: action, event_id: crypto.randomUUID(), context: null})});
      if (!response.ok) throw new Error('feedback failed');
      $('status').textContent = 'Retour enregistré localement pour « ' + record.title + ' ».';
    } catch (_) { $('status').textContent = 'Le retour n’a pas pu être enregistré. Réessaie.'; }
    finally { if (selected?.recording_id === record.recording_id) button.disabled = false; }
  }
  for (const id of ['search', 'genre', 'minTempo', 'maxTempo']) $(id).addEventListener('input', () => { limit = 100; if (state) render(); });
  $('more').onclick = () => { limit += 100; render(); };
  $('closePlayer').onclick = stopPreview; window.addEventListener('pagehide', stopPreview);
  fetch('/api/state').then(r => { if (!r.ok) throw new Error('state failed'); return r.json(); }).then(data => {
    state = data;
    for (const genre of [...new Set(state.catalog.flatMap(r => r.genres))].sort()) $('genre').add(new Option(genre, genre));
    $('status').textContent = state.catalog.length + ' enregistrements locaux · ' + state.recommendations.recommendations.length + ' recommandations · espace ' + state.recommendations.space_id;
    render();
  }).catch(() => { $('status').textContent = 'Les snapshots locaux ne sont pas accessibles ou sont invalides.'; });
})();
