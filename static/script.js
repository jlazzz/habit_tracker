const MS_PER_DAY = 1000 * 60 * 60 * 24;
const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const SVG_NS = 'http://www.w3.org/2000/svg';
const PERIOD_TITLES = { '7': 'Last 7 days', '30': 'Last 30 days', '90': 'Last 90 days', '365': 'Last year', 'all': 'All time' };
// Narrowest a day can be drawn in the ledger before days are grouped into weeks, then months
const MIN_CELL_SLOT = 8;
const SORT_LABELS = { streak: 'Streak' };
// Longer periods are charted per week; a bar per day gets too thin to read
const MAX_DAILY_BARS = 92;
const MIN_BAR_SLOT = 5;
const MAX_CALENDAR_WEEKS = 53;
// Day ratings, worst to best; stored as 1, 2, 3
const RATINGS = [{ value: 1, label: 'Bad' }, { value: 2, label: 'Okay' }, { value: 3, label: 'Good' }];
const MAX_NOTES_SHOWN = 40;
// What a thing on the To try list can be
const TRY_KINDS = [{ value: 'place', label: 'Place', plural: 'Places' }, { value: 'experience', label: 'Experience', plural: 'Experiences' },
    { value: 'hobby', label: 'Hobby', plural: 'Hobbies' }, { value: 'recipe', label: 'Recipe', plural: 'Recipes' }];
// The parts of life a habit can belong to
const AREAS = [{ value: 'body', label: 'Body' }, { value: 'mind', label: 'Mind' }, { value: 'people', label: 'People' }, { value: 'learning', label: 'Learning' }];
// Wording for the two "days since" lists: things to do now and then, and people to stay in touch with
const SINCE_LISTS = {
    task: { list: 'task-list', edit: 'task-edit', logs: 'logs', count: 'task-count', section: 'tasks', empty: 'Nothing is being counted yet. Press the pencil to add something.', done: 'Done today', short: 'Done', times: 'Done', never: 'Never done' },
    person: { list: 'people-list', edit: 'people-edit', logs: 'people-logs', count: 'people-count', section: 'people', empty: 'No one yet. Press the pencil to add someone.', done: 'In touch today', short: 'In touch', times: 'In touch', never: 'Not in touch yet' },
};

const state = {
    habits: [],
    tasks: [],
    days: {},                 // date string -> { rating, note }
    tries: [],
    tryFilter: loadSetting('tryFilter', 'all'),   // 'all' or a kind
    tryKind: loadSetting('tryKind', null),        // kind given to the next thing added
    openTry: null,            // id of the done item whose rating and note are open for editing
    day: startOfToday(),      // the day shown on the Today view
    period: loadSetting('period', '30'),
    sort: loadSetting('ledgerSort', null),        // null: the owner's own order
    editing: null,            // the section whose list is open for editing in place, if any
};
// Only the streak can be sorted on now; an older saved sort goes back to the owner's order
if (state.sort && !SORT_LABELS[state.sort.key]) state.sort = null;

// ---------- dates ----------
// All dates are the viewer's local calendar dates as YYYY-MM-DD.
// (toISOString() would give the UTC date, which is the wrong day for part of every day.)

function localDateString(date) {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
}

function parseLocalDate(dateString) {
    const [year, month, day] = dateString.split('-').map(Number);
    return new Date(year, month - 1, day);
}

function addDays(date, days) {
    return new Date(date.getFullYear(), date.getMonth(), date.getDate() + days);
}

// Whole calendar days from one local date to another (rounding absorbs DST's 23/25 hour days)
function daysBetween(from, to) {
    return Math.round((to - from) / MS_PER_DAY);
}

function startOfToday() {
    return addDays(new Date(), 0);
}

// Monday = 0 ... Sunday = 6
function weekdayIndex(date) {
    return (date.getDay() + 6) % 7;
}

function shortDate(date) {
    return `${WEEKDAYS[weekdayIndex(date)]} ${date.getDate()} ${date.toLocaleDateString('en-US', { month: 'short' })}`;
}

function longDate(date) {
    return `${date.getDate()} ${date.toLocaleDateString('en-US', { month: 'long' })} ${date.getFullYear()}`;
}

function pluralDays(count) {
    return `${count} ${count === 1 ? 'day' : 'days'}`;
}

// ---------- statistics ----------

// The first day a habit counts from: when it was added, or its first check-off if that is earlier
function habitStart(habit, today) {
    const candidates = [habit.created, habit.done[0], localDateString(today)].filter(Boolean).sort();
    return parseLocalDate(candidates[0]);
}

// done: Set of YYYY-MM-DD strings. A streak still counts if today isn't checked off yet.
function habitStats(done, today) {
    let cursor = done.has(localDateString(today)) ? today : addDays(today, -1);
    let current = 0;
    while (done.has(localDateString(cursor))) {
        current++;
        cursor = addDays(cursor, -1);
    }

    let best = 0;
    let run = 0;
    let previous = null;
    for (const dateString of [...done].sort()) {
        const date = parseLocalDate(dateString);
        run = previous && daysBetween(previous, date) === 1 ? run + 1 : 1;
        best = Math.max(best, run);
        previous = date;
    }
    return { current, best };
}

// How a habit did between two dates (inclusive). Days before the habit started don't count against it.
function habitPeriodStats(habit, from, to, today) {
    const start = habitStart(habit, today);
    const first = start > from ? start : from;
    if (first > to) return { active: 0, done: 0, rate: null };
    const firstString = localDateString(first);
    const lastString = localDateString(to);
    const active = daysBetween(first, to) + 1;
    const done = habit.done.filter(d => d >= firstString && d <= lastString).length;
    return { active, done, rate: done / active };
}

// period: '7' | '30' | '90' | '365' | 'all'
// dayDates: dates that have a rating or note, so "all" reaches back to those too
function periodRange(period, habits, today, dayDates) {
    if (period === 'all') {
        let from = today;
        for (const habit of habits) {
            const start = habitStart(habit, today);
            if (start < from) from = start;
        }
        const firstDay = [...(dayDates || [])].sort()[0];
        if (firstDay && parseLocalDate(firstDay) < from) from = parseLocalDate(firstDay);
        return { from, to: today, days: daysBetween(from, today) + 1 };
    }
    const days = Number(period);
    return { from: addDays(today, -(days - 1)), to: today, days };
}

// One entry per day: how many habits existed and how many were done
function dailySeries(habits, from, to, today) {
    const starts = habits.map(habit => localDateString(habitStart(habit, today)));
    const doneSets = habits.map(habit => new Set(habit.done));
    const series = [];
    for (let date = from; date <= to; date = addDays(date, 1)) {
        const dateString = localDateString(date);
        let active = 0;
        let done = 0;
        habits.forEach((habit, i) => {
            if (starts[i] <= dateString) {
                active++;
                if (doneSets[i].has(dateString)) done++;
            }
        });
        series.push({ date, active, done });
    }
    return series;
}

// Group a daily series into Monday-to-Sunday weeks
function weeklySeries(daily) {
    const weeks = [];
    for (const day of daily) {
        const last = weeks[weeks.length - 1];
        if (last && weekdayIndex(day.date) !== 0) {
            last.active += day.active;
            last.done += day.done;
            last.end = day.date;
        } else {
            weeks.push({ date: day.date, end: day.date, active: day.active, done: day.done });
        }
    }
    return weeks;
}

function weekdayBreakdown(daily) {
    const totals = WEEKDAYS.map(name => ({ name, active: 0, done: 0 }));
    for (const day of daily) {
        totals[weekdayIndex(day.date)].active += day.active;
        totals[weekdayIndex(day.date)].done += day.done;
    }
    return totals.map(t => ({ ...t, rate: t.active ? t.done / t.active : null }));
}

function recordSummary(habits, period, today, dayDates) {
    const range = periodRange(period, habits, today, dayDates);
    const daily = dailySeries(habits, range.from, range.to, today);
    const active = daily.reduce((sum, d) => sum + d.active, 0);
    const done = daily.reduce((sum, d) => sum + d.done, 0);

    // The same number of days immediately before, for comparison ("all" has nothing before it)
    const previousTo = addDays(range.from, -1);
    const previousFrom = addDays(range.from, -range.days);
    let previousRate = null;
    if (period !== 'all') {
        const previous = dailySeries(habits, previousFrom, previousTo, today);
        const previousActive = previous.reduce((sum, d) => sum + d.active, 0);
        if (previousActive) previousRate = previous.reduce((sum, d) => sum + d.done, 0) / previousActive;
    }

    const entries = habits.map(habit => {
        const stats = habitPeriodStats(habit, range.from, range.to, today);
        const before = period === 'all' ? { rate: null } : habitPeriodStats(habit, previousFrom, previousTo, today);
        const streaks = habitStats(new Set(habit.done), today);
        return {
            habit,
            ...stats,
            change: stats.rate !== null && before.rate !== null ? stats.rate - before.rate : null,
            streak: streaks.current,
            best: streaks.best,
        };
    });

    return {
        range,
        daily,
        active,
        done,
        rate: active ? done / active : null,
        change: active && previousRate !== null ? done / active - previousRate : null,
        perfectDays: daily.filter(d => d.active > 0 && d.done === d.active).length,
        countedDays: daily.filter(d => d.active > 0).length,
        weekdays: weekdayBreakdown(daily),
        entries,
    };
}

// No sort keeps the owner's order. Missing values always sort last, whichever direction is chosen
function sortEntries(entries, sort) {
    if (!sort) return entries;
    const direction = sort.descending ? -1 : 1;
    return [...entries].sort((a, b) => {
        if (sort.key === 'name') return direction * a.habit.name.localeCompare(b.habit.name);
        const x = a[sort.key];
        const y = b[sort.key];
        if (x === null && y === null) return a.habit.name.localeCompare(b.habit.name);
        if (x === null) return 1;
        if (y === null) return -1;
        return direction * (x - y) || a.habit.name.localeCompare(b.habit.name);
    });
}

// Average gap between the days a task was done, or null with fewer than two
function averageInterval(log) {
    if (log.length < 2) return null;
    return daysBetween(parseLocalDate(log[0]), parseLocalDate(log[log.length - 1])) / (log.length - 1);
}

function formatPercent(rate) {
    return rate === null ? '—' : `${Math.round(rate * 100)}%`;
}

function formatChange(change) {
    if (change === null) return '';
    const points = Math.round(change * 100);
    if (points === 0) return 'no change';
    return `${points > 0 ? '▲' : '▼'} ${Math.abs(points)} pts`;
}

// ---------- small DOM helpers ----------

function el(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
}

function svg(tag, attributes) {
    const element = document.createElementNS(SVG_NS, tag);
    for (const [name, value] of Object.entries(attributes || {})) element.setAttribute(name, value);
    return element;
}

function loadSetting(name, fallback) {
    try {
        const value = JSON.parse(localStorage.getItem(`habits.${name}`));
        return value === null ? fallback : value;
    } catch (error) {
        return fallback;
    }
}

function saveSetting(name, value) {
    try {
        localStorage.setItem(`habits.${name}`, JSON.stringify(value));
    } catch (error) {
        // Private windows may refuse storage; the setting just won't be remembered
    }
}

function showError(message) {
    const error = document.getElementById('error');
    error.textContent = message;
    error.hidden = !message;
}

// fetch wrapper: sends JSON, returns the parsed body, and shows the server's error message on failure
async function api(method, url, payload) {
    const options = { method };
    if (payload !== undefined) {
        options.headers = { 'Content-Type': 'application/json' };
        options.body = JSON.stringify(payload);
    }
    try {
        const response = await fetch(url, options);
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
            showError(data.error || `Request failed (${response.status})`);
            return null;
        }
        showError('');
        return data;
    } catch (error) {
        showError('Could not reach the server');
        return null;
    }
}

function textButton(label, className, onClick) {
    const button = el('button', className, label);
    button.type = 'button';
    button.addEventListener('click', onClick);
    return button;
}

// A button that asks for a second click before running onConfirm
function confirmButton(label, className, onConfirm) {
    const button = el('button', className, label);
    button.type = 'button';
    let armed = false;
    let timer = null;
    button.addEventListener('click', () => {
        if (armed) {
            clearTimeout(timer);
            onConfirm();
            return;
        }
        armed = true;
        button.textContent = 'Click again to delete';
        timer = setTimeout(() => {
            armed = false;
            button.textContent = label;
        }, 4000);
    });
    return button;
}

// Replace a name with a text box; Enter saves, Escape or leaving the box cancels
function startRename(nameElement, currentName, onSave) {
    const input = el('input', 'rename');
    input.type = 'text';
    input.value = currentName;
    input.setAttribute('aria-label', `Rename ${currentName}`);
    let finished = false;
    const finish = (save) => {
        if (finished) return;
        finished = true;
        const name = input.value.trim();
        if (save && name && name !== currentName) {
            onSave(name);
        } else {
            input.replaceWith(nameElement);
        }
    };
    input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            finish(true);
        }
        if (e.key === 'Escape') finish(false);
    });
    input.addEventListener('blur', () => finish(false));
    // The name sits inside the row's <label>; don't let clicks in the box tick the habit
    input.addEventListener('click', (e) => e.preventDefault());
    nameElement.replaceWith(input);
    input.focus();
    input.select();
}

function rowActions(nameElement, currentName, onRename, onDelete, extraButtons) {
    const actions = el('div', 'actions');
    (extraButtons || []).forEach(button => actions.appendChild(button));
    actions.appendChild(textButton('Rename', 'box-button', () => startRename(nameElement, currentName, onRename)));
    actions.appendChild(confirmButton('Delete', 'box-button danger', onDelete));
    return actions;
}

// ---------- data ----------

async function fetchHabits() {
    const habits = await api('GET', '/habits');
    if (habits) {
        state.habits = habits;
        render();
    }
}

async function fetchTasks() {
    const tasks = await api('GET', '/tasks');
    if (tasks) {
        state.tasks = tasks;
        render();
    }
}

async function addHabit(name) {
    if (await api('POST', '/habits', { name, created: localDateString(new Date()) })) fetchHabits();
}

async function renameHabit(id, name) {
    await api('PATCH', `/habits/${id}`, { name });
    fetchHabits();
}

async function deleteHabit(id) {
    await api('DELETE', `/habits/${id}`);
    fetchHabits();
}

// Move a habit one place up (-1) or down (+1) the list
async function moveHabit(id, direction) {
    const ids = state.habits.map(habit => habit.id);
    const from = ids.indexOf(id);
    const to = from + direction;
    if (to < 0 || to >= ids.length) return;
    [ids[from], ids[to]] = [ids[to], ids[from]];
    await api('PUT', '/habits/order', { ids });
    fetchHabits();
}

async function fetchDays() {
    const days = await api('GET', '/days');
    if (days) {
        state.days = {};
        days.forEach(day => { state.days[day.date] = { rating: day.rating, note: day.note }; });
        render();
    }
}

// Save part of a day's entry ({rating} or {note}) and keep the local copy in step
async function saveDay(dateString, changes) {
    const saved = await api('PUT', `/days/${dateString}`, changes);
    if (!saved) return false;
    if (saved.rating === null && !saved.note) delete state.days[dateString];
    else state.days[dateString] = { rating: saved.rating, note: saved.note };
    return true;
}

async function setHabitArea(id, area) {
    await api('PATCH', `/habits/${id}`, { area });
    fetchHabits();
}

async function addTask(name, kind) {
    if (await api('POST', '/tasks', { name, kind })) fetchTasks();
}

async function markTaskDone(id) {
    await api('PATCH', `/tasks/${id}`, { last_done: localDateString(new Date()) });
    fetchTasks();
}

async function undoTaskToday(id) {
    await api('DELETE', `/tasks/${id}/log/${localDateString(new Date())}`);
    fetchTasks();
}

async function renameTask(id, name) {
    await api('PATCH', `/tasks/${id}`, { name });
    fetchTasks();
}

async function deleteTask(id) {
    await api('DELETE', `/tasks/${id}`);
    fetchTasks();
}

// ---------- Today ----------

function areaLabel(value) {
    const area = AREAS.find(a => a.value === value);
    return area ? area.label : null;
}

// Edit control for a habit's area; pressing the chosen one again clears it
function areaChoice(habit) {
    const row = el('div', 'actions area-row');
    row.appendChild(el('span', 'label', 'Area'));
    const choice = el('div', 'area-choice');
    choice.setAttribute('role', 'radiogroup');
    choice.setAttribute('aria-label', `Area for ${habit.name}`);
    AREAS.forEach(({ value, label }) => {
        const selected = habit.area === value;
        const button = el('button', '', label);
        button.type = 'button';
        button.setAttribute('role', 'radio');
        button.setAttribute('aria-checked', String(selected));
        button.addEventListener('click', () => setHabitArea(habit.id, selected ? null : value));
        choice.appendChild(button);
    });
    row.appendChild(choice);
    return row;
}

// The headline count and progress line, which change with every tick
function renderTally() {
    const dayString = localDateString(state.day);
    const total = state.habits.length;
    const done = state.habits.filter(habit => habit.done.includes(dayString)).length;

    const tally = document.getElementById('tally');
    tally.innerHTML = '';
    tally.className = 'tally' + (total > 0 && done === total ? ' complete' : '');
    if (total > 0) {
        tally.appendChild(el('span', 'count', String(done)));
        tally.appendChild(el('span', 'total', `of ${total}`));
        tally.setAttribute('aria-label', `${done} of ${total} habits done`);
    }
    document.getElementById('progress-bar').style.width = total ? `${(done / total) * 100}%` : '0';
}

// ---------- the ledger ----------

// Split a period into the columns of the ledger: days if they fit, otherwise weeks, otherwise months
function ledgerColumns(range, width) {
    const group = (unit) => {
        const columns = [];
        for (let date = range.from; date <= range.to; date = addDays(date, 1)) {
            const starts = columns.length === 0 || unit === 'day'
                || (unit === 'week' ? weekdayIndex(date) === 0 : date.getDate() === 1);
            if (starts) columns.push({ from: date, to: date });
            else columns[columns.length - 1].to = date;
        }
        return columns;
    };
    for (const unit of ['day', 'week']) {
        const columns = group(unit);
        if (columns.length * MIN_CELL_SLOT <= width) return { unit, columns };
    }
    return { unit: 'month', columns: group('month') };
}

function columnLabel(column) {
    return column.from.getTime() === column.to.getTime()
        ? shortDate(column.from) : `${shortDate(column.from)} – ${shortDate(column.to)}`;
}

// Fill a .cells row. describe(column) returns null for a blank, or { tip, share, level, noted }
function fillCells(container, ledger, describe) {
    const today = localDateString(startOfToday());
    const selected = localDateString(state.day);
    container.innerHTML = '';
    container.style.setProperty('--n', ledger.columns.length);
    ledger.columns.forEach(column => {
        const cell = document.createElement('i');
        const what = describe(column);
        if (what) {
            cell.className = 'cell-box';
            cell.setAttribute('data-tip', what.tip);
            const fill = document.createElement('b');
            if (what.level) fill.className = `level-${what.level}`;
            fill.style.height = `${what.share * 100}%`;
            cell.appendChild(fill);
            if (what.noted) cell.classList.add('noted');
        }
        if (ledger.unit === 'day') {
            const day = localDateString(column.from);
            cell.dataset.day = day;
            if (day === selected) cell.classList.add('selected');
            if (day === today) cell.classList.add('today');
        }
        container.appendChild(cell);
    });
}

// The dates above the columns. Only as many as there is room to read.
function renderDayHeads(ledger, width) {
    const container = document.getElementById('day-heads');
    fillCells(container, ledger, () => null);
    const slot = Math.min(width / ledger.columns.length, 66);
    const last = ledger.columns.length - 1;
    const short = ledger.unit === 'day' && ledger.columns.length <= 31;
    let previousLabel = -100;
    ledger.columns.forEach((column, i) => {
        const cell = container.children[i];
        cell.setAttribute('data-tip', columnLabel(column) + (ledger.unit === 'day' ? ' · show this day' : ''));
        if (short) {
            if (slot >= 18 || (last - i) % 7 === 0) cell.textContent = column.from.getDate();
        } else {
            const before = i > 0 ? ledger.columns[i - 1].from : null;
            const newMonth = !before || before.getMonth() !== column.from.getMonth();
            if (newMonth && (i - previousLabel) * slot >= 34 && (last - i) * slot >= 14) {
                cell.textContent = ledger.unit === 'month' && column.from.getMonth() === 0
                    ? column.from.getFullYear() : column.from.toLocaleDateString('en-US', { month: 'short' });
                previousLabel = i;
            }
        }
    });
}

// How one habit did in one column, or null before it started
function habitColumn(habit, done, start, column) {
    let active = 0;
    let count = 0;
    for (let date = column.from > start ? column.from : start; date <= column.to; date = addDays(date, 1)) {
        active++;
        if (done.has(localDateString(date))) count++;
    }
    if (!active) return null;
    const single = column.from.getTime() === column.to.getTime();
    return { share: count / active, tip: `${columnLabel(column)} · ${single ? (count ? 'done' : 'missed') : `${count} of ${active}`}` };
}

let shown = null;   // the summary and columns the ledger was last drawn with

function ledgerSummary() {
    const today = startOfToday();
    const summary = recordSummary(state.habits, state.period, today, Object.keys(state.days));
    const width = document.getElementById('day-heads').clientWidth || 280;
    shown = { today, summary, width, ledger: ledgerColumns(summary.range, width) };
    return shown;
}

// The parts of a habit's row that a tick changes
function fillHabitRow(row, entry) {
    const { today, ledger } = shown;
    const done = new Set(entry.habit.done);
    const start = habitStart(entry.habit, today);
    row.classList.toggle('done', done.has(localDateString(state.day)));
    fillCells(row.querySelector('.cells'), ledger, column => habitColumn(entry.habit, done, start, column));
    const stats = row.querySelector('.stats');
    stats.innerHTML = '';
    stats.setAttribute('data-tip', entry.active
        ? `${formatPercent(entry.rate)} · ${entry.done} of ${pluralDays(entry.active)} · streak ${pluralDays(entry.streak)} · best ${entry.best}` : 'Not started in this period');
    stats.appendChild(el('span', 'streak', String(entry.streak)));
}

// Tick or untick a habit for the day on screen. The row updates at once; the server follows.
async function setHabitDay(habit, row, done) {
    const dayString = localDateString(state.day);
    habit.done = habit.done.filter(d => d !== dayString);
    if (done) habit.done = [...habit.done, dayString].sort();

    const { summary } = ledgerSummary();
    fillHabitRow(row, summary.entries.find(entry => entry.habit === habit));
    renderTally();
    renderRecord();

    const saved = await api('PUT', `/habits/${habit.id}/history/${dayString}`, { done });
    if (!saved) fetchHabits();
}

function renderLedger() {
    const { summary, ledger, width } = ledgerSummary();
    const day = state.day;
    renderDayHeads(ledger, width);

    document.querySelectorAll('.ledger-head [data-sort]').forEach(button => {
        const active = Boolean(state.sort) && button.dataset.sort === state.sort.key;
        button.setAttribute('aria-pressed', String(active));
        button.textContent = SORT_LABELS[button.dataset.sort] + (active ? (state.sort.descending ? ' ↓' : ' ↑') : '');
    });

    if (state.editing === 'habits') {
        renderEditList('habits');
        return;
    }
    const habitList = document.getElementById('habit-list');
    habitList.innerHTML = '';
    if (state.habits.length === 0) {
        habitList.appendChild(el('li', 'empty', 'Nothing here yet. Press the pencil to add your first habit.'));
    }
    sortEntries(summary.entries, state.sort).forEach(entry => {
        const habit = entry.habit;
        const li = document.createElement('li');
        const row = el('div', 'habit ledger-row');
        row.dataset.habit = habit.name;

        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.id = `habit-${habit.id}`;
        checkbox.checked = habit.done.includes(localDateString(day));
        checkbox.setAttribute('aria-label', `${habit.name}, ${shortDate(day)}`);
        checkbox.addEventListener('change', () => setHabitDay(habit, row, checkbox.checked));

        const name = el('label', 'name');
        name.htmlFor = checkbox.id;
        name.appendChild(el('span', 'name-text', habit.name));

        const tick = el('label', 'tick');
        tick.htmlFor = checkbox.id;
        const check = svg('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true' });
        check.appendChild(svg('path', { d: 'M4 12.5 L10 18.5 L20 6' }));
        tick.appendChild(check);

        row.append(checkbox, name, el('div', 'cells'), el('div', 'stats'), tick);
        fillHabitRow(row, entry);
        li.appendChild(row);
        habitList.appendChild(li);
    });
}

// The habits panel (the list's More link): order, name, area, delete
function renderHabitPanel() {
    const list = document.getElementById('habit-edit');
    list.innerHTML = '';
    if (state.habits.length === 0) list.appendChild(el('li', 'empty', 'Nothing here yet. Add the first habit below.'));
    state.habits.forEach((habit, i) => {
        const li = document.createElement('li');
        const name = el('div', 'name');
        const nameText = el('span', 'name-text', habit.name);
        name.appendChild(nameText);
        const up = textButton('↑ Up', 'box-button', () => moveHabit(habit.id, -1));
        const down = textButton('↓ Down', 'box-button', () => moveHabit(habit.id, 1));
        up.disabled = i === 0;
        down.disabled = i === state.habits.length - 1;
        up.setAttribute('aria-label', `Move ${habit.name} up`);
        down.setAttribute('aria-label', `Move ${habit.name} down`);
        li.append(name, rowActions(nameText, habit.name,
            (newName) => renameHabit(habit.id, newName), () => deleteHabit(habit.id), [up, down]), areaChoice(habit));
        list.appendChild(li);
    });
}

function renderToday() {
    const daysAgo = daysBetween(state.day, startOfToday());
    const day = state.day;

    document.getElementById('view').classList.toggle('past', daysAgo > 0);
    document.getElementById('day-label').textContent =
        daysAgo === 0 ? '' : daysAgo === 1 ? 'Yesterday' : `${daysAgo} days ago`;
    document.getElementById('tick-head').textContent = daysAgo === 0 ? 'Today' : `${day.getDate()} ${day.toLocaleDateString('en-US', { month: 'short' })}`;
    const title = document.getElementById('day-title');
    title.textContent = `${day.toLocaleDateString('en-US', { weekday: 'long' })}, ${day.getDate()} ${day.toLocaleDateString('en-US', { month: 'long' })}`;
    document.getElementById('day-next').disabled = daysAgo === 0;
    document.getElementById('day-today').hidden = daysAgo === 0;
    renderTally();
    renderLedger();
    renderDayEntry();
    renderSinceList('task', startOfToday());
    renderSinceList('person', startOfToday());
}

function ratingMark(value) {
    const mark = el('span', `mark level-${value}`);
    mark.appendChild(document.createElement('i'));
    mark.setAttribute('aria-hidden', 'true');
    return mark;
}

// On the single scrolling column the note box grows with its text; on one screen it keeps to its section
function fitNote() {
    const note = document.getElementById('day-note');
    note.style.height = 'auto';
    if (!oneScreen.matches) note.style.height = `${note.scrollHeight}px`;
}

// A note is saved shortly after typing stops, and at once when leaving the box or the day
const pendingNote = { timer: null, date: null };

async function flushNote() {
    if (pendingNote.date === null) return;
    clearTimeout(pendingNote.timer);
    const date = pendingNote.date;
    pendingNote.date = null;
    const saved = await saveDay(date, { note: document.getElementById('day-note').value });
    if (pendingNote.date === null) document.getElementById('note-status').textContent = saved ? 'Saved' : 'Not saved';
    if (saved && shown) renderRecentNotes(shown.summary);
}

function noteChanged() {
    fitNote();
    clearTimeout(pendingNote.timer);
    pendingNote.date = localDateString(state.day);
    pendingNote.timer = setTimeout(flushNote, 700);
    document.getElementById('note-status').textContent = 'Saving…';
}

// Put another day on screen, saving any half-typed note for the day being left first
async function showDay(date) {
    await flushNote();
    document.getElementById('note-status').textContent = '';
    state.day = date;
    render();
}

// Fill a .rating element with the Bad / Okay / Good buttons. onPick gets the new rating,
// or null when the chosen one is pressed again to clear it.
function fillRating(container, current, onPick) {
    container.innerHTML = '';
    RATINGS.forEach(({ value, label }) => {
        const selected = current === value;
        const button = el('button');
        button.type = 'button';
        button.setAttribute('role', 'radio');
        button.setAttribute('aria-checked', String(selected));
        button.appendChild(ratingMark(value));
        button.appendChild(document.createTextNode(label));
        button.addEventListener('click', () => onPick(selected ? null : value));
        container.appendChild(button);
    });
}

function renderDayEntry() {
    const dayString = localDateString(state.day);
    const entry = state.days[dayString] || { rating: null, note: '' };

    fillRating(document.getElementById('rating'), entry.rating, async (rating) => {
        await saveDay(dayString, { rating });
        renderDayEntry();
    });

    // Leave the box alone while it is being typed in
    const note = document.getElementById('day-note');
    if (document.activeElement !== note && pendingNote.date === null) {
        note.value = entry.note;
        fitNote();
    }
}

// People are listed longest-ago first, so whoever is most overdue is at the top; tasks keep their order
function itemsOfKind(kind) {
    const items = state.tasks.filter(task => task.kind === kind);
    if (kind === 'person') items.sort((a, b) => (a.last_done || '').localeCompare(b.last_done || ''));
    return items;
}

// "12 days ago", "Today" or "Never"
function sinceText(task, today) {
    const since = el('span', 'since');
    const days = task.last_done ? Math.max(0, daysBetween(parseLocalDate(task.last_done), today)) : null;
    since.appendChild(el('b', '', days === null ? 'Never' : days === 0 ? 'Today' : String(days)));
    if (days) since.appendChild(el('span', 'label', days === 1 ? 'day ago' : 'days ago'));
    return since;
}

// kind: 'task' or 'person'
function renderSinceList(kind, today) {
    const wording = SINCE_LISTS[kind];
    const items = itemsOfKind(kind);
    document.getElementById(wording.count).textContent = items.length || '';
    if (state.editing === wording.section) {
        renderEditList(wording.section);
        return;
    }
    const list = document.getElementById(wording.list);
    list.innerHTML = '';
    if (items.length === 0) list.appendChild(el('li', 'empty', wording.empty));

    items.forEach(task => {
        const li = el('li', 'task');
        const name = el('span', 'name', task.name);
        name.title = task.name;
        // Once it's done today the button takes it back instead
        const doneToday = task.last_done === localDateString(today);
        const button = doneToday
            ? textButton('Undo', 'box-button', () => undoTaskToday(task.id))
            : textButton(wording.short, 'box-button', () => markTaskDone(task.id));
        button.setAttribute('aria-label', `${task.name}: ${doneToday ? 'undo' : wording.done}`);
        button.setAttribute('data-tip', doneToday ? 'Take today back' : wording.done);
        li.append(name, sinceText(task, today), button);
        list.appendChild(li);
    });
}

// The people and tasks panels (each list's More link): names, deleting and the log
function renderSincePanel(kind) {
    const wording = SINCE_LISTS[kind];
    const items = itemsOfKind(kind);
    const list = document.getElementById(wording.edit);
    list.innerHTML = '';
    if (items.length === 0) list.appendChild(el('li', 'empty', wording.empty));
    items.forEach(task => {
        const li = document.createElement('li');
        const name = el('div', 'name');
        const nameText = el('span', 'name-text', task.name);
        name.appendChild(nameText);
        li.append(name, rowActions(nameText, task.name,
            (newName) => renameTask(task.id, newName), () => deleteTask(task.id)));
        list.appendChild(li);
    });
    renderLogs(kind, startOfToday());
}

// ---------- To try ----------

async function fetchTries() {
    const tries = await api('GET', '/tries');
    if (tries) {
        state.tries = tries;
        render();
    }
}

async function addTry(title) {
    // The kind is chosen in the panel, so it only applies to things added there
    const kind = openPanelName() === 'try' ? state.tryKind : null;
    if (await api('POST', '/tries', { title, kind, created: localDateString(new Date()) })) fetchTries();
}

async function updateTry(id, changes) {
    await api('PATCH', `/tries/${id}`, changes);
    fetchTries();
}

async function deleteTry(id) {
    await api('DELETE', `/tries/${id}`);
    fetchTries();
}

function tryKindLabel(value) {
    const kind = TRY_KINDS.find(k => k.value === value);
    return kind ? kind.label : null;
}

// A row of underlined text choices. options: [{ value, label }]; onPick gets the value pressed.
function fillChoices(container, options, current, role, onPick) {
    container.innerHTML = '';
    options.forEach(({ value, label }) => {
        const button = el('button', '', label);
        button.type = 'button';
        if (role === 'radio') button.setAttribute('role', 'radio');
        button.setAttribute(role === 'radio' ? 'aria-checked' : 'aria-pressed', String(current === value));
        button.addEventListener('click', () => onPick(value));
        container.appendChild(button);
    });
}

// "Place · added Sat 3 Oct", plus the link if it has one
function tryCaption(item, text) {
    const caption = el('p', 'label');
    if (item.done && item.rating) caption.appendChild(ratingMark(item.rating));
    caption.appendChild(el('span', '', [tryKindLabel(item.kind), text].filter(Boolean).join(' · ')));
    if (item.link) {
        const link = el('a', '', 'Link →');
        link.href = item.link;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        caption.appendChild(link);
    }
    return caption;
}

function tryEditActions(item, nameElement) {
    const fragment = document.createDocumentFragment();
    fragment.appendChild(rowActions(nameElement, item.title,
        (title) => updateTry(item.id, { title }), () => deleteTry(item.id)));
    const kindRow = el('div', 'actions area-row');
    kindRow.appendChild(el('span', 'label', 'Kind'));
    const choices = el('div', 'sorts');
    choices.setAttribute('role', 'radiogroup');
    choices.setAttribute('aria-label', `Kind of ${item.title}`);
    // Pressing the chosen kind again clears it
    fillChoices(choices, TRY_KINDS, item.kind, 'radio', (kind) => updateTry(item.id, { kind: item.kind === kind ? null : kind }));
    kindRow.appendChild(choices);
    fragment.appendChild(kindRow);
    return fragment;
}

// On the sheet: what is waiting, newest first, each with its Done button
function openTries() {
    return state.tries.filter(item => !item.done).sort((a, b) => b.id - a.id);
}

function renderTryList() {
    const open = openTries();
    document.getElementById('try-count').textContent = open.length || '';
    if (state.editing === 'try') {
        renderEditList('try');
        return;
    }
    const list = document.getElementById('try-list');
    list.innerHTML = '';
    if (open.length === 0) list.appendChild(el('li', 'empty', 'Nothing waiting. Press the pencil to add something.'));
    open.forEach(item => {
        const li = el('li', 'task');
        const name = el('span', 'name', item.title);
        name.title = item.title;
        li.append(name, el('span', 'label', tryKindLabel(item.kind) || ''), doneButton(item));
        list.appendChild(li);
    });
}

// Marking it done opens its rating and note straight away
function doneButton(item) {
    const button = textButton('Done', 'box-button', () => {
        state.openTry = item.id;
        updateTry(item.id, { done: localDateString(new Date()) });
        openPanel('try');
    });
    button.setAttribute('aria-label', `${item.title}: done`);
    return button;
}

function renderTry() {
    const shown = state.tries.filter(item => state.tryFilter === 'all' || item.kind === state.tryFilter);
    // Newest additions first; most recently done first
    const open = shown.filter(item => !item.done).sort((a, b) => b.id - a.id);
    const done = shown.filter(item => item.done).sort((a, b) => b.done.localeCompare(a.done) || b.id - a.id);

    const waiting = state.tries.filter(item => !item.done).length;
    document.getElementById('try-tally').textContent = `${waiting} to try`;

    fillChoices(document.getElementById('try-kind'), TRY_KINDS, state.tryKind, 'radio', (kind) => {
        state.tryKind = state.tryKind === kind ? null : kind;
        saveSetting('tryKind', state.tryKind);
        renderTry();
    });
    fillChoices(document.getElementById('try-filter'),
        [{ value: 'all', label: 'All' }, ...TRY_KINDS.map(k => ({ value: k.value, label: k.plural }))],
        state.tryFilter, 'toggle', (filter) => {
            state.tryFilter = filter;
            saveSetting('tryFilter', filter);
            renderTry();
        });

    const openList = document.getElementById('try-edit');
    openList.innerHTML = '';
    if (open.length === 0) {
        openList.appendChild(el('li', 'empty', state.tryFilter === 'all'
            ? 'Nothing waiting. Add something you would like to try.' : 'Nothing of this kind waiting.'));
    }
    open.forEach(item => {
        const li = document.createElement('li');
        const row = el('div', 'try');
        const body = document.createElement('div');
        const name = el('div', 'name', item.title);
        body.appendChild(name);
        body.appendChild(tryCaption(item, item.created ? `Added ${shortDate(parseLocalDate(item.created))}` : ''));
        row.appendChild(body);
        row.appendChild(doneButton(item));
        li.appendChild(row);
        li.appendChild(tryEditActions(item, name));
        openList.appendChild(li);
    });

    const thisMonth = localDateString(new Date()).slice(0, 7);
    const allDone = state.tries.filter(item => item.done);
    document.getElementById('tried-count').textContent =
        `${allDone.length} done · ${allDone.filter(item => item.done.startsWith(thisMonth)).length} this month`;

    const doneList = document.getElementById('tried-list');
    doneList.innerHTML = '';
    if (done.length === 0) {
        doneList.appendChild(el('li', 'empty', state.tryFilter === 'all' ? 'Nothing done yet.' : 'Nothing of this kind done yet.'));
    }
    done.forEach(item => {
        const li = document.createElement('li');
        const editing = state.openTry === item.id;
        const row = el('div', 'try done');
        const body = document.createElement('div');
        const name = el('div', 'name', item.title);
        body.appendChild(name);
        const rated = item.rating ? ` · ${ratingLabel(item.rating)}` : '';
        body.appendChild(tryCaption(item, `Done ${shortDate(parseLocalDate(item.done))}${rated}`));
        if (item.note && !editing) body.appendChild(el('p', 'said', item.note));
        row.appendChild(body);
        row.appendChild(textButton(editing ? 'Close' : (item.rating || item.note ? 'Change' : 'Rate it'), 'box-button', () => {
            state.openTry = editing ? null : item.id;
            renderTry();
        }));
        li.appendChild(row);

        if (editing) {
            const editor = el('div', 'try-editor');
            const rating = el('div', 'rating');
            rating.setAttribute('role', 'radiogroup');
            rating.setAttribute('aria-label', `How ${item.title} went`);
            fillRating(rating, item.rating, (value) => updateTry(item.id, { rating: value }));
            editor.appendChild(rating);

            const note = el('textarea', 'rename');
            note.rows = 1;
            note.value = item.note;
            note.maxLength = 5000;
            note.placeholder = 'How was it?';
            note.setAttribute('aria-label', `Note about ${item.title}`);
            // The box grows with its text, and saves on leaving it
            const fit = () => {
                note.style.height = 'auto';
                note.style.height = `${note.scrollHeight}px`;
            };
            note.addEventListener('input', fit);
            note.addEventListener('change', () => updateTry(item.id, { note: note.value }));
            editor.appendChild(note);
            requestAnimationFrame(fit);

            const more = el('div', 'choice-row');
            more.appendChild(textButton('Not done after all', 'box-button', () => {
                state.openTry = null;
                updateTry(item.id, { done: null });
            }));
            editor.appendChild(more);
            li.appendChild(editor);
        }
        li.appendChild(tryEditActions(item, name));
        doneList.appendChild(li);
    });
}

// ---------- Record ----------

function renderFigures(summary) {
    const figures = document.getElementById('figures');
    figures.innerHTML = '';
    const add = (label, value, note) => {
        const figure = el('div', 'figure');
        figure.appendChild(el('p', 'label', label));
        figure.appendChild(el('div', 'value', value));
        figure.appendChild(el('div', 'note', note));
        figures.appendChild(figure);
    };

    const best = summary.weekdays.filter(w => w.rate !== null).sort((a, b) => b.rate - a.rate)[0];
    add('Completion', formatPercent(summary.rate),
        summary.change === null ? 'nothing earlier to compare' : formatChange(summary.change));
    add('Check-offs', String(summary.done), `of ${summary.active} possible`);
    add('Perfect days', String(summary.perfectDays), `of ${pluralDays(summary.countedDays)}`);
    add('Best weekday', best && best.done > 0 ? best.name : '—',
        best && best.done > 0 ? `${formatPercent(best.rate)} done` : 'no check-offs yet');
}

function renderChart(summary) {
    const container = document.getElementById('chart');
    container.innerHTML = '';
    const width = Math.max(280, container.clientWidth);
    const left = 34;
    // Group into weeks when there are too many days, or the screen is too narrow, for a readable bar per day
    const weekly = summary.daily.length > MAX_DAILY_BARS || (width - left) / summary.daily.length < MIN_BAR_SLOT;
    const points = weekly ? weeklySeries(summary.daily) : summary.daily;
    const top = 6;
    const plotHeight = 150;
    const height = top + plotHeight + 30;
    const plotWidth = width - left;
    const slot = plotWidth / points.length;
    const barWidth = Math.max(1, Math.min(slot - 2, 30));

    const chart = svg('svg', { viewBox: `0 0 ${width} ${height}`, height, role: 'img',
        'aria-label': `Share of habits done per ${weekly ? 'week' : 'day'}, ${PERIOD_TITLES[state.period].toLowerCase()}` });

    for (const percent of [0, 50, 100]) {
        const y = top + plotHeight - (percent / 100) * plotHeight;
        chart.appendChild(svg('line', { class: 'grid', x1: left, x2: width, y1: y, y2: y }));
        const label = svg('text', { x: 0, y: y + 3 });
        label.textContent = `${percent}%`;
        chart.appendChild(label);
    }

    // Label every bar when there is room, otherwise four or five evenly spaced ones
    const labelEvery = points.length <= 14 && slot >= 30 ? 1 : Math.ceil(points.length / (width < 420 ? 4 : 5));
    points.forEach((point, i) => {
        const x = left + i * slot;
        const rate = point.active ? point.done / point.active : null;
        if (rate) {
            const barHeight = Math.max(2, rate * plotHeight);
            chart.appendChild(svg('rect', { class: 'bar', x: x + (slot - barWidth) / 2, y: top + plotHeight - barHeight,
                width: barWidth, height: barHeight }));
        }

        if ((points.length - 1 - i) % labelEvery === 0) {
            const label = svg('text', { x: x + slot / 2, y: top + plotHeight + 16, 'text-anchor': 'middle' });
            label.textContent = labelEvery === 1 && !weekly
                ? `${WEEKDAYS[weekdayIndex(point.date)].slice(0, 2)} ${point.date.getDate()}`
                : `${point.date.getDate()} ${point.date.toLocaleDateString('en-US', { month: 'short' })}`;
            // Keep the last label inside the plot
            if (x + slot / 2 > width - 24) {
                label.setAttribute('text-anchor', 'end');
                label.setAttribute('x', width);
            }
            chart.appendChild(label);
        }

        const when = weekly ? `${shortDate(point.date)} – ${shortDate(point.end)}` : shortDate(point.date);
        const what = point.active ? `${point.done} of ${point.active} (${formatPercent(rate)})` : 'no habits yet';
        chart.appendChild(svg('rect', { class: 'hit', x, y: top, width: slot, height: plotHeight, 'data-tip': `${when} · ${what}` }));
    });

    container.appendChild(chart);
}

function renderWeekdays(summary) {
    const container = document.getElementById('weekdays');
    container.innerHTML = '';
    for (const weekday of summary.weekdays) {
        const row = el('div', 'weekday');
        row.appendChild(el('span', 'label', weekday.name));
        const track = el('div', 'track');
        const fill = document.createElement('div');
        fill.style.width = `${(weekday.rate || 0) * 100}%`;
        track.appendChild(fill);
        row.appendChild(track);
        row.appendChild(el('span', 'pct', formatPercent(weekday.rate)));
        row.setAttribute('data-tip', weekday.active ? `${weekday.name} · ${weekday.done} of ${weekday.active}` : `${weekday.name} · no data`);
        container.appendChild(row);
    }
}

// One square per day. Short periods are a single strip; longer ones stack weeks as columns.
// describe(date, dateString) returns null to leave a day blank, or { tip, on } for a habit square,
// or { tip, level } for a rating, drawn as a coloured bar filling a third, two thirds or all of the square.
function renderCalendar(range, today, width, describe) {
    const todayString = localDateString(today);
    const cell = (date, x, y, size) => {
        const dateString = localDateString(date);
        const day = date <= today ? describe(date, dateString) : null;
        const group = [];
        if (day) {
            group.push(svg('rect', { class: 'cell' + (day.on ? ' on' : ''), x, y, width: size, height: size, 'data-tip': day.tip }));
            if (day.level) {
                const height = Math.max(2, Math.round(size * day.level / 3));
                group.push(svg('rect', { class: `fill-${day.level}`, x, y: y + size - height, width: size, height, 'pointer-events': 'none' }));
            }
        }
        if (dateString === todayString) {
            group.push(svg('rect', { class: 'cell-today', x, y: y + size + 2, width: size, height: 2 }));
        }
        return group;
    };

    if (range.days <= 31) {
        const size = Math.max(6, Math.min(22, Math.floor((width - (range.days - 1) * 2) / range.days)));
        const labelled = range.days <= 14;
        const chart = svg('svg', { width: range.days * (size + 2), height: size + (labelled ? 20 : 6) });
        for (let i = 0; i < range.days; i++) {
            const date = addDays(range.from, i);
            cell(date, i * (size + 2), 0, size).forEach(node => chart.appendChild(node));
            if (labelled) {
                const label = svg('text', { x: i * (size + 2) + size / 2, y: size + 16, 'text-anchor': 'middle' });
                label.textContent = date.getDate();
                chart.appendChild(label);
            }
        }
        return chart;
    }

    const earliest = addDays(today, -(MAX_CALENDAR_WEEKS * 7 - 1));
    const from = range.from > earliest ? range.from : earliest;
    const gridStart = addDays(from, -weekdayIndex(from));
    const weeks = Math.floor(daysBetween(gridStart, today) / 7) + 1;
    const left = 16;
    const top = 14;
    // On a narrow screen a year doesn't fit; the squares stay readable and the strip scrolls sideways
    const size = Math.max(9, Math.min(15, Math.floor((width - left) / weeks) - 2));
    const chart = svg('svg', { width: left + weeks * (size + 2) + 14, height: top + 7 * (size + 2) + 4 });

    ['M', '', 'W', '', 'F', '', ''].forEach((letter, row) => {
        if (!letter) return;
        const label = svg('text', { x: 0, y: top + row * (size + 2) + size - 1 });
        label.textContent = letter;
        chart.appendChild(label);
    });

    let lastLabelWeek = -4;
    for (let week = 0; week < weeks; week++) {
        for (let row = 0; row < 7; row++) {
            const date = addDays(gridStart, week * 7 + row);
            if (date < from || date > today) continue;
            cell(date, left + week * (size + 2), top + row * (size + 2), size).forEach(node => chart.appendChild(node));
            // Name each month above the week it starts in, unless that would crowd the previous name
            if (date.getDate() === 1 && week - lastLabelWeek >= 3) {
                const label = svg('text', { x: left + week * (size + 2), y: 9 });
                label.textContent = date.toLocaleDateString('en-US', { month: 'short' });
                chart.appendChild(label);
                lastLabelWeek = week;
            }
        }
    }
    return chart;
}

function renderEntries(summary, today) {
    const container = document.getElementById('entries');
    container.innerHTML = '';
    if (summary.entries.length === 0) {
        container.appendChild(el('p', 'empty', 'No habits yet.'));
        return;
    }
    const width = container.clientWidth || 700;

    for (const entry of sortEntries(summary.entries, state.sort)) {
        const block = el('article', 'entry');
        block.dataset.habit = entry.habit.name;

        const head = el('div', 'entry-head');
        head.appendChild(el('span', 'name', entry.habit.name));
        const rate = el('span', 'rate', formatPercent(entry.rate));
        if (entry.change !== null) rate.appendChild(el('small', '', formatChange(entry.change)));
        head.appendChild(rate);

        const track = el('div', 'track');
        const fill = document.createElement('div');
        fill.style.width = `${(entry.rate || 0) * 100}%`;
        track.appendChild(fill);

        const caption = entry.active
            ? `${entry.done} of ${pluralDays(entry.active)} · Streak ${entry.streak} · Best ${entry.best}`
            : 'Not started in this period';

        const done = new Set(entry.habit.done);
        const start = habitStart(entry.habit, today);
        const calendar = el('div', 'calendar');
        calendar.appendChild(renderCalendar(summary.range, today, width, (date, dateString) => date < start ? null : {
            on: done.has(dateString),
            tip: `${shortDate(date)} · ${done.has(dateString) ? 'done' : 'missed'}`,
        }));

        block.appendChild(head);
        block.appendChild(track);
        block.appendChild(el('p', 'label', caption));
        block.appendChild(calendar);
        container.appendChild(block);
        // Start scrolled to the most recent days
        calendar.scrollLeft = calendar.scrollWidth;
    }
}

function ratingLabel(value) {
    const rating = RATINGS.find(r => r.value === value);
    return rating ? rating.label : 'Not rated';
}

function renderRatingCalendar(summary, today) {
    const calendar = document.getElementById('rating-calendar');
    calendar.innerHTML = '';
    calendar.appendChild(renderCalendar(summary.range, today, calendar.clientWidth || 700, (date, dateString) => {
        const rating = state.days[dateString] ? state.days[dateString].rating : null;
        return { level: rating, tip: `${shortDate(date)} · ${ratingLabel(rating).toLowerCase()}` };
    }));
    calendar.scrollLeft = calendar.scrollWidth;
}

// Days in the period with a note, newest first
function writtenDays(summary) {
    const from = localDateString(summary.range.from);
    const to = localDateString(summary.range.to);
    return Object.keys(state.days).filter(d => d >= from && d <= to && state.days[d].note).sort().reverse();
}

function noteWhen(dateString) {
    const entry = state.days[dateString];
    const when = el('div', 'when');
    if (entry.rating) when.appendChild(ratingMark(entry.rating));
    when.appendChild(el('span', 'label', `${shortDate(parseLocalDate(dateString))} · ${ratingLabel(entry.rating)}`));
    return when;
}

// On the sheet: the latest few notes, a line each
function renderRecentNotes(summary) {
    const container = document.getElementById('recent-notes');
    container.innerHTML = '';
    const written = writtenDays(summary);
    if (written.length === 0) container.appendChild(el('p', 'empty', 'Nothing written in this period.'));
    written.slice(0, 3).forEach(dateString => {
        const row = el('div', 'note');
        row.append(noteWhen(dateString), el('div', 'text', state.days[dateString].note));
        container.appendChild(row);
    });
}

function renderNotes(summary) {
    const notes = document.getElementById('notes');
    notes.innerHTML = '';
    const written = writtenDays(summary);
    written.slice(0, MAX_NOTES_SHOWN).forEach(dateString => {
        const row = el('div', 'note');
        const when = noteWhen(dateString);
        when.appendChild(textButton('Change', 'box-button', () => {
            closePanels();
            showDay(parseLocalDate(dateString));
        }));
        row.append(when, el('div', 'text', state.days[dateString].note));
        notes.appendChild(row);
    });
    if (written.length === 0) {
        notes.appendChild(el('p', 'empty', 'Nothing written in this period.'));
    } else if (written.length > MAX_NOTES_SHOWN) {
        notes.appendChild(el('p', 'label more', `Showing the latest ${MAX_NOTES_SHOWN} of ${written.length} notes. Choose a shorter period to narrow them down.`));
    }
}

// How each area did over the period, and a sentence on what is being neglected
function renderAreas(summary) {
    const container = document.getElementById('areas');
    container.innerHTML = '';
    const groups = [...AREAS, { value: null, label: 'No area' }].map(area => {
        const entries = summary.entries.filter(entry => (entry.habit.area || null) === area.value);
        const active = entries.reduce((sum, entry) => sum + entry.active, 0);
        const done = entries.reduce((sum, entry) => sum + entry.done, 0);
        return { ...area, habits: entries.length, active, done, rate: active ? done / active : null };
    });

    groups.forEach(group => {
        // "No area" only appears when something is in it
        if (group.value === null && group.habits === 0) return;
        const row = el('div', 'weekday');
        row.dataset.area = group.value || 'none';
        row.appendChild(el('span', 'label', group.label));
        const track = el('div', 'track');
        const fill = document.createElement('div');
        fill.style.width = `${(group.rate || 0) * 100}%`;
        track.appendChild(fill);
        row.appendChild(track);
        row.appendChild(el('span', 'pct', formatPercent(group.rate)));
        const count = `${group.habits} ${group.habits === 1 ? 'habit' : 'habits'}`;
        row.setAttribute('data-tip', group.habits ? `${group.label} · ${group.done} of ${group.active} · ${count}` : `${group.label} · no habits`);
        container.appendChild(row);
    });

    const named = groups.filter(group => group.value !== null);
    const empty = named.filter(group => group.habits === 0).map(group => group.label);
    const rated = named.filter(group => group.rate !== null).sort((a, b) => a.rate - b.rate);
    const sentences = [];
    if (empty.length === named.length) {
        sentences.push('No habit has an area yet. Press the pencil beside Habits, then More, to give each one an area.');
    } else {
        if (empty.length) {
            const list = empty.length === 1 ? empty[0] : `${empty.slice(0, -1).join(', ')} or ${empty[empty.length - 1]}`;
            sentences.push(`Nothing is tracked for ${list}.`);
        }
        if (rated.length > 1 && rated[0].rate < rated[rated.length - 1].rate) {
            sentences.push(`${rated[0].label} is getting the least attention.`);
        }
    }
    document.getElementById('area-note').textContent = sentences.join(' ');
}

// New things done within the period, newest first
function renderNewThings(summary) {
    const fromString = localDateString(summary.range.from);
    const lastString = localDateString(summary.range.to);
    const tried = state.tries.filter(item => item.done && item.done >= fromString && item.done <= lastString)
        .sort((a, b) => b.done.localeCompare(a.done) || b.id - a.id);
    document.getElementById('new-things-count').textContent = `${tried.length} tried`;

    const container = document.getElementById('new-things');
    container.innerHTML = '';
    if (tried.length === 0) {
        container.appendChild(el('p', 'empty', 'Nothing new tried in this period.'));
        return;
    }
    for (const item of tried) {
        const row = el('div', 'log');
        row.appendChild(el('span', 'name', item.title));
        row.appendChild(el('span', 'label', [tryKindLabel(item.kind), shortDate(parseLocalDate(item.done))].filter(Boolean).join(' · ')));
        const detail = el('span', 'detail');
        if (item.rating) {
            detail.appendChild(ratingMark(item.rating));
            detail.appendChild(document.createTextNode(` ${ratingLabel(item.rating)}${item.note ? ' · ' : ''}`));
        }
        detail.appendChild(document.createTextNode(item.note));
        if (item.rating || item.note) row.appendChild(detail);
        container.appendChild(row);
    }
}

// kind: 'task' or 'person'
function renderLogs(kind, today) {
    const wording = SINCE_LISTS[kind];
    const items = itemsOfKind(kind);
    const container = document.getElementById(wording.logs);
    container.innerHTML = '';
    if (items.length === 0) {
        container.appendChild(el('p', 'empty', wording.empty));
        return;
    }
    for (const task of items) {
        const row = el('div', 'log');
        row.appendChild(el('span', 'name', task.name));
        row.appendChild(el('span', 'label', `${wording.times} ${task.log.length} ${task.log.length === 1 ? 'time' : 'times'}`));

        const interval = averageInterval(task.log);
        const parts = [];
        if (task.last_done) {
            const days = Math.max(0, daysBetween(parseLocalDate(task.last_done), today));
            parts.push(`Last on ${shortDate(parseLocalDate(task.last_done))}${days ? `, ${pluralDays(days)} ago` : ', today'}`);
        } else {
            parts.push(wording.never);
        }
        if (interval !== null) parts.push(`about every ${pluralDays(Math.round(interval))}`);
        row.appendChild(el('span', 'detail', parts.join(' · ')));
        container.appendChild(row);
    }
}

// The one line under the day; the rest of the record is in the Full record panel
function renderRecord() {
    const { summary } = shown;
    document.getElementById('record-title').textContent = PERIOD_TITLES[state.period];
    document.getElementById('record-rate').textContent = formatPercent(summary.rate);
    document.getElementById('record').setAttribute('data-tip', summary.range.days === 1
        ? longDate(summary.range.to)
        : `${longDate(summary.range.from)} to ${longDate(summary.range.to)}`);
    document.querySelectorAll('#periods button').forEach(button =>
        button.setAttribute('aria-pressed', String(button.dataset.period === state.period)));
}

// ---------- panels ----------
// Editing and the longer records open in a <dialog> beside the sheet.

const PANELS = {
    habits: () => renderHabitPanel(),
    people: () => renderSincePanel('person'),
    tasks: () => renderSincePanel('task'),
    try: () => renderTry(),
    notes: () => renderNotes(shown.summary),
    record: () => {
        renderFigures(shown.summary);
        renderWeekdays(shown.summary);
        renderAreas(shown.summary);
        renderRecentNotes(shown.summary);
        renderRatingCalendar(shown.summary, shown.today);
        renderChart(shown.summary);
        renderEntries(shown.summary, shown.today);
        renderNewThings(shown.summary);
    },
};

function openPanelName() {
    const open = document.querySelector('dialog[open]');
    return open ? open.id.replace('panel-', '') : null;
}

function renderPanel() {
    const name = openPanelName();
    if (!name) return;
    document.querySelectorAll('.period-label').forEach(label => { label.textContent = PERIOD_TITLES[state.period]; });
    PANELS[name]();
}

// Errors and hover details have to be inside an open dialog to be seen above it
function openPanel(name) {
    closePanels();
    const panel = document.getElementById(`panel-${name}`);
    panel.showModal();
    panel.querySelector('.panel-head').after(document.getElementById('error'));
    panel.appendChild(document.getElementById('tip'));
    renderPanel();
    panel.scrollTop = 0;
}

function closePanels() {
    document.querySelectorAll('dialog[open]').forEach(panel => panel.close());
}

document.querySelectorAll('dialog.panel').forEach(panel => {
    panel.querySelector('.panel-close').addEventListener('click', () => panel.close());
    // A press outside the panel lands on the dialog itself
    panel.addEventListener('click', (e) => { if (e.target === panel) panel.close(); });
    panel.addEventListener('close', () => {
        if (openPanelName()) return;
        document.querySelector('.dayhead').after(document.getElementById('error'));
        document.body.appendChild(document.getElementById('tip'));
        document.getElementById('tip').hidden = true;
        state.openTry = null;
        showError('');
        fitSheet();
    });
});

document.querySelectorAll('[data-open]').forEach(button =>
    button.addEventListener('click', () => openPanel(button.dataset.open)));

// ---------- page ----------

function render() {
    renderEditTools();
    renderToday();
    renderTryList();
    renderRecord();
    renderPanel();
    fitSheet();
}

// ---------- the layout ----------
// From 760px wide the page fills the window and never scrolls: the habits and each list scroll inside
// their own box instead, and a box that has more below it fades out at the bottom. Below 760px it is
// one column that scrolls.

const oneScreen = window.matchMedia('(min-width: 760px)');

function markOverflow() {
    document.querySelectorAll('.scroll').forEach(list => {
        list.classList.toggle('more-below', list.scrollHeight - list.scrollTop - list.clientHeight > 2);
    });
}
document.querySelectorAll('.scroll').forEach(list => list.addEventListener('scroll', markOverflow, { passive: true }));

// The lists share the side column. A list that fits keeps its full height; only the longest ones give
// way and scroll, so a long People list never cuts a row off a short one.
function fitLists() {
    const column = document.querySelector('.side-col');
    const bands = [...column.children];
    bands.forEach(band => { band.style.flex = ''; });
    if (!oneScreen.matches) return;
    const gap = parseFloat(getComputedStyle(column).rowGap) || 0;
    const needs = bands.map(band => {
        const list = band.querySelector('.scroll');
        return band.offsetHeight - list.clientHeight + list.scrollHeight;
    });
    let room = column.clientHeight - gap * (bands.length - 1);
    let left = bands.length;
    const sizes = [];
    [...needs.keys()].sort((a, b) => needs[a] - needs[b]).forEach(i => {
        sizes[i] = Math.min(needs[i], room / left);
        room -= sizes[i];
        left--;
    });
    bands.forEach((band, i) => { band.style.flex = `${i === bands.length - 1 ? 1 : 0} 0 ${Math.floor(sizes[i])}px`; });
}

function fitSheet() {
    fitNote();
    fitLists();
    markOverflow();
}

// ---------- editing a list in place ----------
// The pencil beside a heading turns that list into text boxes: type to rename, × deletes (pressed twice),
// ↑ ↓ reorder habits, + adds. The ✓ finishes. "More" opens the list's panel for its history and details.

const EDIT_SECTIONS = {
    habits: { list: 'habit-list', noun: 'habit', panel: 'habits',
        items: () => state.habits, add: addHabit, rename: renameHabit, remove: deleteHabit, move: moveHabit },
    people: { list: 'people-list', noun: 'person', panel: 'people',
        items: () => itemsOfKind('person'), add: (name) => addTask(name, 'person'), rename: renameTask, remove: deleteTask },
    tasks: { list: 'task-list', noun: 'task', panel: 'tasks',
        items: () => itemsOfKind('task'), add: (name) => addTask(name, 'task'), rename: renameTask, remove: deleteTask },
    try: { list: 'try-list', noun: 'thing to try', panel: 'try',
        items: () => openTries().map(item => ({ id: item.id, name: item.title })), add: addTry,
        rename: (id, title) => updateTry(id, { title }), remove: deleteTry },
};

const ICONS = {
    pen: 'M1.5 10.5 L2.2 7.8 L8.6 1.4 L10.6 3.4 L4.2 9.8 Z',
    check: 'M2 6.5 L5 9.2 L10.2 3',
    plus: 'M6 1.5 V10.5 M1.5 6 H10.5',
    up: 'M6 10.5 V1.5 M2.5 5 L6 1.5 L9.5 5',
    down: 'M6 1.5 V10.5 M2.5 7 L6 10.5 L9.5 7',
    cross: 'M2.5 2.5 L9.5 9.5 M9.5 2.5 L2.5 9.5',
};

function iconButton(icon, label, className, onClick) {
    const button = textButton('', `icon-button ${className}`.trim(), onClick);
    button.setAttribute('aria-label', label);
    button.setAttribute('data-tip', label);
    const image = svg('svg', { viewBox: '0 0 12 12', 'aria-hidden': 'true' });
    image.appendChild(svg('path', { d: ICONS[icon] }));
    button.appendChild(image);
    return button;
}

// × asks for a second press within four seconds before it deletes
function deleteButton(name, onDelete) {
    let timer = null;
    const button = iconButton('cross', `Delete ${name}`, 'delete', () => {
        if (button.classList.contains('armed')) {
            clearTimeout(timer);
            onDelete();
            return;
        }
        button.classList.add('armed');
        button.setAttribute('aria-label', `Press again to delete ${name}`);
        button.setAttribute('data-tip', 'Press again to delete');
        timer = setTimeout(() => {
            button.classList.remove('armed');
            button.setAttribute('aria-label', `Delete ${name}`);
            button.setAttribute('data-tip', `Delete ${name}`);
        }, 4000);
    });
    button.appendChild(el('span', 'armed-text', 'Delete'));
    return button;
}

function renderEditTools() {
    document.querySelectorAll('[data-edit]').forEach(section => {
        const name = section.dataset.edit;
        const editing = state.editing === name;
        const title = section.querySelector('h2').textContent;
        section.classList.toggle('editing', editing);
        const tools = section.querySelector('.edit-tools');
        tools.innerHTML = '';
        if (!editing) {
            tools.appendChild(iconButton('pen', `Edit ${title}`, 'pen-button', () => setEditing(name)));
            return;
        }
        tools.appendChild(iconButton('check', 'Done editing', 'pen-button on', () => setEditing(null)));
        tools.appendChild(iconButton('plus', `Add a ${EDIT_SECTIONS[name].noun}`, 'pen-button on', () => startAdding(name)));
        const more = textButton('More', 'text-button link', () => openPanel(EDIT_SECTIONS[name].panel));
        more.setAttribute('aria-haspopup', 'dialog');
        more.setAttribute('data-tip', `History and details for ${title}`);
        tools.appendChild(more);
    });
}

function setEditing(name) {
    // Leaving a box saves what was typed in it
    if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
    state.editing = name;
    render();
}

let rebuilding = false;   // a list being redrawn; its boxes losing focus is not someone leaving them

function renderEditList(name) {
    const config = EDIT_SECTIONS[name];
    const list = document.getElementById(config.list);
    // A save elsewhere redraws the list: keep the box being typed in, and a half-typed new one
    const active = list.contains(document.activeElement) ? document.activeElement : null;
    const keep = active && active.dataset.id ? { id: active.dataset.id, value: active.value, at: active.selectionStart } : null;
    const adding = list.querySelector('.adding input');
    const addingValue = adding ? adding.value : null;
    const addingFocused = adding && adding === active;

    rebuilding = true;
    list.innerHTML = '';
    rebuilding = false;
    const items = config.items();
    if (items.length === 0 && addingValue === null) list.appendChild(el('li', 'empty', 'Nothing here yet. Press + to add one.'));
    items.forEach((item, i) => {
        const li = el('li', 'edit-row');
        if (config.move) {
            const up = iconButton('up', `Move ${item.name} up`, '', () => config.move(item.id, -1));
            const down = iconButton('down', `Move ${item.name} down`, '', () => config.move(item.id, 1));
            up.disabled = i === 0;
            down.disabled = i === items.length - 1;
            li.append(up, down);
        }
        const input = el('input', 'rename');
        input.type = 'text';
        input.value = item.name;
        input.dataset.id = String(item.id);
        input.setAttribute('aria-label', `Rename ${item.name}`);
        input.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                input.blur();
            }
            if (e.key === 'Escape') {
                input.value = item.name;
                input.blur();
            }
        });
        input.addEventListener('change', () => {
            if (rebuilding) return;
            const value = input.value.trim();
            if (value && value !== item.name) config.rename(item.id, value);
            else input.value = item.name;
        });
        li.append(input, deleteButton(item.name, () => config.remove(item.id)));
        list.appendChild(li);
    });
    if (addingValue !== null) startAdding(name, addingValue, addingFocused);
    if (keep) {
        const box = list.querySelector(`input[data-id="${keep.id}"]`);
        if (box) {
            box.value = keep.value;
            box.focus();
            box.setSelectionRange(keep.at, keep.at);
        }
    }
    fitSheet();
}

// A blank row at the bottom of the list. Enter adds it and leaves a fresh blank row for the next one;
// leaving the box adds what is in it, or takes the empty row away.
function startAdding(name, value = '', focus = true) {
    const config = EDIT_SECTIONS[name];
    const list = document.getElementById(config.list);
    let li = list.querySelector('.adding');
    if (!li) {
        const empty = list.querySelector('.empty');
        if (empty) empty.remove();
        li = el('li', 'edit-row adding');
        const input = el('input', 'rename');
        input.type = 'text';
        input.setAttribute('aria-label', `New ${config.noun}`);
        input.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                const text = input.value.trim();
                if (!text) return;
                input.value = '';
                config.add(text);
            }
            if (e.key === 'Escape') {
                input.value = '';
                input.blur();
            }
        });
        input.addEventListener('blur', () => {
            if (rebuilding || !li.isConnected) return;
            const text = input.value.trim();
            li.remove();
            if (text) config.add(text);
            fitSheet();
        });
        li.appendChild(input);
        list.appendChild(li);
    }
    const input = li.querySelector('input');
    if (value) input.value = value;
    if (focus) {
        input.focus();
        li.scrollIntoView({ block: 'nearest' });
    }
    fitSheet();
}

document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && state.editing && !document.querySelector('dialog[open]')
        && !/^(INPUT|TEXTAREA)$/.test(e.target.tagName)) setEditing(null);
});

// The add boxes in the panels
const ADDERS = {
    habit: addHabit,
    task: (name) => addTask(name, 'task'),
    person: (name) => addTask(name, 'person'),
    try: addTry,
};
document.querySelectorAll('[data-add]').forEach(form => form.addEventListener('submit', (e) => {
    e.preventDefault();
    const input = form.querySelector('input');
    const text = input.value.trim();
    if (!text) return;
    input.value = '';
    ADDERS[form.dataset.add](text);
}));

document.getElementById('day-prev').addEventListener('click', () => showDay(addDays(state.day, -1)));
document.getElementById('day-next').addEventListener('click', () => {
    if (state.day < startOfToday()) showDay(addDays(state.day, 1));
});
document.getElementById('day-today').addEventListener('click', () => showDay(startOfToday()));

document.getElementById('day-note').addEventListener('input', noteChanged);
document.getElementById('day-note').addEventListener('blur', flushNote);
// Don't lose the last few words if the page is closed straight after typing
window.addEventListener('pagehide', () => {
    if (pendingNote.date === null) return;
    fetch(`/days/${pendingNote.date}`, { method: 'PUT', keepalive: true, headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ note: document.getElementById('day-note').value }) });
});

// Pressing a day in the ledger puts that day on screen
document.getElementById('ledger').addEventListener('click', (e) => {
    const cell = e.target.closest('[data-day]');
    if (cell) showDay(parseLocalDate(cell.dataset.day));
});

document.getElementById('periods').addEventListener('click', (e) => {
    const period = e.target.dataset.period;
    if (!period) return;
    state.period = period;
    saveSetting('period', period);
    render();
});

document.querySelector('.ledger-head').addEventListener('click', (e) => {
    const key = e.target.dataset.sort;
    if (!key) return;
    // First press sorts (highest first, A to Z for names), the second flips it, the third goes back to your own order
    const first = true;
    if (!state.sort || state.sort.key !== key) state.sort = { key, descending: first };
    else if (state.sort.descending === first) state.sort = { key, descending: !first };
    else state.sort = null;
    saveSetting('ledgerSort', state.sort);
    render();
});

// ---------- light / dark ----------
// pickTheme() and sunTheme() live in the inline script in <head>, so the theme is set before first paint.
// With SUN_LATITUDE / SUN_LONGITUDE set it is light from sunrise to sunset, and the toggle overrides that
// until the next sunrise or sunset. Without them it follows the device, and the toggle pins a choice.

const systemDark = window.matchMedia('(prefers-color-scheme: dark)');

function currentTheme() {
    return document.documentElement.dataset.theme || (systemDark.matches ? 'dark' : 'light');
}

function renderThemeToggle() {
    const other = currentTheme() === 'dark' ? 'light' : 'dark';
    const toggle = document.getElementById('theme-toggle');
    toggle.setAttribute('aria-label', `Switch to ${other} mode`);
    toggle.setAttribute('data-tip', `Switch to ${other} mode`);
    // Colour the phone browser's own bars to match the page
    document.querySelector('meta[name="theme-color"]').content =
        getComputedStyle(document.documentElement).getPropertyValue('--paper').trim();
}

document.getElementById('theme-toggle').addEventListener('click', () => {
    const theme = currentTheme() === 'dark' ? 'light' : 'dark';
    const sun = window.sunTheme(Date.now());
    saveSetting('theme', { theme, until: sun ? sun.until : null });
    applyTheme();
});

function applyTheme() {
    window.pickTheme();
    renderThemeToggle();
}
systemDark.addEventListener('change', applyTheme);
// Sunrise and sunset come round while the page is open, and a laptop may wake from sleep past one
setInterval(applyTheme, 60000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) applyTheme(); });
renderThemeToggle();

// Old bookmarks to the pages this one replaced
const OLD_PAGES = { '#/record': 'record', '#/try': 'try' };

let resizeTimer = null;
window.addEventListener('resize', () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
        // A phone keyboard opening also resizes the window; don't redraw under someone typing
        if (/^(INPUT|TEXTAREA)$/.test(document.activeElement.tagName) && document.activeElement.type !== 'checkbox') {
            fitSheet();
            return;
        }
        render();
    }, 150);
});

// Hover details for anything carrying a data-tip attribute
const tip = document.getElementById('tip');
document.addEventListener('pointermove', (e) => {
    const target = e.target.closest ? e.target.closest('[data-tip]') : null;
    if (!target) {
        tip.hidden = true;
        return;
    }
    tip.textContent = target.getAttribute('data-tip');
    tip.hidden = false;
    const box = tip.getBoundingClientRect();
    tip.style.left = `${Math.max(8, Math.min(e.clientX + 12, window.innerWidth - box.width - 8))}px`;
    tip.style.top = `${e.clientY - box.height - 12 < 8 ? e.clientY + 16 : e.clientY - box.height - 12}px`;
});
document.addEventListener('pointerleave', () => { tip.hidden = true; });

// Initial load
let shownDate = localDateString(new Date());
render();
fetchHabits();
fetchTasks();
fetchDays();
fetchTries();
if (OLD_PAGES[location.hash]) openPanel(OLD_PAGES[location.hash]);
// Text takes up different room once the real fonts arrive
document.fonts.ready.then(fitSheet);

// A page left open overnight moves on to the new day by itself
setInterval(() => {
    const now = localDateString(new Date());
    if (now !== shownDate) {
        // Follow the new day unless a past day is on screen or a note is being typed
        const typing = document.activeElement === document.getElementById('day-note') || pendingNote.date !== null;
        if (localDateString(state.day) === shownDate && !typing) state.day = startOfToday();
        shownDate = now;
        fetchHabits();
        fetchTasks();
        fetchDays();
    }
}, 60 * 1000);
