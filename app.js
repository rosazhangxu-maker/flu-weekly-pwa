'use strict';
const byId = id => document.getElementById(id);
const days = 86400000;
const labels = { south: '南方', north: '北方' };
const colors = ['#e35c37', '#3171c6', '#16977c', '#8996aa'];
const dates = new Map();
const weekMap = new Map();
const hidden = new Set();
const fixed = value => value.toFixed(1);
const weekId = row => row.year + 'W' + row.week;
const seasonStart = row => row.week >= 14 ? row.year : row.year - 1;
const isoDay = (end, offset) => new Date(Date.parse(end) + offset * days).toISOString().slice(0, 10);
const shortDay = day => day.slice(5).replace('-', '/');
let reports = [];
let current;
let area = 'south';
let selectedWeek;
let visibleWeeks;
let installEvent;
let offline = false;
let syncing = false;
let retryTimer;
let retryDelay = 3500;

function hasWeek53(year) {
  const first = new Date(Date.UTC(year,0,1)).getUTCDay();
  const leap = new Date(Date.UTC(year,1,29)).getUTCMonth() === 1;
  return first === 4 || (first === 3 && leap);
}

function level(name, value) {
  const [medium, high, extreme] = name === 'south' ? [100, 300, 500] : [50, 200, 350];
  if (value > extreme) return ['极高', 'extreme'];
  if (value >= high) return ['高', 'high'];
  if (value >= medium) return ['中', 'medium'];
  return ['低', 'low'];
}

function delta(value, previous) {
  if (previous == null) return '暂无';
  const change = Math.round((value - previous) * 10) / 10;
  if (!change) return '持平';
  return (change > 0 ? '+' : '−') + fixed(Math.abs(change));
}

function recentWeeks() {
  return Array.from({length: 8}, (_, i) => dates.get(isoDay(current.end, -7 * i)));
}

function linePath(points) {
  let path = '';
  let start = true;
  for (const point of points) {
    if (!point) {
      start = true;
      continue;
    }
    path += (start ? 'M' : 'L') + point[0].toFixed(2) + ',' + point[1].toFixed(2);
    start = false;
  }
  return path;
}

function miniChart(name) {
  const data = recentWeeks().reverse().map(r => r?.[name].index);
  const max = Math.max(1, ...data.filter(Number.isFinite)) * 1.08;
  const points = data.map((v, i) => v == null ? null : [4 + i * 24, 46 - v / max * 42]);
  const paths = linePath(points).split('M').filter(Boolean);
  const fill = paths.map(p => {
    const links = p.split('L');
    const x1 = links[0].split(',')[0];
    return 'M' + p + 'V50H' + x1 + 'Z';
  }).join('');
  return `<svg class="mini" viewBox="0 0 176 50" role="img" aria-label="近八周${labels[name]}指数变化" preserveAspectRatio="none">
    <defs><linearGradient id="fade-${name}" x2="0%" y2="100%"><stop stop-color="currentColor" stop-opacity=".22"/><stop offset="1" stop-color="currentColor" stop-opacity=".01"/></linearGradient></defs>
    <path d="${fill}" fill="url(#fade-${name})"/><path d="${linePath(points)}" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/>
    <circle cx="172" cy="${points[7][1]}" r="3.2" fill="currentColor"/></svg>`;
}

function card(name) {
  const {index, ili, rate} = current[name];
  const previous = dates.get(isoDay(current.end, -7))?.[name].index;
  const lastYear = weekMap.get((current.year - 1) + 'W' + current.week)?.[name].index;
  const [band, style] = level(name, index);
  const rows = [['较上周', delta(index, previous)], ['去年同期', lastYear == null ? '暂无' : fixed(lastYear)],
    ['流感样占比', ili + '%'], ['流感阳性率', rate + '%']];
  return `<article class="${name}">
    <div class="cardHead"><h2>${labels[name]}省份</h2><span class="band ${style}">${band}强度</span></div>
    <div class="keyValue"><strong>${fixed(index)}</strong><div class="spark"><small>近 8 周</small>${miniChart(name)}</div></div>
    <dl>${rows.map(([term, value]) => '<div><dt>' + term + '</dt><dd>' + value + '</dd></div>').join('')}</dl>
  </article>`;
}

function showReport(row) {
  current = row;
  selectedWeek = row.week;
  byId('weeks').value = weekId(row);
  byId('latest').hidden = row === reports.at(-1);
  byId('dates').textContent = shortDay(isoDay(row.end, -6)) + ' – ' + shortDay(row.end) + ' 监测';
  byId('regions').innerHTML = card('south') + card('north');
  const prev = dates.get(isoDay(row.end, -7));
  const directions = Object.keys(labels).map(name => {
    if (!prev) return '';
    const diff = row[name].index - prev[name].index;
    if (!diff) return '持平';
    return diff > 0 ? '上升' : '下降';
  });
  let trend = '';
  if (prev) {
    trend = directions[0] === directions[1] ? '南北方指数均较上周' + directions[0] :
      '与上周相比，南方' + directions[0] + '，北方' + directions[1];
  }
  byId('summary').textContent = row.proof === 'archive' ? '本期来自历史归档，原始 PDF 待核验。' : trend;
  byId('summary').hidden = !byId('summary').textContent;
  const s = row.south;
  byId('example').textContent = `以本期南方为例，${s.ili} × ${s.rate} ≈ ${fixed(s.index)}。假设送检样本有代表性，每 100 次哨点门急诊就诊中，估计约 ${(s.index / 100).toFixed(2)} 次与流感相关。`;
  byId('original').href = row.url;
  byId('history').innerHTML = recentWeeks().map((r,i) => r ?
    `<tr><th scope="row"><button data-week="${weekId(r)}">${r.year} · ${r.week}周</button></th><td>${fixed(r.south.index)}</td><td>${fixed(r.north.index)}</td><td><a target="_blank" rel="noopener" href="${r.url}">原文</a></td></tr>` :
    `<tr><th>${shortDay(isoDay(row.end,-7*i))}</th><td colspan="3">缺报</td></tr>`).join('');
  byId('evidence').textContent = row.proof === 'archive' ? '本期为历史数据，原始报告待复核。' :
    `本期按报告正文和表 1 核验。南方送检 ${s.tests} 份，阳性 ${s.positives} 份。北方送检 ${row.north.tests} 份，阳性 ${row.north.positives} 份。`;
  if (weekId(row) === '2024W26' && row.proof === 'reviewed') {
    byId('evidence').textContent += ' 本期概要标注 6 月 29 日，封面和正文监测区间均为 6 月 24 日至 30 日，按后者归周。';
  }
  byId('coverage').textContent = `已收录 ${reports.length} 周，其中 ${reports.filter(r => r.proof !== 'archive').length} 周已对照原文。最早记录截至 ${reports[0].end}。缺失、存在冲突的周次留空，历史归档在图表读数处标示。`;
  draw();
}

function chooseWeek(id) {
  const row = weekMap.get(id) || reports.at(-1);
  hidden.clear();
  showReport(row);
  const url = new URL(location.href);
  if (row === reports.at(-1)) url.searchParams.delete('week');
  else url.searchParams.set('week', weekId(row));
  history.replaceState(null, '', url);
}

function draw() {
  if (!current) return;
  const lastSeason = seasonStart(current);
  const seasons = Array.from({length:4}, (_,i) => lastSeason - i)
    .filter(year => year >= seasonStart(reports[0]));
  byId('trends').textContent = seasons.length === 4 ? '近四个流行季' : '流行季趋势';
  const weeks = Array.from({length:39}, (_,i) => i+14);
  if (seasons.some(hasWeek53)) weeks.push(53);
  weeks.push(...Array.from({length:13}, (_,i) => 1+i));
  visibleWeeks = weeks;
  const plot = byId('plot');
  const width = Math.max(245, plot.clientWidth);
  const height = width < 500 ? 220 : 282;
  const left = 35, right = width-13, floor = height-29, top = 15;
  const x = i => left + i * (right-left)/(weeks.length-1);
  const all = seasons.map((year,i) => weeks.map(w => {
    const row = weekMap.get((year + (w<14 ? 1 : 0)) + 'W' + w);
    if (!i && row?.end > current.end) return;
    return row;
  }));
  const bands = area === 'south' ? [100,300,500] : [50,200,350];
  const max = Math.max(bands[2], ...all.flat().map(row => row?.[area].index || 0));
  const step = Math.ceil(max*1.04/4/25)*25;
  const y = value => floor - value / (4*step) * (floor-top);
  const fragments = [];
  const limits = [0, ...bands, step*4];
  ['#e9f7f0','#fff8e8','#fff0e6','#fcebee'].forEach((fill,i) => {
    fragments.push(`<rect x="${left}" y="${y(limits[i+1])}" width="${right-left}" height="${y(limits[i])-y(limits[i+1])}" fill="${fill}"/>`);
  });
  for (let i=0; i<=4; i++) {
    const pixel = y(i*step);
    fragments.push(`<path d="M${left} ${pixel}H${right}" stroke="#c6d2db" stroke-dasharray="3 4"/>
      <text x="${left-7}" y="${pixel+4}" text-anchor="end">${i*step}</text>`);
  }
  const ticks = width < 500 ? [14,23,32,41,50,6,13] : [14,19,24,29,34,39,44,49,1,7,13];
  ticks.forEach(w => fragments.push(`<text x="${x(weeks.indexOf(w))}" y="${floor+21}" text-anchor="middle">${w}</text>`));
  const selected = weeks.indexOf(selectedWeek);
  fragments.push(`<path d="M${x(selected)} ${top}V${floor}" stroke="#536474" stroke-dasharray="4 3"/>`);
  const readings = [];
  for (let i=seasons.length-1; i>=0; i--) {
    if (hidden.has(i)) continue;
    const points = all[i].map(r => r && [x(weeks.indexOf(r.week)),y(r[area].index)]);
    // A season with 52 weeks joins week 52 directly to week 1.
    const pathPoints = points.slice();
    if (weeks.includes(53) && !hasWeek53(seasons[i])) pathPoints.splice(39,1);
    fragments.push(`<path fill="none" stroke="${colors[i]}" stroke-width="${i===0?3.2:1.9}" stroke-linecap="round" stroke-linejoin="round" d="${linePath(pathPoints)}"/>`);
    const row = all[i][selected];
    if (row) {
      fragments.push(`<circle cx="${x(selected)}" cy="${y(row[area].index)}" r="${i===0?5:3.7}" fill="${colors[i]}" stroke="white" stroke-width="1.7"/>`);
    }
    const value = row ? fixed(row[area].index) + (row.proof==='archive' ? '*' : '') : '—';
    readings.unshift(`<span style="--line:${colors[i]}">${i ? seasons[i]+(selectedWeek < 14 ? 1 : 0) : '本季'} <b>${value}</b></span>`);
  }
  plot.innerHTML = `<svg viewBox="0 0 ${width} ${height}" aria-hidden="true">${fragments.join('')}</svg>`;
  plot.setAttribute('aria-valuenow',selected);
  plot.setAttribute('aria-valuemax',weeks.length-1);
  plot.setAttribute('aria-valuetext', labels[area]+'第'+selectedWeek+'周');
  byId('reading').innerHTML = '<strong>第 ' + selectedWeek + ' 周</strong><div>' + readings.join('') + '</div>' +
    (readings.join('').includes('*') ? '<small>* 历史归档待核验</small>' : '');
  const legend = byId('legend');
  if (legend.dataset.season !== String(lastSeason)) {
    legend.dataset.season = String(lastSeason);
    legend.innerHTML = seasons.map((year,i) => `<button data-line="${i}" style="--line:${colors[i]}">${year}–${String(year+1).slice(-2)}${i===0?' 本季':''}</button>`).join('');
  }
  [...legend.children].forEach((btn,i) => btn.setAttribute('aria-pressed',!hidden.has(i)));
  document.querySelectorAll('[data-area]').forEach(b => b.setAttribute('aria-pressed',b.dataset.area===area));
}

const plot = byId('plot');
function pointAt(event) {
  const bounds = plot.getBoundingClientRect();
  const ratio = Math.min(1, Math.max(0, (event.clientX-bounds.left-35)/(bounds.width-48)));
  selectedWeek = visibleWeeks[Math.round(ratio*(visibleWeeks.length-1))];
  draw();
}
plot.onpointerdown = event => {
  plot.setPointerCapture(event.pointerId);
  pointAt(event);
};
plot.onpointermove = event => {
  if (event.pointerType === 'mouse' || plot.hasPointerCapture(event.pointerId)) pointAt(event);
};
plot.onkeydown = event => {
  const offset = { ArrowLeft:-1, ArrowRight:1 }[event.key];
  if (!offset) return;
  event.preventDefault();
  selectedWeek = visibleWeeks[visibleWeeks.indexOf(selectedWeek)+offset] || selectedWeek;
  draw();
};
new ResizeObserver(entries => {
  if (entries[0].contentRect.width > 0) draw();
}).observe(plot);
byId('legend').onclick = event => {
  const line = event.target.closest('button');
  if (!line) return;
  const idx = Number(line.dataset.line);
  if (hidden.has(idx)) hidden.delete(idx);
  else if (hidden.size < byId('legend').childElementCount-1) hidden.add(idx);
  else hidden.clear();
  draw();
};
document.querySelectorAll('[data-area]').forEach(btn => btn.onclick = () => {
  area = btn.dataset.area;
  draw();
});
byId('weeks').onchange = event => chooseWeek(event.target.value);
byId('latest').onclick = () => chooseWeek();
byId('history').onclick = event => {
  if (event.target.dataset.week) {
    chooseWeek(event.target.dataset.week);
    window.scrollTo(0,0);
  }
};
byId('how').onclick = () => {
  byId('method').open = true;
  byId('method').scrollIntoView({block:'start'});
};

function notice() {
  const box = byId('notice');
  const end = reports.at(-1)?.end;
  const late = end && Date.now() > Date.parse(end + 'T00:00:00+08:00') + 12*days + 12*3600000;
  const message = [];
  if (offline) message.push('暂时无法联网，显示上次保存的周报');
  if (late) message.push('新一期待同步');
  box.hidden = !message.length || !end;
  box.textContent = message.join(' · ') + '，数据截至 ' + end;
}

function accept(rows) {
  if (!Array.isArray(rows) || !rows.length || rows.at(-1)?.proof === 'archive' || rows.some((r,i) =>
    !Number.isInteger(r.year) || !Number.isInteger(r.week) || r.week < 1 || r.week > 53 ||
    !/^\d{4}-\d{2}-\d{2}$/.test(r.end) || !Number.isFinite(Date.parse(r.end)) ||
    (i && r.end <= rows[i-1].end) ||
    !/^https:\/\/(?:ivdc\.chinacdc\.cn|www\.chinacdc\.cn|(?:www\.)?cpma\.org\.cn)\/[\w./-]+$/.test(r.url) ||
    !['pdf','archive','reviewed'].includes(r.proof) ||
    ['south','north'].some(name => {
      const v = r[name];
      return !v || ![v.ili,v.rate,v.index].every(Number.isFinite) ||
        v.ili < 0 || v.ili > 100 || v.rate < 0 || v.rate > 100 ||
        Math.abs(v.ili*v.rate - v.index) > .050001;
    })
  )) throw new Error('周报内容不完整');
  if (reports.length && rows.at(-1).end < reports.at(-1).end) throw new Error('旧版数据');
  if (JSON.stringify(reports) === JSON.stringify(rows)) return;
  reports = rows;
  dates.clear();
  weekMap.clear();
  for (const r of rows) {
    dates.set(r.end, r);
    weekMap.set(weekId(r), r);
  }
  byId('weeks').replaceChildren(...[...rows].reverse().map(r =>
    new Option(r.year + ' 年第 ' + r.week + ' 周',weekId(r))));
  byId('loading').hidden = true;
  byId('content').hidden = false;
  showReport(weekMap.get(new URL(location.href).searchParams.get('week')) || rows.at(-1));
}

const storageKey = 'flu-weekly-v1:' + location.pathname.replace(/index\.html$/, '');
async function refresh() {
  if (syncing) return;
  clearTimeout(retryTimer);
  syncing = true;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 10000);
  try {
    const response = await fetch('./weeks.json', {cache:'no-store', signal:controller.signal});
    if (!response.ok) throw new Error('获取失败');
    const rows = await response.json();
    accept(rows);
    offline = false;
    retryDelay = 3500;
    try { localStorage.setItem(storageKey,JSON.stringify(rows)); } catch {}
  } catch {
    offline = true;
    if (!reports.length) {
      byId('loading').innerHTML = '还没有保存过周报，连网后再试。 <button>重新加载</button>';
      byId('loading').querySelector('button').onclick = refresh;
    }
  } finally {
    clearTimeout(timeout);
    syncing = false;
    notice();
    // Web views may miss the online event when an offline reload is in progress.
    retryTimer = setTimeout(() => {
      if (!document.hidden) refresh();
    }, offline ? retryDelay : 30*60*1000);
    if (offline) retryDelay = Math.min(retryDelay*2, 5*60*1000);
  }
}

function openDialog(share) {
  byId('dialogTitle').textContent = share ? '分享周报' : '添加到主屏幕';
  byId('guide').hidden = share;
  byId('shareLink').hidden = !share;
  byId('instructions').showModal();
  if (share) {
    const input = byId('shareLink').querySelector('input');
    input.value = location.href;
    input.select();
  }
}
byId('share').onclick = async () => {
  try {
    if (navigator.share) {
      await navigator.share({title:document.title,url:location.href});
      return;
    }
    await navigator.clipboard.writeText(location.href);
    byId('toast').textContent = '周报链接已复制';
    byId('toast').hidden = false;
    setTimeout(() => { byId('toast').hidden = true; }, 2300);
  } catch (error) {
    if (error.name !== 'AbortError') openDialog(true);
  }
};
byId('install').hidden = matchMedia('(display-mode: standalone)').matches || !!navigator.standalone;
window.addEventListener('beforeinstallprompt', event => {
  event.preventDefault();
  installEvent = event;
});
window.addEventListener('appinstalled', () => { byId('install').hidden = true; });
byId('install').onclick = async () => {
  if (installEvent) {
    const pending = installEvent;
    installEvent = null;
    try { await pending.prompt(); return; } catch {}
  }
  openDialog(false);
};
try {
  const saved = localStorage.getItem(storageKey);
  if (saved) accept(JSON.parse(saved));
} catch {}
refresh();
window.addEventListener('online',refresh);
window.addEventListener('offline',() => { offline = true; notice(); });
document.addEventListener('visibilitychange',() => {
  if (!document.hidden) refresh();
});
if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('./sw.js').catch(() => {
    byId('toast').textContent = '当前浏览器暂时无法启用离线查看';
    byId('toast').hidden = false;
    setTimeout(() => { byId('toast').hidden = true; }, 4000);
  });
}
