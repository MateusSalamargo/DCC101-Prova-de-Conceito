// Gráfico de audiência (canvas): observada, prevista, projeção das próximas 24 h e anomalias.
import { fmt, dateFmt } from './data.js';

export function drawChart(canvas, rows, fut) {
  const ctx = canvas.getContext('2d'), dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth, h = 300;
  canvas.width = w * dpr; canvas.height = h * dpr;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  if (!rows.length) return;

  const pad = { l: 42, r: 14, t: 15, b: 35 }, cw = w - pad.l - pad.r, ch = h - pad.t - pad.b;
  const vals = [...rows.flatMap(r => [r.audience, r.pred_regression]), ...fut.map(r => r.pred_regression)].filter(v => v !== null);
  const max = Math.max(5, ...vals) * 1.15;
  const n = rows.length + fut.length;
  const x = i => pad.l + (i / Math.max(1, n - 1)) * cw;
  const y = v => pad.t + ch - (v / max) * ch;

  // grade e eixo y
  ctx.font = '10px system-ui'; ctx.fillStyle = '#8492a3'; ctx.strokeStyle = '#edf1f5'; ctx.lineWidth = 1;
  for (let j = 0; j <= 4; j++) {
    const v = max * j / 4, yy = y(v);
    ctx.beginPath(); ctx.moveTo(pad.l, yy); ctx.lineTo(w - pad.r, yy); ctx.stroke();
    ctx.textAlign = 'right'; ctx.fillText(fmt(v), pad.l - 8, yy + 3);
  }

  // separador da área de previsão
  const sep = x(rows.length - 1);
  ctx.save(); ctx.setLineDash([4, 4]); ctx.strokeStyle = '#9eb7a9';
  ctx.beginPath(); ctx.moveTo(sep, pad.t); ctx.lineTo(sep, pad.t + ch); ctx.stroke(); ctx.restore();
  ctx.fillStyle = '#23846d'; ctx.textAlign = 'left'; ctx.fillText('PREVISÃO', Math.min(w - 70, sep + 7), pad.t + 11);

  const line = (arr, key, color, dash = []) => {
    ctx.beginPath(); let started = false;
    arr.forEach((r, i) => {
      const v = r[key];
      if (v === null || v === undefined) { started = false; return; }
      if (!started) { ctx.moveTo(x(i), y(v)); started = true; } else ctx.lineTo(x(i), y(v));
    });
    ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.setLineDash(dash); ctx.stroke(); ctx.setLineDash([]);
  };
  line(rows, 'audience', '#2463a6');
  line(rows, 'pred_regression', '#d58b27', [4, 3]);

  // projeção futura, a partir do último ponto conhecido
  const last = rows[rows.length - 1], prev = last.pred_regression ?? last.audience;
  if (prev !== null && prev !== undefined && fut.length) {
    ctx.beginPath(); ctx.moveTo(x(rows.length - 1), y(prev));
    fut.forEach((r, j) => ctx.lineTo(x(rows.length + j), y(r.pred_regression)));
    ctx.strokeStyle = '#23846d'; ctx.lineWidth = 2; ctx.setLineDash([5, 4]); ctx.stroke(); ctx.setLineDash([]);
  }

  // anomalias
  rows.forEach((r, i) => {
    if (r.anomaly && r.audience !== null) {
      ctx.beginPath(); ctx.arc(x(i), y(r.audience), 3.6, 0, Math.PI * 2); ctx.fillStyle = '#cf4b52'; ctx.fill();
    }
  });

  // eixo x
  ctx.fillStyle = '#8492a3'; ctx.textAlign = 'center';
  const step = Math.max(1, Math.floor(rows.length / 6));
  rows.forEach((r, i) => { if (i % step === 0 || i === rows.length - 1) ctx.fillText(dateFmt(r.hour), x(i), h - 10); });
  if (fut.length) ctx.fillText('+24h', x(n - 1), h - 10);
}
