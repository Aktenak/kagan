'use strict';
// Markdown -> düğüm ağacı -> DOM. Model metni hiçbir zaman HTML olarak yorumlanmaz: yalnız createElement ve textContent.
const SATIRICI = /(`+)([\s\S]*?[^`])\1(?!`)|\*\*(?=\S)([\s\S]*?\S)\*\*|\*(?=[^\s*])([^*\n]*?[^\s*])\*(?!\*)|(?<![\p{L}\p{N}_])_(?=[^\s_])([^_\n]*?[^\s_])_(?![\p{L}\p{N}_])|~~(?=\S)([\s\S]*?\S)~~|\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>"'`]+[^\s<>"'`.,;:!?)\]])|\\([\\`*_{}[\]()#+\-.!|~])/gu;
function satirici(m) {
  const c = []; let son = 0;
  const yaz = (t) => { if (!t) return; if (typeof c[c.length - 1] === 'string') c[c.length - 1] += t; else c.push(t); };
  for (const e of m.matchAll(SATIRICI)) {
    yaz(m.slice(son, e.index)); son = e.index + e[0].length;
    if (e[2] !== undefined) c.push({t: 'code', c: [e[2].trim()]});
    else if (e[3] !== undefined) c.push({t: 'strong', c: satirici(e[3])});
    else if ((e[4] ?? e[5]) !== undefined) c.push({t: 'em', c: satirici(e[4] ?? e[5])});
    else if (e[6] !== undefined) c.push({t: 'del', c: satirici(e[6])});
    else if (e[7] !== undefined) c.push({t: 'a', adres: e[8], c: [e[7]]});
    else if (e[9] !== undefined) c.push({t: 'a', adres: e[9], c: [e[9]]});
    else yaz(e[10]);
  }
  yaz(m.slice(son));
  return c;
}
const MADDE = /^(\s*)([-*+•]|\d{1,4}[.)])\s+(.*)$/;
const hucreler = (s) => s.trim().replace(/^\||\|$/g, '').split(/(?<!\\)\|/).map((h) => h.trim().replace(/\\\|/g, '|'));
function bicimle(metin) {
  const s = metin.replace(/\r/g, '').split('\n'), cikti = [];
  let i = 0;
  const blok = (x) => /^\s*(```|~~~)/.test(x) || /^#{1,6}\s/.test(x) || /^\s*>/.test(x) || MADDE.test(x) || /^\s*([-*_])(\s*\1){2,}\s*$/.test(x);
  while (i < s.length) {
    const x = s[i]; let e;
    if (!x.trim()) { i++; continue; }
    if ((e = x.match(/^\s*(```+|~~~+)\s*([\w+#.-]*)/))) {
      const kod = []; i++;
      while (i < s.length && !s[i].trim().startsWith(e[1])) kod.push(s[i++]);
      i++; cikti.push({t: 'pre', dil: e[2].toLowerCase(), kod: kod.join('\n')}); continue;
    }
    if ((e = x.match(/^(#{1,6})\s+(.*?)\s*#*$/))) { cikti.push({t: e[1].length < 3 ? 'h3' : 'h4', c: satirici(e[2])}); i++; continue; }
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(x)) { cikti.push({t: 'hr', c: []}); i++; continue; }
    if (/^\s*>/.test(x)) {
      const a = []; while (i < s.length && /^\s*>/.test(s[i])) a.push(s[i++].replace(/^\s*>\s?/, ''));
      cikti.push({t: 'blockquote', c: bicimle(a.join('\n'))}); continue;
    }
    if (x.includes('|') && i + 1 < s.length && /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/.test(s[i + 1]) && s[i + 1].includes('|')) {
      const bas = hucreler(x), sat = []; i += 2;
      while (i < s.length && s[i].includes('|') && s[i].trim()) sat.push(hucreler(s[i++]));
      cikti.push({t: 'tablo', bas: bas.map(satirici), sat: sat.map((r) => bas.map((_, k) => satirici(r[k] || '')))}); continue;
    }
    if ((e = x.match(MADDE))) {
      const girinti = e[1].length, sirali = /\d/.test(e[2]), l = {t: sirali ? 'ol' : 'ul', bas: sirali ? parseInt(e[2], 10) : 1, c: []};
      while (i < s.length) {
        const m = s[i].match(MADDE);
        if (!m || m[1].length < girinti || (m[1].length === girinti && /\d/.test(m[2]) !== sirali)) break;
        const alt = []; const ilk = m[3]; i++;
        while (i < s.length) {  // daha içerideki satırlar maddenin parçası; tek boş satır listeyi bölmez
          const n = s[i].match(MADDE), ic = s[i].match(/^\s*/)[0].length;
          if (!s[i].trim()) { const y = s[i + 1]; if (y !== undefined && y.trim() && (y.match(/^\s*/)[0].length > girinti)) { alt.push(''); i++; continue; } break; }
          if (n ? n[1].length <= girinti : ic <= girinti) break;
          alt.push(s[i++].slice(Math.min(ic, girinti + 2)));
        }
        l.c.push({t: 'li', c: [...satirici(ilk), ...bicimle(alt.join('\n'))]});
        while (i + 1 < s.length && !s[i].trim() && MADDE.test(s[i + 1]) && s[i + 1].match(/^\s*/)[0].length === girinti) i++;
      }
      cikti.push(l); continue;
    }
    const p = [x]; i++;
    while (i < s.length && s[i].trim() && !blok(s[i])) p.push(s[i++]);
    cikti.push({t: 'p', c: satirici(p.join('\n'))});
  }
  return cikti;
}
const ANAHTAR = new Set(('abstract and as async await break case catch class const continue def default delete do elif else enum except export extends false final finally fn for from func function if impl import in ' +
  'include interface is lambda let match mod mut new nil none not null of or package pass private protected pub public raise return self static struct super switch this throw true try type typeof undefined use using var void while with yield ' +
  'select insert update where join group order by create table into values set on int string bool float double char').split(' '));
function renklendir(kod, dil) {  // [sınıf, metin] parçaları; dil bilinmiyorsa düz metin
  if (!dil || ['text', 'txt', 'plaintext', 'md', 'markdown'].includes(dil)) return [['', kod]];
  const diyez = /^(py|python|sh|bash|shell|powershell|ps1|rb|ruby|ya?ml|toml|r|perl|dockerfile|make|ini)$/.test(dil), sql = dil === 'sql';
  const yorum = diyez ? '#[^\\n]*' : sql ? '--[^\\n]*' : '\\/\\/[^\\n]*|\\/\\*[\\s\\S]*?\\*\\/|<!--[\\s\\S]*?-->';
  const r = new RegExp('(' + yorum + ')|("""[\\s\\S]*?"""|\'\'\'[\\s\\S]*?\'\'\'|"(?:\\\\.|[^"\\\\\\n])*"|\'(?:\\\\.|[^\'\\\\\\n])*\'|`(?:\\\\.|[^`\\\\])*`)|\\b(\\d[\\w.]*)\\b|([A-Za-z_]\\w*)(?=(\\s*\\())?', 'g');
  const c = []; let son = 0;
  for (const m of kod.matchAll(r)) {
    const sinif = m[1] ? 'y' : m[2] ? 'd' : m[3] ? 's' : ANAHTAR.has(sql ? m[4].toLowerCase() : m[4]) || /^(True|False|None)$/.test(m[4]) ? 'a' : m[5] ? 'f' : '';
    if (!sinif) continue;
    if (m.index > son) c.push(['', kod.slice(son, m.index)]);
    c.push([sinif, m[0].slice(0, m[4] ? m[4].length : undefined)]); son = m.index + (m[4] ? m[4].length : m[0].length);
  }
  if (son < kod.length) c.push(['', kod.slice(son)]);
  return c;
}
function domKur(agac, {baglanti, kopyala}) {
  const e = (ad, cocuklar = [], sinif) => { const d = document.createElement(ad); if (sinif) d.className = sinif; d.append(...cocuklar); return d; };
  const tek = (d) => {
    if (typeof d === 'string') return d;
    const c = () => d.c.map(tek);
    if (d.t === 'pre') {
      const k = e('button', ['Kopyala'], 'kod-kopya'); k.type = 'button'; k.onclick = () => kopyala(d.kod, k);
      return e('div', [e('div', [e('span', [d.dil || 'metin']), k], 'kod-ust'),
        e('pre', [e('code', renklendir(d.kod, d.dil).map(([s, m]) => s ? e('span', [m], 'r-' + s) : m))])], 'kod');
    }
    if (d.t === 'tablo') return e('div', [e('table', [e('thead', [e('tr', d.bas.map((h) => e('th', h.map(tek))))]), e('tbody', d.sat.map((r) => e('tr', r.map((h) => e('td', h.map(tek))))))])], 'tablo');
    if (d.t === 'a') {  // gerçek adresin sunucusu her zaman görünür: metin başka bir yeri gösteriyor gibi davranamaz
      const a = e('a', c()); a.href = d.adres; a.title = d.adres; a.onclick = (o) => { o.preventDefault(); baglanti(d.adres); };
      let sunucu = ''; try { sunucu = new URL(d.adres).hostname; } catch (x) { return d.adres; }
      return d.c[0] === d.adres ? a : e('span', [a, e('small', [' (' + sunucu + ')'])]);
    }
    const x = e(d.t, c()); if (d.t === 'ol' && d.bas !== 1) x.start = d.bas;
    return x;
  };
  return agac.map(tek);
}
if (typeof module !== 'undefined') module.exports = {bicimle, satirici, renklendir};
