'use strict';
// <head>'de eşzamanlı yüklenir: ilk boyamadan önce görünüm uygulanır, yanıp sönme olmaz.
const TEMALAR = __TABLO__;
const YAZI = {m: 'ui-monospace,Consolas,monospace', r: 'Georgia,serif'};
function temaOku() { let t = null; try { t = localStorage.getItem('gorunum') || localStorage.getItem('tema'); } catch (e) { /* kapalı */ } return t === 'koyu' || t === 'acik' || TEMALAR[t] ? t : 'sistem'; }
function temaUygula() {
  const h = document.documentElement, t = temaOku(), x = TEMALAR[t];
  h.style.cssText = '';
  h.dataset.tema = t === 'sistem' ? (matchMedia('(prefers-color-scheme: dark)').matches ? 'koyu' : 'acik') : x ? 'koyu' : t;
  if (!x) return;
  const k = (oran, a, b) => 'color-mix(in srgb,' + a + ' ' + oran + '%,' + b + ')';
  for (const [a, d] of [['zemin', x.bg], ['yan', x.pn], ['yuzey', k(5, x.tx, x.pn)], ['menu', k(7, x.tx, x.pn)], ['yuzey2', k(12, x.tx, x.pn)], ['cizgi', k(60, x.ln, x.mu)], ['yazi', x.tx],
                        ['yazi2', k(55, x.tx, x.mu)], ['yazi3', k(25, x.tx, x.mu)], ['mavi', x.ac], ['mavi-yazi', x.act]]) h.style.setProperty('--' + a, d);
  if (YAZI[x.f]) h.style.setProperty('--font', YAZI[x.f]);
}
temaUygula();
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', temaUygula);
