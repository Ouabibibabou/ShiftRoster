'use strict';

const byId = id => document.getElementById(id);
const volunteersFile = byId('volunteers');
const shiftsFile = byId('shifts');
const absentSelect = byId('absent');
const state = { inputs: null, baseline: null, current: null, absent: [], busy: false };

function updateControls() {
  byId('demo').disabled = state.busy;
  volunteersFile.disabled = state.busy;
  shiftsFile.disabled = state.busy;
  byId('build').disabled = state.busy || !volunteersFile.files.length || !shiftsFile.files.length;
  absentSelect.disabled = state.busy || absentSelect.options.length <= 1;
  byId('repair').disabled = state.busy || !absentSelect.value;
  byId('export').disabled = state.busy || !state.current;
  byId('reset').hidden = !state.absent.length;
  byId('reset').disabled = state.busy;
}

async function task(action) {
  if (state.busy) return;
  state.busy = true;
  byId('error').hidden = true;
  updateControls();
  try {
    await action();
  } catch (error) {
    byId('error').textContent = error.message;
    byId('error').hidden = false;
    if (!state.current) byId('status').textContent = 'No schedule available.';
  } finally {
    state.busy = false;
    updateControls();
  }
}

async function request(inputs, repair = {}) {
  const response = await fetch('/api/schedule', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...inputs, ...repair }),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'The solver could not build a schedule.');
  return result;
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function render(result) {
  const unavailable = result.volunteers.filter(person => state.absent.includes(person.id));
  byId('absences').textContent = unavailable.length
    ? `Unavailable: ${unavailable.map(person => person.name).join(', ')}` : '';
  byId('absences').hidden = !unavailable.length;
  const prior = new Set(state.baseline.assignments.map(([, id]) => id));
  absentSelect.replaceChildren(new Option('Select a volunteer', ''));
  for (const person of result.volunteers) {
    if (state.absent.includes(person.id)) continue;
    const detail = prior.has(person.id) ? ' · baseline assignment' : '';
    absentSelect.add(new Option(`${person.name} (${person.id})${detail}`, person.id));
  }

  const label = result.repair ? 'Repaired roster' : 'Baseline roster';
  byId('status').textContent = `${label} · ${result.optimal ? 'Optimal solution' : 'Feasible solution · optimality unproven'}`;
  byId('filled').textContent = `${result.filled} / ${result.required}`;
  byId('open').textContent = result.required - result.filled;
  byId('changed').textContent = result.repair ? result.changed : '—';
  byId('metrics').hidden = false;
  byId('schedule').hidden = false;
  byId('rows').replaceChildren(...result.shifts.map(shift => {
    const row = document.createElement('tr');
    const staff = document.createElement('td');
    for (const person of shift.assigned) {
      staff.append(element('span', person.added ? `${person.name} (added)` : person.name,
        person.added ? 'person added' : 'person'));
    }
    if (!shift.assigned.length) staff.append(element('span', 'Unassigned', 'muted'));
    for (const person of shift.removed) staff.append(element('span', `Removed: ${person.name}`, 'removed'));
    row.append(element('td', `${shift.start}–${shift.end}`), element('td', shift.role), staff,
      element('td', shift.gap ? `${shift.gap} open` : 'Filled', shift.gap ? 'gap' : 'muted'));
    return row;
  }));
}

async function generate(inputs, label) {
  const result = await request(inputs);
  Object.assign(state, { inputs, baseline: result, current: result, absent: [] });
  byId('source').textContent = label;
  render(result);
}

async function loadDemo() {
  const [volunteers, shifts] = await Promise.all(['/demo/volunteers.csv', '/demo/shifts.csv'].map(async url => {
    const response = await fetch(url);
    if (!response.ok) throw new Error('The sample event could not be loaded.');
    return response.text();
  }));
  await generate({ volunteers_csv: volunteers, shifts_csv: shifts }, 'Sample event');
  volunteersFile.value = '';
  shiftsFile.value = '';
}

function csvCell(value) {
  let text = String(value);
  if (/^[\s\uFEFF]*[=+\-@]|^[\t\r\n]/.test(text)) text = `'${text}`;
  return `"${text.replaceAll('"', '""')}"`;
}

function exportSchedule(result) {
  const rows = [['shift_id', 'role', 'start', 'end', 'required', 'volunteer_id', 'volunteer_name', 'status']];
  for (const shift of result.shifts) {
    const common = [shift.id, shift.role, shift.start, shift.end, shift.required];
    for (const person of shift.assigned) rows.push([...common, person.id, person.name, person.added ? 'ADDED' : 'ASSIGNED']);
    for (const person of shift.removed) rows.push([...common, person.id, person.name, 'REMOVED']);
    for (let i = 0; i < shift.gap; i++) rows.push([...common, '', '', 'OPEN']);
  }
  const csv = rows.map(row => row.map(csvCell).join(',')).join('\r\n');
  const url = URL.createObjectURL(new Blob(['\ufeff', csv, '\r\n'], { type: 'text/csv;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = result.repair ? 'repaired-roster.csv' : 'baseline-roster.csv';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

byId('demo').addEventListener('click', () => task(loadDemo));
byId('build').addEventListener('click', () => task(async () => {
  const files = [volunteersFile.files[0], shiftsFile.files[0]];
  if (files.some(file => file.size > 384_000)) throw new Error('Choose CSV files under 384 KB each.');
  const [volunteers, shifts] = await Promise.all(files.map(file => file.text()));
  await generate({ volunteers_csv: volunteers, shifts_csv: shifts }, 'Uploaded event');
}));
byId('repair').addEventListener('click', () => task(async () => {
  const absent = [...state.absent, absentSelect.value];
  const result = await request(state.inputs, { baseline: state.baseline.assignments, absent });
  Object.assign(state, { absent, current: result });
  render(result);
}));
byId('reset').addEventListener('click', () => task(() => {
  Object.assign(state, { absent: [], current: state.baseline });
  render(state.baseline);
}));
byId('export').addEventListener('click', () => exportSchedule(state.current));
for (const control of [volunteersFile, shiftsFile, absentSelect]) control.addEventListener('change', updateControls);
task(loadDemo);
