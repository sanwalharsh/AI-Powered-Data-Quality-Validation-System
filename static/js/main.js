// ── DOM refs ──────────────────────────────────────────────────────────────────
const dropZone    = document.getElementById('dropZone');
const fileInput   = document.getElementById('fileInput');
const filePill    = document.getElementById('filePill');
const fileName    = document.getElementById('fileName');
const removeFile  = document.getElementById('removeFile');
const analyseBtn  = document.getElementById('analyseBtn');
const apiKey      = document.getElementById('apiKey');
const loadingOverlay  = document.getElementById('loadingOverlay');
const resultsSection  = document.getElementById('resultsSection');
const downloadBtn     = document.getElementById('downloadBtn');

let currentFile    = null;
let reportFilename = null;

// ── Drop zone ─────────────────────────────────────────────────────────────────
dropZone.addEventListener('click', () => fileInput.click());

dropZone.addEventListener('dragover', e => {
  e.preventDefault();
  dropZone.classList.add('drag-over');
});
dropZone.addEventListener('dragleave', () => dropZone.classList.remove('drag-over'));
dropZone.addEventListener('drop', e => {
  e.preventDefault();
  dropZone.classList.remove('drag-over');
  const f = e.dataTransfer.files[0];
  if (f) setFile(f);
});

fileInput.addEventListener('change', () => {
  if (fileInput.files[0]) setFile(fileInput.files[0]);
});

removeFile.addEventListener('click', () => {
  currentFile = null;
  fileInput.value = '';
  filePill.style.display  = 'none';
  dropZone.style.display  = '';
  analyseBtn.disabled     = true;
  resultsSection.style.display = 'none';
});

function setFile(f) {
  if (!f.name.endsWith('.csv')) {
    alert('Please upload a CSV file.');
    return;
  }
  currentFile = f;
  fileName.textContent     = f.name;
  filePill.style.display   = 'flex';
  dropZone.style.display   = 'none';
  analyseBtn.disabled      = false;
}

// ── Analyse ───────────────────────────────────────────────────────────────────
analyseBtn.addEventListener('click', async () => {
  if (!currentFile) return;

  loadingOverlay.style.display = 'flex';
  resultsSection.style.display = 'none';

  const form = new FormData();
  form.append('file', currentFile);
  form.append('api_key', apiKey.value.trim());

  try {
    const res  = await fetch('/analyse', { method: 'POST', body: form });
    const data = await res.json();

    if (data.error) {
      alert('Error: ' + data.error);
      return;
    }

    reportFilename = data.report_file;
    renderResults(data);

    resultsSection.style.display = 'block';
    resultsSection.scrollIntoView({ behavior: 'smooth', block: 'start' });
  } catch (err) {
    alert('Something went wrong: ' + err.message);
  } finally {
    loadingOverlay.style.display = 'none';
  }
});

// ── Download ──────────────────────────────────────────────────────────────────
downloadBtn.addEventListener('click', () => {
  if (reportFilename) {
    window.location.href = '/download/' + reportFilename;
  }
});

// ── Render ────────────────────────────────────────────────────────────────────
function renderResults({ result, charts, recommendations }) {
  // KPI cards
  const scoreColor = result.score >= 80 ? '#22c55e' : result.score >= 60 ? '#f59e0b' : '#ef4444';
  const kpis = [
    { label: 'Quality Score',   value: result.score,            unit: '/ 100', color: scoreColor },
    { label: 'Total Rows',      value: result.rows.toLocaleString(), unit: 'rows', color: '#38bdf8' },
    { label: 'Columns',         value: result.cols,              unit: 'cols', color: '#a78bfa' },
    { label: 'Missing Values',  value: result.total_missing,     unit: 'cells', color: result.total_missing ? '#ff6584' : '#22c55e' },
    { label: 'Duplicate Rows',  value: result.duplicate_rows,    unit: 'rows',  color: result.duplicate_rows ? '#ff6584' : '#22c55e' },
  ];
  document.getElementById('kpiGrid').innerHTML = kpis.map(k => `
    <div class="kpi-card">
      <div class="kpi-label">${k.label}</div>
      <div class="kpi-value" style="color:${k.color}">${k.value}</div>
      <div class="kpi-sub">${k.unit}</div>
    </div>
  `).join('');

  // Charts
  document.getElementById('chartGauge').src     = 'data:image/png;base64,' + charts.gauge;
  document.getElementById('chartBreakdown').src = 'data:image/png;base64,' + charts.breakdown;
  document.getElementById('chartDtype').src     = 'data:image/png;base64,' + charts.dtype_pie;

  const missingWrap = document.getElementById('missingChartWrap');
  if (charts.missing) {
    document.getElementById('chartMissing').src = 'data:image/png;base64,' + charts.missing;
    missingWrap.style.display = '';
  } else {
    missingWrap.style.display = 'none';
  }

  // Validation issues
  const issues = [
    {
      title:  'Missing Values',
      value:  result.total_missing,
      detail: result.total_missing ? `Across ${Object.values(result.missing).filter(v=>v>0).length} column(s)` : 'None found ✓',
      bad:    result.total_missing > 0,
    },
    {
      title:  'Duplicate Rows',
      value:  result.duplicate_rows,
      detail: result.duplicate_rows ? `${result.duplicate_rows} duplicate(s)` : 'All rows unique ✓',
      bad:    result.duplicate_rows > 0,
    },
    {
      title:  'Email Issues',
      value:  Object.values(result.email_issues).reduce((a,b)=>a+b,0),
      detail: Object.keys(result.email_issues).length ? Object.keys(result.email_issues).join(', ') : 'All valid ✓',
      bad:    Object.keys(result.email_issues).length > 0,
    },
    {
      title:  'Phone Issues',
      value:  Object.values(result.phone_issues).reduce((a,b)=>a+b,0),
      detail: Object.keys(result.phone_issues).length ? Object.keys(result.phone_issues).join(', ') : 'All valid ✓',
      bad:    Object.keys(result.phone_issues).length > 0,
    },
    {
      title:  'Negative Values',
      value:  Object.values(result.negative_issues).reduce((a,b)=>a+b,0),
      detail: Object.keys(result.negative_issues).length ? Object.keys(result.negative_issues).join(', ') : 'None found ✓',
      bad:    Object.keys(result.negative_issues).length > 0,
    },
  ];
  document.getElementById('issuesGrid').innerHTML = issues.map(i => `
    <div class="issue-card ${i.bad ? '' : 'good'}">
      <div class="issue-title">${i.title}</div>
      <div class="issue-value ${i.bad ? 'bad' : 'ok'}">${i.value}</div>
      <div class="kpi-sub">${i.detail}</div>
    </div>
  `).join('');

  // Recommendations
  document.getElementById('recsList').innerHTML = recommendations.map(r =>
    `<li>${r}</li>`
  ).join('');

  // Column stats table
  document.getElementById('colTableBody').innerHTML = result.col_stats.map(s => {
    const typeTag = s.kind === 'numeric'
      ? `<span class="tag tag-num">numeric</span>`
      : `<span class="tag tag-cat">text</span>`;
    const info = s.kind === 'numeric' && s.mean !== null
      ? `μ=${s.mean} · σ=${s.std}`
      : s.top_values
        ? 'Top: ' + Object.keys(s.top_values).slice(0,2).join(', ')
        : '—';
    return `
      <tr>
        <td>${s.name}</td>
        <td>${typeTag}</td>
        <td>${s.non_null}</td>
        <td style="color:${s.null>0?'#ff6584':'#22c55e'}">${s.null}</td>
        <td>${s.unique}</td>
        <td style="color:var(--txt3)">${info}</td>
      </tr>
    `;
  }).join('');
}
