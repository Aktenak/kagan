'use strict';
const $ = (i) => document.getElementById(i), G = document.body, U = '/api/uygulama/';
const dep = {
  oku(k, v) { try { return localStorage.getItem(k) ?? v; } catch (e) { return v; } },
  yaz(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* dolu ya da kapalı */ } },
};
const NS = 'http://www.w3.org/2000/svg';
function ikon(ad) {
  const s = document.createElementNS(NS, 'svg'), u = document.createElementNS(NS, 'use');
  s.setAttribute('class', 'i'); s.setAttribute('aria-hidden', 'true'); u.setAttribute('href', '#s-' + ad); s.append(u); return s;
}
function el(ad, sinif, ...c) { const e = document.createElement(ad); if (sinif) e.className = sinif; if (ad === 'button') e.type = 'button'; e.append(...c); return e; }
function dugmeYap(sinif, fn, ...c) { const b = el('button', sinif, ...c); b.onclick = fn; return b; }
function ikonDugme(ad, etiket, fn) { const b = dugmeYap('ikon', fn, ikon(ad)); b.title = etiket; b.setAttribute('aria-label', etiket); return b; }

async function api(yol, govde) {
  const o = govde === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(govde)};
  let r, v;
  try { r = await fetch(U + yol, o); v = await r.json(); } catch (e) { throw new Error('Uygulamaya ulaşılamadı.'); }
  if (!r.ok) throw new Error(v.hata || 'Beklenmeyen hata.');
  return v;
}
let bildirimZ = null;
function bildir(metin, dugme, fn) {
  clearTimeout(bildirimZ);
  $('bildirim').replaceChildren(metin, ...(dugme ? [dugmeYap('dugme', () => { $('bildirim').hidden = true; fn(); }, dugme)] : []));
  $('bildirim').hidden = false;
  bildirimZ = setTimeout(() => { $('bildirim').hidden = true; }, dugme ? 6000 : 4000);
}
const dene = async (f) => { try { return await f(); } catch (e) { bildir(e.message); return null; } };
async function kopyala(metin, b) {
  try { await navigator.clipboard.writeText(metin); } catch (e) { return bildir('Kopyalanamadı.'); }
  const eski = [...b.childNodes]; b.replaceChildren(b.classList.contains('ikon') ? ikon('tik') : 'Kopyalandı');
  setTimeout(() => b.replaceChildren(...eski), 1400);
}
const baglantiAc = (adres) => dene(() => api('ac', {tur: 'web', yol: adres}));
const gb = (n) => n < 1e9 ? Math.round(n / 1e6) + ' MB' : (n / 1e9).toFixed(1).replace('.', ',') + ' GB';

// ---- açılır menü (tek örnek)
let menuDugme = null;
function menuKapat(odak) {
  $('menu')?.remove();
  if (menuDugme) { menuDugme.setAttribute('aria-expanded', 'false'); if (odak) menuDugme.focus(); }
  menuDugme = null;
}
function menuAc(dugme, ogeler) {  // öge: '-' | 'başlık' | {ad, alt, ikon, secili, tehlike, fn}
  const acikti = menuDugme === dugme; menuKapat();
  if (acikti) return;
  const m = el('div', 'menu'); m.id = 'menu'; m.setAttribute('role', 'menu');
  for (const o of ogeler) {
    if (o === '-') { m.append(el('hr')); continue; }
    if (typeof o === 'string') { m.append(el('p', '', o)); continue; }
    const y = el('span', '', o.ad); if (o.alt) y.append(el('small', '', o.alt));
    const b = dugmeYap(o.tehlike ? 'tehlike' : '', () => { menuKapat(); o.fn(); }, ...(o.ikon ? [ikon(o.ikon)] : []), y);
    if (o.secili) { const t = ikon('tik'); t.classList.add('sec'); b.append(t); b.setAttribute('aria-current', 'true'); }
    b.setAttribute('role', 'menuitem'); m.append(b);
  }
  G.append(m);
  const r = dugme.getBoundingClientRect(), w = m.offsetWidth, h = m.offsetHeight;
  m.style.left = Math.max(8, Math.min(r.left + w > innerWidth - 8 ? r.right - w : r.left, innerWidth - w - 8)) + 'px';
  m.style.top = Math.max(8, r.bottom + 6 + h > innerHeight - 8 ? r.top - h - 6 : r.bottom + 6) + 'px';
  dugme.setAttribute('aria-expanded', 'true'); menuDugme = dugme;
  m.querySelector('button')?.focus({focusVisible: false});
}
document.addEventListener('pointerdown', (e) => { if (menuDugme && !e.target.closest('#menu') && !menuDugme.contains(e.target)) menuKapat(); });

// ---- sohbet listesi
let secili = null, mesgul = false, canli = null, silinen = new Set(), durum = null;
const GRUP = (z, t0) => z >= t0 ? 'Bugün' : z >= t0 - 864e5 ? 'Dün' : z >= t0 - 6 * 864e5 ? 'Bu hafta' : 'Daha eski';
let listeNo = 0;
async function listele() {
  const no = ++listeNo, ara = $('ara').value.trim();
  let v; try { v = await api('sohbetler?ara=' + encodeURIComponent(ara)); } catch (e) { return; }
  if (no !== listeNo) return;  // daha yeni bir arama yolda
  const t0 = new Date().setHours(0, 0, 0, 0), g = new Map([['Sabitlenen', []], ['Bugün', []], ['Dün', []], ['Bu hafta', []], ['Daha eski', []]]);
  for (const c of v.sohbetler) if (!silinen.has(c.id)) g.get(c.sabit ? 'Sabitlenen' : GRUP(c.zaman * 1000, t0)).push(c);
  const d = [];
  for (const [ad, l] of g) if (l.length) d.push(el('h2', '', ad), ...l.map(satirYap));
  $('liste').replaceChildren(...(d.length ? d : [el('p', 'bos', ara ? 'Eşleşen sohbet yok.' : 'Sohbetlerin burada görünecek.')]));
}
function satirYap(c) {
  const y = el('span', '', c.baslik); if (c.parca) y.append(el('small', '', c.parca));
  const b = dugmeYap('sira' + (canli && canli.id === c.id ? ' canli-nokta' : ''), () => ac(c.id), y); b.title = c.baslik;
  if (c.id === secili) b.setAttribute('aria-current', 'true');
  const s = el('div', 'sohbet-satir', b), n = ikonDugme('uclu', 'Sohbet seçenekleri: ' + c.baslik, () => menuAc(n, [
    {ad: 'Yeniden adlandır', ikon: 'yaz', fn: () => adlandir(s, c)},
    {ad: c.sabit ? 'Sabitlemeyi kaldır' : 'Sabitle', ikon: 'igne', fn: () => dene(async () => { await api('sohbet_ayar', {id: c.id, sabit: !c.sabit}); listele(); })},
    {ad: 'Sil', ikon: 'cop', tehlike: true, fn: () => sil(c)}]));
  n.setAttribute('aria-haspopup', 'menu'); s.append(n);
  return s;
}
function adlandir(s, c) {
  const g = el('input'); g.value = c.baslik; g.maxLength = 80; g.setAttribute('aria-label', 'Sohbetin yeni adı');
  let bitti = false;
  const bitir = async (kaydet) => { if (bitti) return; bitti = true; if (kaydet && g.value.trim()) await dene(() => api('sohbet_ayar', {id: c.id, baslik: g.value})); if (c.id === secili && kaydet) $('ust-baslik').textContent = g.value.trim() || c.baslik; listele(); };
  g.onkeydown = (e) => { if (e.key === 'Enter') bitir(true); if (e.key === 'Escape') { e.stopPropagation(); bitir(false); } };
  g.onblur = () => bitir(true); s.replaceChildren(g); g.focus(); g.select();
}
function sil(c) {
  if (canli && canli.id === c.id) return bildir('Yanıt sürerken silinemez.');
  silinen.add(c.id); if (secili === c.id) yeni(); listele();
  const z = setTimeout(async () => { try { await api('sohbet_sil', {id: c.id}); } catch (e) { bildir(e.message); } silinen.delete(c.id); listele(); }, 6000);
  bildir('Sohbet silindi.', 'Geri al', () => { clearTimeout(z); silinen.delete(c.id); listele(); });
}
let araZ = null;
$('ara').oninput = () => { clearTimeout(araZ); araZ = setTimeout(listele, 120); };

function bosEkran(b) { G.classList.toggle('bosluk', b); }
function yeni() {
  secili = null; duzenleKapat = null; $('gecmis').replaceChildren(); $('ust-baslik').textContent = ''; bosEkran(true); serit(); dipnot(); listele(); $('mesaj').focus();
}
async function ac(id) {
  const c = await dene(() => api('sohbet?id=' + encodeURIComponent(id)));
  if (!c) return;
  secili = id; bosEkran(false); sonDoluluk = null;
  $('gecmis').replaceChildren(...c.goster.map((m, i) => mesajYap(m, i, c.goster)));
  if (canli && canli.id === id) $('gecmis').append(canli.kap);  // süren yanıt bıraktığın yerde
  $('ust-baslik').textContent = c.baslik; doluluk(c.goster); listele(); enAlta(true); serit(); $('mesaj').focus();
  if (matchMedia('(max-width:720px)').matches) G.classList.add('kapali');
}
$('yeni').onclick = $('yeni2').onclick = yeni;

// ---- mesajlar
const ARAC = {vault_ara: ['not', 'Notlarında arıyor', 'Notlarında arandı'], vault_oku: ['not', 'Not okunuyor', 'Not okundu'], web_ara: ['web', "Web'de arıyor", "Web'de arandı"],
  web_oku: ['web', 'Sayfa okunuyor', 'Sayfa okundu'],
  saat: ['saat', 'Saate bakıyor', 'Saate bakıldı'], dosya_sil: ['cop', 'Çöp kutusuna taşınıyor', 'Çöp kutusuna taşındı']};
const makbuzsuz = (m) => m.replace(/[ \t]*\(makbuz:[^)\n]*\)/gi, '');
const DURDURULAN = /^Bu (?:cevap|turda)[^\n]*durduruldu\.$/;
function adimYap(a) {
  const [i, suren, biten] = ARAC[a.arac] || ['ayar', a.arac + ' çalışıyor', a.arac + ' çalıştı'];
  const y = a.vazgecildi ? 'Vazgeçildi, hiçbir şey yapılmadı' : a.tamam === false ? (biten + ': olmadı') : a.tamam ? biten : suren + '…';
  return el('div', 'adim' + (a.tamam === null ? ' suren' : a.tamam === false && !a.vazgecildi ? ' kotu' : ''), ikon(a.vazgecildi ? 'carpi' : i), el('span', '', y + (a.hedef ? ': ' + a.hedef : '')));
}
function kaynakYap(k) {
  const b = dugmeYap('kaynak', () => k.tur === 'web' ? baglantiAc(k.yol) : dene(() => api('ac', {tur: 'not', yol: k.yol})), ikon(k.tur === 'web' ? 'web' : 'not'), el('span', '', k.ad));
  b.title = k.yol; return b;
}
const metinKur = (kap, m) => kap.replaceChildren(...domKur(bicimle(makbuzsuz(m)), {baglanti: baglantiAc, kopyala}));
function uyariKutu(metin, ...dugmeler) { return el('div', 'uyari-kutu', ikon('uyari'), el('div', '', el('div', '', metin), ...dugmeler)); }

function mesajYap(m, i, hepsi) {
  if (m.rol === 'k') {
    const kap = el('div', 'kul'), balon = el('div', 'sen', m.metin), e = el('div', 'eylem');
    e.append(ikonDugme('kopya', 'Mesajı kopyala', (o) => kopyala(m.metin, o.currentTarget)));
    if (Number.isInteger(m.bas)) { const d = ikonDugme('yaz', 'Mesajı düzenle', () => duzenle(kap, m, i)); d.dataset.duzenle = '1'; e.append(d); }
    kap.append(balon, e); return kap;
  }
  if (m.rol === 'o') return el('details', 'ozet', el('summary', '', 'Buraya kadarki konuşma özetlendi. Kağan bundan sonrasında bu özeti hatırlar.'), el('p', '', m.metin));
  const kap = el('div', 'o'), soru = hepsi ? hepsi.slice(0, i).findLastIndex((x) => x.rol === 'k') : i - 1;
  const yenile = () => gonder({sira: soru});
  const yenilenir = hepsi ? soru >= 0 && Number.isInteger(hepsi[soru].bas) : true;
  for (const a of m.adimlar || []) kap.append(adimYap(a));
  if (m.rol === 'h') {
    kap.append(uyariKutu(m.metin, ...(m.sigmadi ? [dugmeYap('dugme', ozetle, 'Özetle ve devam et')] : []), ...(yenilenir ? [dugmeYap('dugme', yenile, 'Yeniden dene')] : [])));
    return kap;
  }
  const kaynaklar = [...new Map((m.adimlar || []).flatMap((a) => a.kaynaklar || []).map((k) => [k.yol, k])).values()];
  if (DURDURULAN.test(m.metin)) kap.append(uyariKutu('Model yapmadığı bir işi yapmış gibi yazdı, yanıtı göstermedim.', dugmeYap('dugme', yenile, 'Yeniden dene')));
  else { const t = el('div', 'metin'); metinKur(t, m.metin); kap.append(t); }
  if (m.durdu) kap.append(el('div', 'adim', ikon('dur'), el('span', '', 'Durduruldu')));
  if (kaynaklar.length) kap.append(el('div', '', ...kaynaklar.slice(0, 6).map(kaynakYap)));
  const e = el('div', 'eylem', ikonDugme('kopya', 'Yanıtı kopyala', (o) => kopyala(makbuzsuz(m.metin), o.currentTarget)));
  if (yenilenir) e.append(ikonDugme('yenile', 'Yeniden üret', yenile));
  const b = [m.hiz && String(m.hiz).replace('.', ',') + ' token/sn', m.sure && String(m.sure).replace('.', ',') + ' sn', m.model].filter(Boolean).join(' · ');
  if (b) e.append(el('span', 'bilgi', b));
  kap.append(e); return kap;
}
let duzenleKapat = null;
function duzenle(kap, m, i) {
  if (mesgul) return bildir('Yanıt bitince düzenleyebilirsin.');
  duzenleKapat?.();
  const eski = [...kap.childNodes], t = el('textarea'), g = dugmeYap('dugme ana', () => { const y = t.value.trim(); if (y) gonder({sira: i, metin: y}); }, 'Gönder');
  t.value = m.metin; t.setAttribute('aria-label', 'Mesajı düzenle');
  duzenleKapat = () => { duzenleKapat = null; kap.replaceChildren(...eski); };
  t.onkeydown = (e) => { if (e.key === 'Escape') { e.stopPropagation(); duzenleKapat(); $('mesaj').focus(); } if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); g.click(); } };
  kap.replaceChildren(el('div', 'duzenle', t, el('div', '', dugmeYap('dugme', () => duzenleKapat(), 'Vazgeç'), g)));
  t.focus(); t.setSelectionRange(t.value.length, t.value.length);
}

// ---- kaydırma: kullanıcı yukarı çıktıysa peşinden sürükleme
let takip = true;
const altta = () => $('akis').scrollHeight - $('akis').scrollTop - $('akis').clientHeight < 60;
let sonUst = 0, sonBoy = 0;
$('akis').addEventListener('scroll', () => {  // içerik büyürken de olay gelir: takibi yalnız kullanıcının yukarı kaydırması bırakır
  const {scrollTop: u, scrollHeight: b} = $('akis');
  if (altta()) takip = true; else if (u < sonUst - 2 && b >= sonBoy) takip = false;
  sonUst = u; sonBoy = b; $('asagi').hidden = takip || G.classList.contains('bosluk');
}, {passive: true});
function enAlta(zorla) { if (zorla) takip = true; if (takip) $('akis').scrollTo({top: $('akis').scrollHeight, behavior: 'instant'}); }
$('asagi').onclick = () => enAlta(true);

// ---- akan metin: denetimden geçen cümleler gelir, ekrana düzgün hızda yazılır
const sakin = matchMedia('(prefers-reduced-motion: reduce)');
function yazici(kap) {
  let hedef = '', gorunen = 0, son = 0, cerceve = 0, bitti = null;
  const ciz = (z) => {
    cerceve = 0;
    if (z - son >= 30) {
      son = z; gorunen = sakin.matches ? hedef.length : Math.min(hedef.length, gorunen + Math.max(3, Math.ceil((hedef.length - gorunen) / 14)));
      metinKur(kap, hedef.slice(0, gorunen)); enAlta();
    }
    if (gorunen < hedef.length) iste(); else if (bitti) { const b = bitti; bitti = null; b(); }
  };
  const iste = () => { if (!cerceve) cerceve = requestAnimationFrame(ciz); };
  return {
    ekle(m) { hedef += m; iste(); }, sifirla() { hedef = ''; gorunen = 0; kap.replaceChildren(); },
    bitir(m, fn) { const t = makbuzsuz(m); if (document.hidden || !t.startsWith(makbuzsuz(hedef).trimEnd()) || t.length - gorunen > 1500) return fn(); hedef = m; bitti = fn; iste(); },
  };
}

// ---- onay kartı
function onayYap(o) {
  const sil = o.arac === 'dosya_sil', oku = o.arac === 'web_oku', web = oku || o.arac === 'web_ara', yol = String(o.arg.yol || ''), k = el('section', 'onay');
  const b = el('h3', '', sil ? 'Bu dosya çöp kutusuna taşınsın mı?' : oku ? 'Bu sayfa açılsın mı?' : web ? 'Bu arama internete gitsin mi?' : 'Bu işleme izin veriyor musun?'); b.id = 'onay-b';
  k.setAttribute('role', 'alertdialog'); k.setAttribute('aria-labelledby', 'onay-b');
  const govde = sil ? el('div', 'dosya', ikon('not'), el('div', '', el('b', '', yol.split(/[\\/]/).pop()), el('small', '', yol)))
    : web ? el('div', 'dosya', ikon('web'), el('div', '', el('b', '', String(oku ? o.arg.url : o.arg.query)), el('small', '', oku ? 'Bu sohbette notların okundu. Yukarıdaki adrese istek gider.' : "Bu sohbette notların okundu. Yukarıdaki metin DuckDuckGo'ya gider.")))
    : el('pre', '', o.arac + '\n' + JSON.stringify(o.arg, null, 2));
  const kalan = el('small'), v = el('button', 'dugme', 'Vazgeç'), e = el('button', 'dugme uyar', sil ? 'Çöp kutusuna taşı' : oku ? 'Sayfayı aç' : web ? 'Aramaya izin ver' : 'İzin ver');
  const son = performance.now() + o.kalan * 1000;
  const ciz = () => { const s = Math.max(0, Math.ceil((son - performance.now()) / 1000)); kalan.textContent = Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0') + ' içinde yanıt vermezsen yapılmaz'; if (!s || !k.isConnected && canli?.kart !== k) clearInterval(z); };
  const z = setInterval(ciz, 500); ciz();
  const ver = async (onay) => { v.disabled = e.disabled = true; try { await fetch('/api/onay', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({id: o.id, onay})}); } catch (x) { bildir('Uygulamaya ulaşılamadı.'); } };
  v.onclick = () => ver(false); e.onclick = () => ver(true);
  k.append(b, govde, el('div', 'alt', kalan, v, e));
  k.odak = () => v.focus({preventScroll: true});  // odak Vazgeç'te: yazarken basılan tuş onay sayılmasın
  return k;
}

// ---- gönderme
function calisiyor(d) {
  mesgul = d; const y = d ? 'Durdur (Esc)' : 'Gönder (Enter)';
  $('gonder').replaceChildren(ikon(d ? 'dur' : 'ok')); $('gonder').title = y; $('gonder').setAttribute('aria-label', y); dugme();
}
const modelVar = () => durum && ['hazir', 'uykuda', 'uyaniyor', 'yukleniyor'].includes(durum.model.durum);
function dugme() { $('gonder').disabled = !mesgul && (!$('mesaj').value.trim() || !modelVar()); }

async function gonder({metin, sira, bulut_onay, web} = {}) {
  if (mesgul) return;
  if (!modelVar()) { ayarAc('modeller'); return; }
  const kap = el('div', 'o'), adimlar = el('div'), metinKap = el('div', 'metin'), bekle = el('div', 'adim suren', ikon('yaz'), el('span', '', 'Düşünüyor…')), govde = {id: secili, metin, sira, bulut_onay, web};
  const y = yazici(metinKap), adimEl = [];
  kap.append(adimlar, metinKap, bekle);
  const benim = canli = {id: secili, kap: el('div', '', kap), kart: null};
  duzenleKapat = null; calisiyor(true); bosEkran(false);
  const gecmis = $('gecmis'), oncekiler = [...gecmis.childNodes];
  if (sira === undefined) gecmis.append(mesajYap({rol: 'k', metin})); else { const g = gecmis.childNodes[sira]; const m = metin || g.querySelector('.sen')?.textContent || ''; while (gecmis.childNodes.length > sira) gecmis.lastChild.remove(); gecmis.append(mesajYap({rol: 'k', metin: m})); }
  gecmis.append(benim.kap); enAlta(true);
  const goster = () => secili === benim.id, geriAl = () => { if (goster()) gecmis.replaceChildren(...oncekiler); if (!oncekiler.length && goster()) bosEkran(true); };
  const durumYaz = (t) => { bekle.lastChild.textContent = t; bekle.hidden = !t; };
  let son = null;
  const isle = (o) => {
    if (o.t === 'basladi') { if (goster()) { secili = o.id; $('ust-baslik').textContent = o.baslik; } benim.id = o.id; listele(); }
    else if (o.t === 'uyaniyor') durumYaz('Model uyanıyor…');
    else if (o.t === 'metin_bas') { y.sifirla(); durumYaz('Düşünüyor…'); }
    else if (o.t === 'metin') { durumYaz(''); y.ekle(o.m); }
    else if (o.t === 'adim') {  // aynı adım bitince yerinde güncellenir
      const n = adimYap(o); durumYaz('');
      if (o.tamam === null || o.vazgecildi) { adimlar.append(n); if (o.tamam === null) adimEl.push(n); } else adimEl.pop()?.replaceWith(n);
    } else if (o.t === 'onay') { durumYaz(''); benim.kart = onayYap(o); kap.append(benim.kart); enAlta(true); if (goster()) { menuKapat(); if ($('ayarlar').open) $('ayarlar').close(); benim.kart.odak(); } else bildir('Bir işlem onayını bekliyor.', 'Göster', () => ac(benim.id).then(() => benim.kart?.odak())); }
    else if (o.t === 'onay_bitti') { benim.kart?.remove(); benim.kart = null; durumYaz('Düşünüyor…'); if (goster()) $('mesaj').focus(); }
    else if (o.t === 'son' || o.t === 'hata' || o.t === 'bulut_onay') son = o;
    enAlta();
  };
  try {
    if (durum.model.durum === 'yukleniyor') durumYaz('Model açılıyor, mesajın sırada…');
    const r = await fetch(U + 'sohbet', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(govde)});
    if (!r.ok) throw new Error((await r.json()).hata);
    const oku = r.body.pipeThrough(new TextDecoderStream()).getReader(); let tampon = '';
    for (;;) {
      const {value, done} = await oku.read(); if (done) break;
      const p = (tampon + value).split('\n'); tampon = p.pop();
      for (const s of p) if (s) isle(JSON.parse(s));
    }
    if (!son) throw new Error('Bağlantı yarıda koptu.');
  } catch (e) { son = {t: 'hata', hata: e instanceof TypeError ? 'Uygulamaya ulaşılamadı.' : e.message}; }
  const bitir = () => { if (canli === benim) canli = null; calisiyor(false); };
  if (son.t === 'bulut_onay') {
    bitir(); geriAl();
    if (goster()) {
      const k = el('section', 'onay', el('h3', '', 'Bu sohbetin tamamı ' + son.model + ' modeline gönderilsin mi?'), el('p', '', 'Bu sohbet bilgisayarındaki modelle başladı. Devam edersen önceki mesajlar da bulut servisine gider.'));
      const v = dugmeYap('dugme', () => { k.remove(); if (metin && sira === undefined) { $('mesaj').value = metin; webSec(!!web); } yeni(); dugme(); }, 'Yeni sohbet aç');
      k.append(el('div', 'alt', v, dugmeYap('dugme uyar', () => { k.remove(); gonder({metin, sira, web, bulut_onay: true}); }, 'Gönder')));
      gecmis.append(k); enAlta(true); v.focus();
    }
    return;
  }
  if (son.t === 'hata') {
    const kayitli = benim.id && benim.id !== govde.id;
    bitir(); if (!kayitli && sira === undefined && goster()) { geriAl(); if (!$('mesaj').value) { $('mesaj').value = metin; webSec(!!web); } } else if (goster() && benim.id) await ac(benim.id);
    bildir(son.hata || 'Beklenmeyen hata.'); dugme(); durumGetir(); return;
  }
  durumYaz('');
  y.bitir(son.metin, async () => {  // son hâli depodan çiz: eylem düğmeleri ve sıra numaraları doğru olsun
    const kart = benim.kap, buradaydi = takip; bitir();
    if (goster()) {
      const c = await dene(() => api('sohbet?id=' + benim.id));
      if (c && goster() && !mesgul) { $('gecmis').replaceChildren(...c.goster.map((m, i) => mesajYap(m, i, c.goster))); doluluk(c.goster); serit(); if (buradaydi) enAlta(true); }
    } else { kart.remove(); bildir('Yanıt hazır.', 'Göster', () => ac(benim.id)); }
    listele(); durumGetir();
  });
}
function dur() { if (mesgul) dene(() => api('dur', {})); }
async function ozetle() {
  if (mesgul || !secili) return;
  const id = secili; calisiyor(true); bildir('Sohbet özetleniyor…');
  const v = await dene(() => api('ozetle', {id})); calisiyor(false);
  if (v) { $('bildirim').hidden = true; if (secili === id) ac(id); }
}
$('kutu').onsubmit = (e) => { e.preventDefault(); if (mesgul) return dur(); const m = $('mesaj').value.trim(); if (!m) return; if (!modelVar()) return ayarAc('modeller'); $('mesaj').value = ''; const web = webAcik(); webSec(false); gonder({metin: m, web}); };
$('kutu').onclick = (e) => { if (!e.target.closest('button')) $('mesaj').focus(); };
$('mesaj').oninput = () => { dugme(); if (durum && durum.model.durum === 'uykuda' && !uyandi) { uyandi = true; dene(() => api('uyandir', {})).then(durumGetir); } };
let uyandi = false;
$('mesaj').onkeydown = (e) => {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!mesgul) $('kutu').requestSubmit(); }
  if (e.key === 'ArrowUp' && !$('mesaj').value && !mesgul) { const d = [...document.querySelectorAll('[data-duzenle]')].pop(); if (d) { e.preventDefault(); d.click(); } }
};
const onEk = (t) => { const m = $('mesaj'); m.value = t + m.value.replace(/^Notlarımda ara: /, ''); m.focus(); m.setSelectionRange(m.value.length, m.value.length); m.oninput(); };
const notAra = () => durum && durum.ayar.not_klasoru ? onEk('Notlarımda ara: ') : ayarAc('genel').then(() => { $('ay-hata').textContent = ''; bildir('Önce bir not klasörü seç.'); });
// Web'de ara: açıkken gönderilen mesajda arama kesin yapılır, sonra kendiliğinden kapanır
const webAcik = () => $('web').getAttribute('aria-pressed') === 'true';
const webSec = (a) => $('web').setAttribute('aria-pressed', String(a));
function webCevir(a) {
  if (a && durum && durum.model.arac === false) return bildir("Bu model web'de arama yapamıyor.");
  webSec(a); $('mesaj').focus();
}
$('web').onclick = () => webCevir(!webAcik());
$('ekle').onclick = () => menuAc($('ekle'), [
  {ad: 'Notlarımda ara', alt: (durum && durum.ayar.not_klasoru) || 'Klasör seçilmedi', ikon: 'not', fn: notAra},
  {ad: "Web'de ara", alt: "Arama sorgusu DuckDuckGo'ya gider", ikon: 'web', secili: webAcik(), fn: () => webCevir(!webAcik())}]);
$('oneriler').append(dugmeYap('', notAra, ikon('not'), 'Notlarımda ara'), 
  dugmeYap('', () => onEk('Şu konuda kısa bir mail taslağı yaz: '), ikon('yaz'), 'Mail taslağı yaz'));

// ---- şerit ve dipnot
let sonDoluluk = null, kapananUyari = '';
function doluluk(goster) { const m = goster.findLast((x) => x.rol === 'o' || x.doluluk !== undefined); sonDoluluk = m && m.rol !== 'o' ? m.doluluk : null; dipnot(); }
function dipnot() {
  const s = durum && durum.model.secim, b = s && s.tur === 'bulut';
  $('dipnot').textContent = (b ? 'Bulut modeli: yazdıkların servise gider.' : 'Kağan yanılabilir. Önemli bilgiyi doğrula.') + (secili && sonDoluluk >= .25 ? ' Sohbet belleği %' + Math.round(sonDoluluk * 100) + ' dolu.' : '');
}
let indirildi = false;  // sürüm sayfası bu açılışta açıldı: satır kapanır, kurulmadıysa sonraki açılışta yine çıkar
function serit() {
  if (!durum) return;
  const m = durum.model, i = durum.indirme, iniyor = ['iniyor', 'dogrulaniyor'].includes(i.durum); let metin = '', dugmeler = [], kotu = false;
  const modelSec = () => dugmeYap('dugme', () => ayarAc('modeller'), 'Model seç');
  if (iniyor && m.durum !== 'hazir') metin = i.durum === 'dogrulaniyor' ? 'Model doğrulanıyor…' : 'Model iniyor: ' + gb(i.inen) + ' / ' + gb(i.toplam);
  else if (m.durum === 'yok') { metin = 'Başlamak için bir model seç.'; dugmeler = [modelSec()]; }
  else if (m.durum === 'hata') { metin = m.ad + ' açılamadı. ' + m.hata; kotu = true; dugmeler = [modelSec()]; }
  else if (m.durum === 'yukleniyor') metin = m.ad + ' açılıyor. Bu sırada yazabilirsin.';
  else if (secili && sonDoluluk >= .8) { metin = 'Sohbet belleği dolmak üzere (%' + Math.round(sonDoluluk * 100) + ').'; dugmeler = [dugmeYap('dugme', ozetle, 'Özetle ve devam et')]; }
  else {
    const u = m.gpu === false ? 'Model işlemcide çalışıyor, yanıtlar yavaş gelir.' : m.arac === false ? 'Bu model araç kullanamıyor: notlarda ve web\'de arama yapamaz.' : '';
    if (u && kapananUyari !== m.ad + u) { metin = u; dugmeler = [ikonDugme('carpi', 'Uyarıyı kapat', () => { kapananUyari = m.ad + u; serit(); })]; }
    else if (durum.yeni_surum && !indirildi) { metin = 'Kağan ' + durum.yeni_surum + ' çıktı'; dugmeler = [dugmeYap('dugme', () => { indirildi = true; serit(); dene(() => api('ac', {tur: 'web', yol: 'https://github.com/Aktenak/kagan/releases/latest'})); }, 'İndir'), dugmeYap('dugme', () => dene(async () => { await api('ayar', {surum_atla: true}); durumGetir(); }), 'Sonra')]; }
  }
  const imza = metin + dugmeler.length; if ($('serit').dataset.imza === imza) return;
  $('serit').dataset.imza = imza; $('serit').hidden = !metin; $('serit').classList.toggle('kotu', kotu);
  const c = kotu ? [ikon('uyari')] : []; c.push(el('span', '', metin), ...dugmeler);
  if (iniyor && i.toplam) { const p = el('progress'); p.max = 100; p.value = 100 * i.inen / i.toplam; p.setAttribute('aria-label', 'İndirme ilerlemesi'); c.push(p); }
  $('serit').replaceChildren(...c);
}

// ---- durum yoklaması: iş varken sık, boştayken seyrek
let durumZ = null, imzaModel = '', sonAyar = '';
async function durumGetir() {
  clearTimeout(durumZ);
  try {
    const ilk = !durum; durum = await api('durum'); const m = durum.model, a = durum.ayar;
    if (m.durum !== 'uykuda') uyandi = false;
    $('model-ad').textContent = m.ad || 'Model seç'; $('model-dugme').title = m.durum === 'uykuda' ? 'Model bellekten çıktı; yazmaya başlayınca açılır' : 'Model';
    const im = m.secim && m.secim.tur === 'bulut' ? 'bulut' : m.durum === 'uykuda' ? 'ay' : '';
    if ($('model-ikon').dataset.ad !== im) { $('model-ikon').dataset.ad = im; $('model-ikon').replaceChildren(...(im ? [ikon(im)] : [])); }
    const ad = a.ad || 'Siz';
    if ($('kisi-ad').textContent !== ad || ilk) { $('kisi-ad').textContent = ad; document.querySelector('#kisi .avatar').textContent = [...ad][0].toLocaleUpperCase('tr'); $('selam').textContent = a.ad ? 'Merhaba ' + a.ad + ', nereden başlayalım?' : 'Nereden başlayalım?'; }
    dugme(); serit(); dipnot(); inisCiz();
    const imza = m.durum + m.ad + durum.indirme.durum, ay = JSON.stringify(a);
    if ($('ayarlar').open && (imza !== imzaModel || ay !== sonAyar)) ayarCiz(imza !== imzaModel);
    if (imza !== imzaModel && durum.indirme.durum === 'hata' && imzaModel) { $('ay-hata').textContent = durum.indirme.hata; bildir(durum.indirme.hata); }
    imzaModel = imza; sonAyar = ay;
    if (ilk && !a.ad) kurulumAc(); else if (ilk) await eskileriAktar();
  } catch (e) { /* sonraki yoklamada */ }
  const hizli = durum && (['yukleniyor', 'uyaniyor'].includes(durum.model.durum) || ['iniyor', 'dogrulaniyor'].includes(durum.indirme.durum));
  durumZ = setTimeout(durumGetir, hizli ? 700 : document.hidden ? 30000 : 5000);
}
document.addEventListener('visibilitychange', () => { if (!document.hidden) durumGetir(); });
async function eskileriAktar() {  // 0.1: sohbetler tarayıcı deposundaydı; asıl kayıt silinmez
  if (dep.oku('aktarildi')) return;
  let l; try { l = JSON.parse(dep.oku('sohbetler', '[]')); } catch (e) { l = []; }
  let hata = 0;
  for (const c of Array.isArray(l) ? l : []) { const imza = 'aktarilan-' + (c && c.id); if (dep.oku(imza)) continue; try { await api('sohbet_aktar', c); dep.yaz(imza, '1'); } catch (e) { if (e.message !== 'Boş sohbet.') hata++; } }
  if (!hata) dep.yaz('aktarildi', '1');
  listele();
}

// ---- model menüsü
const SIGAR = {kart: 'Ekran kartına sığar', yavas: 'Çalışır ama yavaş', buyuk: 'Bu bilgisayara büyük'};
const secTuru = (s) => { const x = durum && durum.model.secim; return !!x && x.tur === s.tur && x.yol === s.yol && x.ad === s.ad && x.hesap === s.hesap && x.port === s.port; };
const sonBulut = () => { try { const l = JSON.parse(dep.oku('son_bulut', '[]')); return Array.isArray(l) ? l : []; } catch (e) { return []; } };
async function modelSec(s) {
  if (secTuru(s) && ['hazir', 'uykuda'].includes(durum.model.durum)) return;
  if (!(await dene(async () => { await api('model_sec', s); return true; }))) return;
  if (s.tur === 'bulut') dep.yaz('son_bulut', JSON.stringify([s, ...sonBulut().filter((x) => x.ad !== s.ad || x.hesap !== s.hesap)].slice(0, 4)));
  if ($('ayarlar').open) $('ayarlar').close();
  await durumGetir(); $('mesaj').focus();
}
const hizYaz = (m) => m.hiz ? 'burada ' + m.hiz + ' token/sn' : SIGAR[m.sigar];
$('model-dugme').onclick = async () => {
  if (menuDugme === $('model-dugme')) return menuKapat();
  const v = await dene(() => api('modeller')); if (!v) return;
  const bl = sonBulut().filter((s) => v.bulut.some((h) => h.hesap === s.hesap && h.modeller.includes(s.ad))), m = durum.model;
  menuAc($('model-dugme'), [
    ...v.yerel.map((y) => ({ad: y.ad, alt: gb(y.boyut) + ' · ' + hizYaz(y), secili: secTuru({tur: 'gguf', yol: y.yol}), fn: () => modelSec({tur: 'gguf', yol: y.yol})})),
    ...(m.secim && m.secim.tur === 'uc' ? [{ad: m.ad, alt: 'Yerel sunucu · port ' + m.secim.port, secili: true, fn: () => {}}] : []),
    ...(bl.length ? ['Bulut', ...bl.map((s) => ({ad: s.ad, alt: v.bulut.find((h) => h.hesap === s.hesap).servis, ikon: 'bulut', secili: secTuru(s), fn: () => modelSec(s)}))] : []),
    ...(v.yerel.length || bl.length || m.secim ? ['-'] : []),
    ...(m.durum === 'hazir' && m.secim.tur === 'gguf' ? [{ad: 'Modeli bellekten çıkar', alt: 'RAM ve ekran kartı boşalır, sohbet kaybolmaz', ikon: 'ay', fn: () => dene(async () => { await api('bosalt', {}); durumGetir(); })}] : []),
    {ad: 'Model indir ya da ekle', ikon: 'indir', fn: () => ayarAc('modeller')}, {ad: v.bulut.length ? 'Bulut modelleri' : 'Bulut modeli bağla', ikon: 'bulut', fn: () => ayarAc('bulut')}]);
};

// ---- ayarlar
const hataya = async (f) => { $('ay-hata').textContent = ''; try { return await f(); } catch (e) { $('ay-hata').textContent = e.message; $('ay-hata').scrollIntoView({block: 'nearest'}); return null; } };
function sekme(ad) {
  for (const s of ['genel', 'modeller', 'bulut']) { $('t-' + s).setAttribute('aria-selected', String(s === ad)); $('t-' + s).tabIndex = s === ad ? 0 : -1; $('b-' + s).hidden = s !== ad; }
  $('ay-hata').textContent = '';
}
const SEKMELER = ['genel', 'modeller', 'bulut'];
for (const s of SEKMELER) {
  $('t-' + s).onclick = () => { sekme(s); ayarCiz(true); };
  $('t-' + s).onkeydown = (e) => { const y = {ArrowDown: 1, ArrowRight: 1, ArrowUp: 2, ArrowLeft: 2}[e.key]; if (y) { e.preventDefault(); const h = SEKMELER[(SEKMELER.indexOf(s) + y) % 3]; $('t-' + h).click(); $('t-' + h).focus(); } };
}
async function ayarAc(ad = 'genel') { menuKapat(); sekme(ad); if (!$('ayarlar').open) $('ayarlar').showModal(); $('t-' + ad).focus({focusVisible: false}); await ayarCiz(true); }
$('kisi').onclick = () => ayarAc(); $('ay-kapat').onclick = () => $('ayarlar').close();
$('ayarlar').addEventListener('pointerdown', (e) => { if (e.target === $('ayarlar')) $('ayarlar').close(); });
$('ayarlar').addEventListener('close', () => $('mesaj').focus());
async function ayarCiz(listeler) {
  if (!durum) return;
  const a = durum.ayar;
  if (document.activeElement !== $('a-ad')) $('a-ad').value = a.ad || '';
  $('a-klasor').textContent = $('k-klasor').textContent = a.not_klasoru || 'Seçilmedi'; $('a-klasor-kaldir').hidden = !a.not_klasoru;
  $('a-mod').value = a.mod; $('a-bosta').value = String(a.bosta_dk); $('a-gorunum').value = temaOku(); $('bl-notlar').checked = a.bulut_notlar; $('a-surum-bak').checked = a.surum_bak; $('a-surum').textContent = 'Aktenak Kağan ' + durum.surum;
  if (listeler && !$('b-modeller').hidden) modellerCiz();
  if (listeler && !$('b-bulut').hidden) bulutCiz();
}
$('a-gorunum').append(...[['sistem', 'Sistem'], ['koyu', 'Koyu'], ['acik', 'Açık'], ...Object.entries(TEMALAR).map(([k, t]) => [k, t.ad])].map(([k, ad]) => { const o = el('option', '', ad); o.value = k; return o; }));
$('a-gorunum').onchange = () => { dep.yaz('gorunum', $('a-gorunum').value); temaUygula(); };
const ayarYaz = async (g) => { const t = await hataya(() => api('ayar', g)); await durumGetir(); ayarCiz(); return t; };
$('ad-form').onsubmit = async (e) => { e.preventDefault(); if (await ayarYaz({ad: $('a-ad').value})) bildir('Kaydedildi.'); };
$('a-mod').onchange = () => ayarYaz({mod: $('a-mod').value}); $('a-bosta').onchange = () => ayarYaz({bosta_dk: Number($('a-bosta').value)}); $('a-surum-bak').onchange = () => ayarYaz({surum_bak: $('a-surum-bak').checked}); $('bl-notlar').onchange = () => ayarYaz({bulut_notlar: $('bl-notlar').checked});
const klasorSec = async (hataId, yol) => { $(hataId).textContent = ''; try { await api(yol, {}); } catch (e) { $(hataId).textContent = e.message; } await durumGetir(); ayarCiz(); };
$('a-klasor-sec').onclick = () => klasorSec('ay-hata', 'klasor_sec'); $('a-klasor-kaldir').onclick = () => klasorSec('ay-hata', 'klasor_kaldir'); $('k-klasor-sec').onclick = () => klasorSec('k-hata', 'klasor_sec');

function modelSatiri(ad, alt, m, dugmeAd, fn, kapali) {
  const y = el('div', '', el('b', '', ad)), k = el('small', '', alt.filter(Boolean).join(' · '));
  if (m && m.sigar) k.append(' · ', el('span', m.sigar, SIGAR[m.sigar]), m.hiz ? ' · burada ' + m.hiz + ' token/sn' : '');
  y.append(k); const b = dugmeYap('dugme', fn, dugmeAd); b.disabled = !!kapali; b.setAttribute('aria-label', dugmeAd + ': ' + ad);
  return el('div', 'model', y, b);
}
const soluk = (t) => el('p', 'not', t);
// Kullanıcının kendi dosyası da sayılır: adı aynı ya da yalnız baştaki 'Kagan-' gibi bir ek eksik ve boyutu birebir aynı.
const eldekiModel = (yerel, dosya, boyut) => yerel.find((m) => {
  const ad = m.yol.split('\\').pop().toLowerCase(), aranan = dosya.toLowerCase();
  return ad === aranan || (m.boyut === boyut && aranan.endsWith('-' + ad));
});
let yildirim = null;
async function modellerCiz() {
  const v = await hataya(() => api('modeller')); if (!v) return;
  const mesgulInis = ['iniyor', 'dogrulaniyor'].includes(durum.indirme.durum);
  const kullan = (m) => { const s = {tur: 'gguf', yol: m.yol}, x = secTuru(s) && durum.model.durum !== 'hata'; return modelSatiri(m.ad, [gb(m.boyut)], m, x ? 'Kullanılıyor' : 'Kullan', () => modelSec(s), x); };
  const indir = (o, ad, id) => eldekiModel(v.yerel, o.dosya, o.boyut) ? null : modelSatiri(ad, [gb(o.boyut), o.lisans], o, 'İndir', () => hataya(async () => { await api('indir', {id}); await durumGetir(); modellerCiz(); }), mesgulInis);
  $('m-yerel').replaceChildren(...(v.yerel.length ? v.yerel.map(kullan) : [soluk('Henüz model yok. Aşağıdan Yıldırım\'ı indirebilirsin.')]));
  $('m-onerilen').replaceChildren(...v.onerilen.map((o) => indir(o, o.ad + ' (' + o.yapan + ')', o.id)).filter(Boolean));
  const yCiz = () => $('m-yildirim').replaceChildren(...[!yildirim ? soluk('Yıldırım\'ın son sürümüne bakılıyor…') : yildirim.hata ? soluk(yildirim.hata) : indir(yildirim, 'Yıldırım (önerilen) ' + (yildirim.ad.match(/v[\d.]+[a-z]?$/) || [''])[0], 'yildirim')].filter(Boolean));
  yCiz();
  if (!yildirim || yildirim.hata) api('yildirim').then((y) => { yildirim = y; yCiz(); }, () => {});
  uclariCiz();
}
async function uclariCiz(port) {
  const v = await hataya(() => api('uclar' + (port ? '?port=' + encodeURIComponent(port) : ''))); if (!v) return;
  const l = v.uclar.flatMap((u) => u.modeller.map((ad) => { const s = {tur: 'uc', port: u.port, ad}, x = secTuru(s); return modelSatiri(ad, [u.ad, 'port ' + u.port], null, x ? 'Kullanılıyor' : 'Kullan', () => modelSec(s), x); }));
  $('m-uclar').replaceChildren(...(l.length ? l : [soluk('Çalışan sunucu bulunamadı.')]));
}
$('uc-form').onsubmit = (e) => { e.preventDefault(); uclariCiz($('uc-port').value); };
$('m-gguf').onclick = () => hataya(async () => { const v = await api('gguf_sec', {}); await durumGetir(); if (!v.vazgecildi) $('ayarlar').close(); });
$('inis-iptal').onclick = () => hataya(() => api('indir_iptal', {}));
function inisCiz() {
  const i = durum.indirme, a = ['iniyor', 'dogrulaniyor'].includes(i.durum); $('inis').hidden = !a;
  if (a) { $('inis-yazi').textContent = i.durum === 'dogrulaniyor' ? 'Dosya doğrulanıyor…' : i.dosya + ': ' + gb(i.inen) + ' / ' + gb(i.toplam); $('inis-cubuk').value = 100 * i.inen / i.toplam; }
}
let servisler = [];
async function bulutCiz() {
  const v = await hataya(() => api('bulut')); if (!v) return;
  if (!servisler.length) { servisler = v.servisler; $('bl-servis').append(...[...servisler, {id: '', ad: 'Diğer (OpenAI uyumlu)'}].map((s) => { const o = el('option', '', s.ad); o.value = s.id; return o; })); servisDegis(); }
  $('bulut-hesaplar').replaceChildren(...v.hesaplar.map((h) => {
    const g = el('input'), l = el('div', 'hesap-liste'); g.type = 'search'; g.placeholder = h.modeller.length + ' modelde ara'; g.setAttribute('aria-label', h.ad + ' modellerinde ara');
    const ciz = () => { const a = g.value.toLowerCase(), u = h.modeller.filter((m) => m.toLowerCase().includes(a)); l.replaceChildren(...u.slice(0, 100).map((ad) => { const s = {tur: 'bulut', hesap: h.id, ad}, b = dugmeYap('', () => modelSec(s), ad); if (secTuru(s)) b.setAttribute('aria-current', 'true'); return b; }), ...(u.length > 100 ? [soluk('Daraltmak için arama yap: ' + (u.length - 100) + ' model daha var.')] : u.length ? [] : [soluk('Eşleşen model yok.')])); };
    g.oninput = ciz; ciz();
    return el('div', 'hesap', el('div', 'hesap-ust', el('b', '', h.ad), dugmeYap('dugme', () => hataya(async () => { await api('bulut_sil', {id: h.id}); await durumGetir(); bulutCiz(); }), 'Bağlantıyı kaldır')), g, l);
  }));
}
function servisDegis() { const s = servisler.find((x) => x.id === $('bl-servis').value); $('bl-adres-satir').hidden = !!s; $('bl-al').hidden = !s; $('bl-al').onclick = () => baglantiAc(s.anahtar_url); }
$('bl-servis').onchange = servisDegis;
$('bulut-form').onsubmit = async (e) => {
  e.preventDefault(); $('bl-ekle').disabled = true; $('bl-ekle').textContent = 'Bağlanıyor…';
  const v = await hataya(() => api('bulut_ekle', {servis: $('bl-servis').value, adres: $('bl-adres').value, anahtar: $('bl-anahtar').value}));
  $('bl-ekle').disabled = false; $('bl-ekle').textContent = 'Bağlan';
  if (v) { $('bl-anahtar').value = ''; await bulutCiz(); bildir('Bağlandı. Yukarıdan bir model seç.'); }
};

// ---- ilk kurulum
function kurulumAc() { $('k-ad').value = ''; $('kurulum').showModal(); }
$('kurulum').addEventListener('cancel', (e) => e.preventDefault());
$('kurulum-form').onsubmit = async (e) => {
  e.preventDefault(); $('k-hata').textContent = '';
  try { await api('ayar', {ad: $('k-ad').value}); } catch (x) { $('k-hata').textContent = x.message; return; }
  $('kurulum').close(); await durumGetir(); await eskileriAktar(); if (durum.model.durum === 'yok') ayarAc('modeller');
};

// ---- yan çubuk ve kısayollar
const dar = matchMedia('(max-width:720px)');
function yan(kapali) { G.classList.toggle('kapali', kapali); if (!dar.matches) dep.yaz('yan', kapali ? '0' : '1'); }
for (const b of document.querySelectorAll('[data-yan]')) b.onclick = () => yan(!G.classList.contains('kapali'));
dar.addEventListener('change', () => G.classList.toggle('kapali', dar.matches || dep.oku('yan', '1') === '0'));
G.classList.toggle('kapali', dar.matches || dep.oku('yan', '1') === '0');
document.addEventListener('keydown', (e) => {
  if (menuDugme) {
    if (e.key === 'Escape') { e.preventDefault(); return menuKapat(true); }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); const l = [...$('menu').querySelectorAll('button')], i = l.indexOf(document.activeElement); l[(i + (e.key === 'ArrowDown' ? 1 : l.length - 1)) % l.length].focus(); }
    if (e.key === 'Tab') menuKapat();
  }
  if (document.querySelector('dialog[open]')) return;
  if (e.key === 'Escape') { if (document.activeElement === $('ara') && $('ara').value) { $('ara').value = ''; listele(); } else dur(); }
  if (!e.ctrlKey || e.shiftKey || e.altKey) return;
  const k = e.key.toLowerCase();
  if (k === 'k') { e.preventDefault(); yan(false); $('ara').focus(); $('ara').select(); }
  if (k === 'n') { e.preventDefault(); yeni(); }
  if (k === 'b') { e.preventDefault(); yan(!G.classList.contains('kapali')); }
});
dipnot(); listele(); durumGetir();
