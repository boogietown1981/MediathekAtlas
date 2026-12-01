/* 0.6.259 (Björn 1.12.2026: „für die Rotten Tomatoes und Metacritic Wertungen Bilder anstatt nur die Namen“, Vorbild
   Infuse: Symbol + Wert). Selbst gezeichnete Symbole als Inline-SVG – keine Originallogos der Anbieter:
   IMDb gelbes Kästchen mit Schriftkürzel, TMDB schlichtes Kästchen, Rotten Tomatoes Tomate (ab 60 % „frisch“) bzw. grüner
   Klecks, RT Publikum Popcorn-Becher (ab 60 % voll) bzw. umgekippt, Metacritic farbiges Wertkästchen mit der Zahl
   (grün ab 61, gelb 40–60, rot darunter). Name der Quelle steht im Tooltip und als Text für Screenreader. */
(function () {
  const NS = 'http://www.w3.org/2000/svg';
  const SHAPES = {
    imdb: () => '<rect x="0.5" y="3.5" width="31" height="17" rx="3.5" fill="#f5c518"/>' +
      '<text x="16" y="16.2" text-anchor="middle" font-family="Arial,Helvetica,sans-serif" font-weight="900" font-size="10.5" fill="#000">IMDb</text>',
    tmdb: () => '<rect x="0.5" y="3.5" width="31" height="17" rx="8.5" fill="#0d253f" stroke="#3fc1d9" stroke-width="1"/>' +
      '<text x="16" y="15.8" text-anchor="middle" font-family="Arial,Helvetica,sans-serif" font-weight="800" font-size="9" fill="#7fd8c6">TMDB</text>',
    fresh: () => '<circle cx="12" cy="14" r="8.5" fill="#e8401c"/>' +
      '<ellipse cx="9" cy="11.5" rx="2.2" ry="1.4" fill="#ff8a66" opacity=".75"/>' +
      '<path d="M12 6.2 L9.2 3.4 L11.4 5.6 L12 2.6 L12.8 5.6 L15 3.4 Z" fill="#2f9e3b" stroke="#2f9e3b" stroke-width="1.4" stroke-linejoin="round"/>',
    rotten: () => '<path d="M12 4.5 C14 6.5 16.5 4.5 18 6.5 C19.6 8.6 17.2 10 19.6 12.2 C21.8 14.2 18.6 16.6 18.6 18 C18.6 20.4 15 19.6 13.5 21.2 ' +
      'C12 22.6 10 20.2 8.2 20.6 C5.6 21.2 5.2 18.2 4.4 16.6 C3.4 14.8 2.2 13 4.2 11.2 C5.8 9.8 4.4 7.4 6.8 6.6 C8.8 6 10.2 3 12 4.5 Z" fill="#3cae45"/>' +
      '<circle cx="20.5" cy="5" r="1.4" fill="#3cae45"/><circle cx="3.2" cy="20" r="1.1" fill="#3cae45"/>',
    popcorn: () => '<circle cx="8" cy="7.5" r="3" fill="#ffd44d"/><circle cx="12" cy="5.8" r="3.2" fill="#ffe27a"/><circle cx="16" cy="7.5" r="3" fill="#ffd44d"/>' +
      '<path d="M5 9 H19 L17 22 H7 Z" fill="#fff"/><path d="M7.8 9 H10 L10.4 22 H8.6 Z M12.9 9 H15.1 L14.2 22 H12.6 Z" fill="#e8401c"/>',
    spilled: () => '<g transform="rotate(-62 12 15)"><path d="M5 9 H19 L17 22 H7 Z" fill="#cfd8dc"/>' +
      '<path d="M7.8 9 H10 L10.4 22 H8.6 Z M12.9 9 H15.1 L14.2 22 H12.6 Z" fill="#3cae45"/></g>' +
      '<circle cx="19.5" cy="19.5" r="2" fill="#e9e3c4"/><circle cx="21.5" cy="15.5" r="1.6" fill="#e9e3c4"/>',
  };
  function metaColor(score) { return score >= 61 ? '#66cc33' : score >= 40 ? '#ffcc33' : '#ff3b3b'; }
  function svg(inner, width) {
    const s = document.createElementNS(NS, 'svg');
    s.setAttribute('viewBox', '0 0 ' + width + ' 24');s.setAttribute('width', String(Math.round(width * 0.8)));
    s.setAttribute('height', '19');s.setAttribute('aria-hidden', 'true');s.setAttribute('focusable', 'false');
    s.setAttribute('class', 'rating-icon');s.innerHTML = inner;return s;
  }
  // Quelle vereinheitlichen (OMDb: „Internet Movie Database“, Wikidata/NFO: „Rotten Tomatoes“, „RT Publikum“ …)
  function key(source) {
    const s = String(source || '').toLowerCase();
    if (s.includes('internet movie database') || s === 'imdb' || s === 'imdb offline' || s === 'omdb') return 'imdb';
    if (s === 'tmdb' || s.includes('themoviedb')) return 'tmdb';
    if (s.includes('rt publikum') || s.includes('audience')) return 'audience';
    if (s.includes('rotten')) return 'rt';
    if (s.includes('metacritic')) return 'meta';
    return '';
  }
  function label(k, source) {
    return {imdb: 'IMDb', tmdb: 'TMDB', rt: 'Rotten Tomatoes', audience: 'Rotten Tomatoes Publikum', meta: 'Metacritic'}[k] || String(source || '');
  }
  // Wert 0..100 aus Anzeige-Texten wie „87%“, „74/100“, „7.5/10“, „7,8“
  function score(value, k) {
    const t = String(value == null ? '' : value).replace(',', '.');
    const frac = t.match(/^\s*([\d.]+)\s*\/\s*([\d.]+)/);
    if (frac) { const v = Number(frac[1]), top = Number(frac[2]);return top > 0 && v >= 0 ? Math.round(v * 100 / top) : null; }
    const n = Number((t.match(/[\d.]+/) || [''])[0]);
    if (!t.trim() || !Number.isFinite(n)) return null;
    if (/%/.test(t) || k === 'rt' || k === 'audience' || k === 'meta') return Math.round(n);
    return Math.round(n * 10);
  }
  /* Abzeichen mit Symbol + Wert. r: {source, value (Anzeige), score?, votes?, origin?}; null, wenn die Quelle kein Symbol hat. */
  function badge(r, extraTitle) {
    const k = key(r && r.source);
    if (!k) return null;
    const sc = Number.isFinite(Number(r.score)) && r.score !== null && r.score !== '' ? Number(r.score) : score(r.value, k);
    let text = String(r.value == null ? '' : r.value).trim();
    if ((k === 'imdb' || k === 'tmdb') && /\//.test(text) && sc != null) text = (sc / 10).toLocaleString('de-DE', {maximumFractionDigits: 1});
    if ((k === 'rt' || k === 'audience') && sc != null) text = sc + ' %';
    const node = document.createElement('span');
    node.className = 'tv-chip tv-score rating-badge rating-' + k;
    node.dataset.ratingSource = label(k, r.source) === 'Rotten Tomatoes Publikum' ? 'RT Publikum' : label(k, r.source);
    if (k === 'meta') {
      // Metacritic: die Zahl steht im farbigen Kästchen
      const box = document.createElement('span');
      box.className = 'rating-meta-box';box.textContent = sc != null ? String(sc) : text;
      box.style.background = sc != null ? metaColor(sc) : '#888';box.setAttribute('aria-hidden', 'true');
      node.append(box);
    } else {
      const shape = k === 'rt' ? (sc != null && sc < 60 ? 'rotten' : 'fresh') : k === 'audience' ? (sc != null && sc < 60 ? 'spilled' : 'popcorn') : k;
      node.append(svg(SHAPES[shape](), k === 'imdb' || k === 'tmdb' ? 32 : 24));
      const v = document.createElement('span');v.className = 'rating-value';v.textContent = text;v.setAttribute('aria-hidden', 'true');
      node.append(v);
    }
    const name = label(k, r.source);
    const verdict = k === 'rt' && sc != null ? (sc >= 60 ? ', frisch' : ', faul') : k === 'audience' && sc != null ? (sc >= 60 ? ', positiv' : ', negativ') : '';
    const spoken = name + ': ' + (k === 'meta' && sc != null ? sc + ' von 100' : text) + verdict;
    node.setAttribute('role', 'img');node.setAttribute('aria-label', spoken);
    node.title = name + ' ' + (k === 'meta' && sc != null ? sc + ' / 100' : text) +
      (r.votes ? ' · ' + Number(r.votes).toLocaleString('de-DE') + ' Stimmen' : '') + (r.origin ? ' · Quelle: ' + r.origin : '') +
      (extraTitle ? ' · ' + extraTitle : '');
    return node;
  }
  window.AtlasRatingIcons = {badge, key, score};
})();
