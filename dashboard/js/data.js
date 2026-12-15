// Carregamento dos dados do pipeline e utilitários de formatação.
// Fonte única: data/features/dashboard_data.json (gerado por scripts/run_pipeline.py).

export const DATA_URL = '../data/features/dashboard_data.json';

export async function loadData() {
  const res = await fetch(`${DATA_URL}?t=${Date.now()}`, { cache: 'no-store' });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

// Consulta o arquivo periodicamente; chama onChange quando o pipeline gerou dados novos.
export function watch(getCurrent, onChange, ms = 15000) {
  return setInterval(async () => {
    try {
      const d = await loadData();
      if (d.meta.generated_at !== getCurrent()) onChange(d);
    } catch { /* arquivo sendo regravado: tenta de novo no próximo ciclo */ }
  }, ms);
}

// Datas do pipeline são horário local da emissora ("YYYY-MM-DD HH:MM[:SS]").
// Trabalhamos com o relógio de parede (sem fuso do navegador) para os rótulos não mudarem de máquina para máquina.
export const wall = s => Date.parse(s.replace(' ', 'T').slice(0, 16) + ':00Z');

export const fmt = n => new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 2 }).format(n);
export const dateFmt = s => `${s.slice(8, 10)}/${s.slice(5, 7)}`;
export const dateFullFmt = s => `${s.slice(8, 10)}/${s.slice(5, 7)}/${s.slice(0, 4)}`;
export const dtFmt = s => `${dateFmt(s)} às ${s.slice(11, 16)}`;
