// Dashboard: KPIs, filtros, lista de ocorrências e atualização quando o pipeline gera dados novos.
import { loadData, watch, wall, fmt, dtFmt, dateFullFmt } from './data.js';
import { drawChart } from './chart.js';

const $ = s => document.querySelector(s);
const TEST = 'teste (fora da amostra)';
const REASONS = {
  audiencia_queda: 'queda de audiência', audiencia_pico: 'pico de audiência', sinal_fraco: 'sinal fraco (CNR)',
  bitrate_baixo: 'bitrate baixo', entrega_atrasada: 'atraso na entrega', sem_internet: 'perda de conectividade',
};

let DATA = null;
let period = 7;          // dias; 0 = todo o período
let filter = 'all';

// ---------------------------------------------------------------- seleção
function selectedRows() {
  const hist = DATA.history;
  if (!hist.length) return [];
  if (period === 0) return hist;
  const end = wall(hist[hist.length - 1].hour);
  const start = end - (period * 24 - 1) * 3600000;
  return hist.filter(x => wall(x.hour) >= start);
}

function selectedOccurrences() {
  const rows = selectedRows();
  if (!rows.length) return [];
  const lo = wall(rows[0].hour), hi = wall(rows[rows.length - 1].hour);
  return DATA.occurrences
    .filter(o => wall(o.end) > lo && wall(o.start) <= hi)
    .filter(o => filter === 'all' || o.origin === filter);
}

// ---------------------------------------------------------------- períodos disponíveis
function periodOptions() {
  const total = DATA.meta.total_days;
  const opts = [];
  if (total > 7) opts.push({ days: 7, label: '7 dias' });
  if (total >= 28) opts.push({ days: 28, label: '28 dias' });
  // "Tudo" só entra quando difere das opções acima (menos de 28 dias ou mais de 28)
  if (total !== 28 || !opts.length) opts.push({ days: 0, label: `Tudo (${total} dias)` });
  return opts;
}

function renderPeriodControls() {
  const opts = periodOptions();
  if (!opts.some(o => o.days === period)) period = opts[0].days;
  const box = $('#period-controls');
  box.innerHTML = opts.map(o => `<button data-period="${o.days}" class="${o.days === period ? 'active' : ''}">${o.label}</button>`).join('');
  box.querySelectorAll('button').forEach(b => b.addEventListener('click', () => {
    period = Number(b.dataset.period);
    box.querySelectorAll('button').forEach(x => x.classList.toggle('active', x === b));
    update();
  }));
}

// ---------------------------------------------------------------- renderização
function updateKPIs(rows) {
  const aud = rows.map(x => x.audience).filter(x => x !== null);
  $('#kpi-audience').textContent = aud.length ? fmt(aud.reduce((a, b) => a + b, 0) / aud.length) : '—';

  const f = DATA.future.map(x => x.pred_regression).filter(x => x !== null);
  $('#kpi-forecast').textContent = f.length ? fmt(f.reduce((a, b) => a + b, 0) / f.length) : '—';
  $('#forecast-foot').textContent = `Média estimada de ${fmt(f.length)} horas futuras`;

  $('#kpi-anomalies').textContent = selectedOccurrences().length;

  const mae = DATA.evaluation.erro_previsao?.[TEST]?.regressao?.mae;
  const maeTxt = mae == null ? '—' : fmt(mae);
  $('#kpi-mae').textContent = maeTxt;
  $('#mae-side').textContent = maeTxt;
  $('#mae-bar').style.width = mae == null ? '0%' : Math.min(100, mae / 2 * 100) + '%';

  $('#period-label').textContent = '· ' + (period === 0 ? `todo o período (${DATA.meta.total_days} dias)` : `últimos ${period} dias`);
}

function renderOccurrences() {
  const list = $('#occ-list'), items = selectedOccurrences();
  if (!items.length) {
    list.innerHTML = '<div class="empty">Nenhuma ocorrência detectada para este filtro e período.</div>';
    return;
  }
  list.innerHTML = items.map(o => {
    const tech = o.origin === 'technical';
    const reasons = o.reasons.map(r => REASONS[r] || r.replaceAll('_', ' ')).join(' · ');
    const val = (v, unit = '') => v === null ? '—' : fmt(v) + unit;
    return `<details class="occ"><summary><span class="occ-marker ${tech ? 'tech' : ''}"></span><span><span class="occ-name">${o.id} · ${tech ? 'Ocorrência técnica' : 'Variação de audiência'}</span><span class="occ-meta">${dtFmt(o.start)} — ${dtFmt(o.end)} · ${o.hours} hora(s) sinalizada(s)</span></span><span class="occ-right"><span class="tag ${tech ? 'tech' : 'aud'}">${tech ? 'TÉCNICA' : 'AUDIÊNCIA'}</span></span></summary><div class="occ-details">
      <div><div class="detail-label">Audiência observada média</div><div class="detail-value">${val(o.audience)}</div></div>
      <div><div class="detail-label">Previsão média</div><div class="detail-value">${val(o.prediction)}</div></div>
      <div><div class="detail-label">CNR médio</div><div class="detail-value">${val(o.cnr, ' dB')}</div></div>
      <div><div class="detail-label">Bitrate médio</div><div class="detail-value">${val(o.bitrate, ' kbps')}</div></div>
      <div><div class="detail-label">Eventos offline</div><div class="detail-value">${o.offline}</div></div>
      <div><div class="detail-label">Atraso de entrega</div><div class="detail-value">${val(o.delay, ' s')}</div></div>
      <div><div class="detail-label">Desvio padronizado médio</div><div class="detail-value">${val(o.z, ' σ')}</div></div>
      <div class="detail-label">Origem classificada pelo detector</div><div class="detail-value">${tech ? 'Técnica' : 'Audiência'}</div>
      <div class="reason"><b>Resumo:</b> ${reasons || 'Desvio identificado pelo detector'}.</div></div></details>`;
  }).join('');
}

function renderStatic() {
  const m = DATA.meta, ev = DATA.evaluation;
  const det = ev.deteccao_por_hora?.[TEST] || {};
  const pct = v => v == null ? '—' : (v * 100).toFixed(1).replace('.', ',') + '%';
  $('#valid-reports').textContent = fmt(ev.ingestao.relatorios_validos);
  $('#invalid-reports').textContent = fmt(ev.ingestao.relatorios_invalidos);
  $('#precision').textContent = pct(det.precisao);
  $('#recall').textContent = pct(det.revocacao);
  $('#last-hour').textContent = dtFmt(m.last_hour);
  $('#train-until').textContent = dateFullFmt(m.train_until);
  $('#generated').textContent = new Date(m.generated_at).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
  $('#footer-period').textContent = `Dados simulados da PoC AMM · Rede Alfa · ${dateFullFmt(m.start)} a ${dateFullFmt(m.end)}`;
}

function update() {
  const rows = selectedRows();
  updateKPIs(rows);
  drawChart($('#chart'), rows, DATA.future);
  renderOccurrences();
}

function show(data) {
  DATA = data;
  $('#status').hidden = true;
  $('#content').hidden = false;
  renderPeriodControls();
  renderStatic();
  update();
}

// ---------------------------------------------------------------- inicialização
document.querySelectorAll('[data-filter]').forEach(b => b.addEventListener('click', () => {
  filter = b.dataset.filter;
  document.querySelectorAll('[data-filter]').forEach(x => x.classList.toggle('active', x === b));
  if (DATA) update();
}));
window.addEventListener('resize', () => { if (DATA) update(); });

loadData().then(show).catch(err => {
  $('#status').innerHTML = `<b>Não foi possível carregar os dados do pipeline.</b><br>Gere-os com <code>python scripts/run_pipeline.py</code> e abra o painel com <code>python scripts/serve_dashboard.py</code> (abrir o HTML direto pelo arquivo não funciona).<br><small>${err.message}</small>`;
});
watch(() => DATA?.meta.generated_at, show);
