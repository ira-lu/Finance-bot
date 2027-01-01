import json
import logging
import os
import re
import tempfile
import threading
import time
from datetime import datetime

import gspread
import state
from state import (user_states, registered_users, settings, OWNER_IDS,
                   PHASE_UNREGISTERED, PHASE_IDLE)

log = logging.getLogger(__name__)

# Initialised by finance_bot_py.py after the gspread connection is established
_work_sheet = None
_sheet1 = None
SHEET1_ID = None

USERS_HEADER = ['telegram_id', 'name', 'role', 'language', 'sheet_id']
PAYER_HEADER = 'paid by'
SETTINGS_SHEET = 'Settings'
SETTINGS_HEADER = ['setting', 'value']

# ── Worksheet lookup ──────────────────────────────────────────────────────────
# Worksheets are addressed by sheet id, never by a title cached at startup:
# gspread builds its A1 range from Worksheet.title, so a tab renamed in the UI
# used to send one person's expenses to whichever tab picked up the old name.
# Titles are re-read every _WS_CACHE_TTL seconds and whenever a range is rejected.
_WS_CACHE_TTL = 60
_ws_cache = {}          # {sheet_id: Worksheet}
_ws_cache_at = 0.0
_ws_lock = threading.RLock()

# ── Deferred writes ───────────────────────────────────────────────────────────
# A row that cannot be written right now is parked on disk and replayed by a
# background worker, so a failed append never leaves a personal page short of a
# row that already made it into Sheet1.
PENDING_FILE = os.environ.get('PENDING_WRITES_FILE', 'pending_writes.json')
RETRY_TICK = 30                  # seconds between queue sweeps
RETRY_BASE_DELAY = 60            # first retry after a minute, doubling from there
RETRY_MAX_DELAY = 30 * 60

_pending = []           # [{sheet_id, values, label, attempts, next_attempt, queued_at}]
_pending_lock = threading.RLock()


def init(ws):
    global _work_sheet, _sheet1, SHEET1_ID
    _work_sheet = ws
    _sheet1 = ws.sheet1
    SHEET1_ID = _sheet1.id
    _refresh_ws_cache()


def _refresh_ws_cache():
    global _ws_cache_at
    fresh = {w.id: w for w in _work_sheet.worksheets()}
    with _ws_lock:
        _ws_cache.clear()
        _ws_cache.update(fresh)
        _ws_cache_at = time.time()


def sheet_by_id(sheet_id, refresh=False):
    """Worksheet for a sheet id, carrying its current title."""
    with _ws_lock:
        stale = (refresh or sheet_id not in _ws_cache
                 or time.time() - _ws_cache_at > _WS_CACHE_TTL)
    if stale:
        _refresh_ws_cache()
    with _ws_lock:
        ws = _ws_cache.get(sheet_id)
    if ws is None:
        raise gspread.exceptions.WorksheetNotFound(f'no worksheet with id {sheet_id}')
    return ws


def sheet_by_title(title):
    with _ws_lock:
        for ws in _ws_cache.values():
            if ws.title == title:
                return ws
    _refresh_ws_cache()
    with _ws_lock:
        for ws in _ws_cache.values():
            if ws.title == title:
                return ws
    return None


# ── State helpers ─────────────────────────────────────────────────────────────
def _blank_state():
    return {
        'phase': PHASE_UNREGISTERED,
        'category': None,
        'amount': None,
        'comment': '',
        'split_with': set(),
        'pending_row': {},
        'last_commit': None,
        'last_notified': None,
        'payer': None,
        'last_split': set(),
        'split_msg_id': None,
        'settle': None,
        'cleanup': None,
    }


def ensure_state(chat_id):
    if chat_id not in user_states:
        user_states[chat_id] = _blank_state()
    return user_states[chat_id]


def get_user(chat_id):
    return registered_users.get(chat_id)


def get_user_sheet(chat_id):
    """Worksheet of a user's personal page, resolved by sheet id."""
    user = registered_users.get(chat_id)
    if not user or not user.get('sheet_id'):
        return None
    try:
        return sheet_by_id(user['sheet_id'])
    except gspread.exceptions.WorksheetNotFound:
        log.warning('personal page of %s (sheet id %s) no longer exists',
                    user.get('name'), user.get('sheet_id'))
        return None


def _reset_state(chat_id):
    s = user_states[chat_id]
    s['phase'] = PHASE_IDLE
    s['category'] = None
    s['amount'] = None
    s['comment'] = ''
    s['split_with'] = set()
    s['pending_row'] = {}
    s['payer'] = None
    s['split_msg_id'] = None
    s['settle'] = None
    s['cleanup'] = None


def reset_flow(chat_id):
    """Public flow reset — clears any half-entered expense."""
    ensure_state(chat_id)
    _reset_state(chat_id)


# ── Sheet helpers ─────────────────────────────────────────────────────────────
def _is_guest_tag(role):
    return 'guest' if role == 'guest' else ''


def ensure_payer_column():
    """Give Sheet1 its 'paid by' column (G) if it is not there yet."""
    try:
        if _sheet1.col_count < 7:
            _sheet1.add_cols(7 - _sheet1.col_count)
        header = _sheet1.acell('G1').value
        if not header:
            _sheet1.update('G1', [[PAYER_HEADER]])
        elif header != PAYER_HEADER:
            log.warning('Sheet1 column G is headed %r, expected %r', header, PAYER_HEADER)
    except Exception:
        log.exception('could not prepare the payer column')


def get_or_create_user_sheet(name):
    ws = sheet_by_title(name)
    if ws is not None:
        return ws
    ws = _work_sheet.add_worksheet(title=name, rows=1010, cols=6)
    ws.update('A1:F2', [
        ['date', 'category', 'amount (RM)', 'comment', 'Total RM', 'Total RUB'],
        ['',     '',         '',            '',         '=SUM(C3:C)',
         '=E2*GOOGLEFINANCE("CURRENCY:MYRRUB")'],
    ], value_input_option='USER_ENTERED')
    with _ws_lock:
        _ws_cache[ws.id] = ws
    return ws


def _get_or_create_users_sheet():
    try:
        return _work_sheet.worksheet('Users')
    except gspread.exceptions.WorksheetNotFound:
        ws = _work_sheet.add_worksheet(title='Users', rows=200, cols=5)
        ws.update('A1:E1', [USERS_HEADER])
        with _ws_lock:
            _ws_cache[ws.id] = ws
        return ws


def load_registered_users():
    """Read Users sheet and populate registered_users cache."""
    registered_users.clear()
    _refresh_ws_cache()
    users_sheet = _get_or_create_users_sheet()

    rows = users_sheet.get_all_values()
    if not rows:
        users_sheet.update('A1:E1', [USERS_HEADER])
        return
    if len(rows[0]) < 5 or rows[0][4].strip() != 'sheet_id':
        users_sheet.update('A1:E1', [USERS_HEADER])
    if len(rows) <= 1:
        return

    for i, row in enumerate(rows[1:], start=2):
        if not row or not row[0].strip():
            continue
        try:
            uid = int(row[0].strip())
        except ValueError:
            continue
        name = row[1].strip() if len(row) > 1 else ''
        role = row[2].strip() if len(row) > 2 else 'guest'
        if uid in OWNER_IDS and role != 'owner':
            role = 'owner'
            users_sheet.update_cell(i, 3, 'owner')
        lang = row[3].strip() if len(row) > 3 else ''
        if lang not in ('en', 'ru'):
            lang = 'en'

        # The sheet id binds a user to a tab; the name is only a fallback for
        # rows written before the column existed.
        raw_id = row[4].strip() if len(row) > 4 else ''
        ws = None
        if raw_id:
            try:
                ws = sheet_by_id(int(raw_id))
            except (ValueError, gspread.exceptions.WorksheetNotFound):
                log.warning('%s: sheet_id %r does not resolve — falling back to '
                            'the tab named %r', name or uid, raw_id, name)
        if ws is None and name:
            ws = get_or_create_user_sheet(name)
            users_sheet.update_cell(i, 5, str(ws.id))
        if ws is not None and ws.title != name:
            log.info('%s writes to tab %r (renamed since registration)', name, ws.title)

        registered_users[uid] = {
            'name': name,
            'role': role,
            'sheet_id': ws.id if ws is not None else None,
            'language': lang,
        }


def register_new_user(chat_id, name, lang='en'):
    """Append user to Users sheet and update in-memory cache."""
    role = 'owner' if chat_id in OWNER_IDS else 'guest'
    users_sheet = _get_or_create_users_sheet()
    ws = get_or_create_user_sheet(name)
    users_sheet.append_row([str(chat_id), name, role, lang, str(ws.id)])
    registered_users[chat_id] = {'name': name, 'role': role,
                                 'sheet_id': ws.id, 'language': lang}


# ── Settings ──────────────────────────────────────────────────────────────────
def _get_or_create_settings_sheet():
    try:
        return _work_sheet.worksheet(SETTINGS_SHEET)
    except gspread.exceptions.WorksheetNotFound:
        ws = _work_sheet.add_worksheet(title=SETTINGS_SHEET, rows=20, cols=2)
        with _ws_lock:
            _ws_cache[ws.id] = ws
        _write_settings(ws)
        return ws


def _write_settings(ws):
    rows = [SETTINGS_HEADER] + [[key, 'TRUE' if value else 'FALSE']
                                for key, value in sorted(settings.items())]
    ws.update(f'A1:B{len(rows)}', rows)


def load_settings():
    """Read the Settings tab into state.settings. Booleans only."""
    ws = _get_or_create_settings_sheet()
    seen = set()
    for row in ws.get_all_values()[1:]:
        if not row or not row[0].strip():
            continue
        key = row[0].strip()
        if key not in settings:
            continue
        raw = row[1].strip() if len(row) > 1 else ''
        settings[key] = raw.upper() in ('TRUE', '1', 'YES', 'ON')
        seen.add(key)
    if seen != set(settings):
        _write_settings(ws)     # tab predates a setting, give it a row
    log.info('settings: %s', settings)


def set_setting(key, value):
    settings[key] = value
    try:
        _write_settings(_get_or_create_settings_sheet())
    except Exception:
        log.exception('could not save setting %r — it holds until the next restart', key)


def unique_sheet_name(base_name):
    """Return base_name, or base_name2, base_name3, … if tab already exists."""
    _refresh_ws_cache()
    with _ws_lock:
        existing = {ws.title for ws in _ws_cache.values()}
    if base_name not in existing:
        return base_name
    i = 2
    while f'{base_name}{i}' in existing:
        i += 1
    return f'{base_name}{i}'


# ── Deferred-write queue ──────────────────────────────────────────────────────
def _load_pending():
    try:
        with open(PENDING_FILE, encoding='utf-8') as f:
            data = json.load(f)
    except FileNotFoundError:
        return
    except (OSError, ValueError):
        log.exception('could not read %s — starting with an empty queue', PENDING_FILE)
        return
    if isinstance(data, list) and data:
        for e in data:
            e['values'] = _as_rows(e.get('values') or [])
        with _pending_lock:
            _pending[:] = data
        log.warning('restored %d queued row(s) from %s', len(data), PENDING_FILE)


def _save_pending():
    """Caller holds _pending_lock."""
    path = os.path.abspath(PENDING_FILE)
    try:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix='.pending-')
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(_pending, f, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError:
        log.exception('could not persist the queue to %s', path)


def _enqueue(sheet_id, values, label, delay):
    with _pending_lock:
        _pending.append({
            'sheet_id': sheet_id,
            'values': values,
            'label': label,
            'attempts': 0,
            'next_attempt': time.time() + delay,
            'queued_at': time.time(),
        })
        _save_pending()


def _has_pending(sheet_id):
    with _pending_lock:
        return any(e['sheet_id'] == sheet_id for e in _pending)


def pending_count():
    with _pending_lock:
        return len(_pending)


def _as_rows(values):
    """Normalise a single row or a list of rows to a list of rows."""
    if values and not isinstance(values[0], (list, tuple)):
        return [list(values)]
    return [list(v) for v in values]


_RANGE_RE = re.compile(r'![A-Z]+(\d+)(?::[A-Z]+(\d+))?$')


def _appended_rows_range(resp):
    """(first_row, last_row) of an append response, or None if unparseable."""
    try:
        m = _RANGE_RE.search(resp['updates']['updatedRange'])
        start = int(m.group(1))
        return start, int(m.group(2) or start)
    except Exception:
        return None


def _append(sheet_id, rows):
    try:
        resp = sheet_by_id(sheet_id).append_rows(rows, value_input_option='USER_ENTERED')
    except gspread.exceptions.APIError as err:
        # 400 means the range was rejected, so nothing was written — usually a
        # title that changed under us. Re-read the tabs and try once more.
        if getattr(err.response, 'status_code', None) != 400:
            raise
        log.warning('sheet id %s rejected the range — refreshing tab titles', sheet_id)
        resp = sheet_by_id(sheet_id, refresh=True).append_rows(
            rows, value_input_option='USER_ENTERED')
    return _appended_rows_range(resp)


def append_or_queue(sheet_id, values, label=''):
    """Append one row or a list of rows; on failure park them for the retry
    worker. Never raises. Returns (ok, appended row range or None)."""
    if sheet_id is None:
        log.error('no sheet id for %r — row(s) not written: %r', label, values)
        return False, None
    rows = _as_rows(values)
    if _has_pending(sheet_id):
        # Rows already waiting for this tab have to land first, or the page ends
        # up out of order.
        _enqueue(sheet_id, rows, label, delay=0)
        return False, None
    try:
        rng = _append(sheet_id, rows)
        return True, rng
    except Exception:
        log.exception('append to %s (id %s) failed — queued for retry', label, sheet_id)
        _enqueue(sheet_id, rows, label, delay=RETRY_BASE_DELAY)
        return False, None


def flush_pending():
    with _pending_lock:
        entries = list(_pending)
    if not entries:
        return
    now = time.time()
    blocked = set()
    done = []
    changed = False
    for e in entries:
        sheet_id = e['sheet_id']
        if sheet_id in blocked:
            continue
        if e['next_attempt'] > now:
            blocked.add(sheet_id)
            continue
        try:
            _append(sheet_id, e['values'])
            done.append(e)
            changed = True
            log.info('replayed a queued row into %s', e.get('label') or sheet_id)
        except Exception:
            e['attempts'] += 1
            delay = min(RETRY_BASE_DELAY * 2 ** e['attempts'], RETRY_MAX_DELAY)
            e['next_attempt'] = now + delay
            blocked.add(sheet_id)
            changed = True
            log.warning('retry #%d for %s (id %s) failed — next attempt in %ds',
                        e['attempts'], e.get('label') or '?', sheet_id, delay)
    if changed:
        with _pending_lock:
            if done:
                finished = {id(e) for e in done}
                _pending[:] = [e for e in _pending if id(e) not in finished]
            _save_pending()


def _retry_worker():
    while True:
        time.sleep(RETRY_TICK)
        try:
            flush_pending()
        except Exception:
            log.exception('queue sweep failed')


def start_retry_worker():
    _load_pending()
    threading.Thread(target=_retry_worker, daemon=True).start()


# ── Expense commit helpers ────────────────────────────────────────────────────
_commit_lock = threading.Lock()


def _take_pending_row(s):
    """Atomically consume the pending row, so a double-tap commits only once."""
    with _commit_lock:
        row = s['pending_row']
        s['pending_row'] = {}
    return row or None


def _user_sheet_id(user):
    sheet_id = user.get('sheet_id')
    if sheet_id is None and user.get('name'):
        user['sheet_id'] = sheet_id = get_or_create_user_sheet(user['name']).id
    return sheet_id


def commit_expense(chat_id, s):
    """Write the pending row; False if it was already committed or expired."""
    row = _take_pending_row(s)
    if row is None:
        return False
    user = registered_users[chat_id]
    comment = row.get('comment', '')
    undo = []
    sheet1_row = [row['date'], row['category'], row['amount'],
                  user['name'], _is_guest_tag(user['role']), comment, user['name']]
    _, rng = append_or_queue(SHEET1_ID, sheet1_row, 'Sheet1')
    undo.append({'sheet_id': SHEET1_ID, 'rows': [sheet1_row], 'range': rng})
    # Per-user sheet: col D = comment, cols E & F have SUM/GOOGLEFINANCE formulas in row 2
    user_row = [row['date'], row['category'], row['amount'], comment]
    user_sheet = _user_sheet_id(user)
    _, rng = append_or_queue(user_sheet, user_row, user['name'])
    undo.append({'sheet_id': user_sheet, 'rows': [user_row], 'range': rng})
    _reset_state(chat_id)
    s['last_commit'] = undo
    return True


def split_shares(amount, uids):
    """Equal shares that add up to the amount; leftover cents go to the first uids."""
    base, extra = divmod(round(amount * 100), len(uids))
    return {uid: (base + (i < extra)) / 100 for i, uid in enumerate(uids)}


def guest_debt_changes(amount, shares, payer):
    """{guest uid: signed RM}; positive means the guest owes the owners more."""
    changes = {}
    for uid in {payer, *shares}:
        if registered_users[uid]['role'] == 'owner':
            continue
        delta = round(shares.get(uid, 0) - (amount if uid == payer else 0), 2)
        if delta:
            changes[uid] = delta
    return changes


def commit_shared_expense(chat_id, s):
    """Write a paid-by/split expense; None if it was already committed."""
    payer_id = s['payer']
    # Payer first, so the leftover cents are theirs
    uids = sorted(s['split_with'], key=lambda uid: uid != payer_id)
    row = _take_pending_row(s)
    if row is None:
        return None
    comment = row.get('comment', '')
    payer = registered_users[payer_id]
    shares = split_shares(row['amount'], uids)
    changes = guest_debt_changes(row['amount'], shares, payer_id)

    sheet1_rows = []
    for uid, share in shares.items():
        u = registered_users[uid]
        sheet1_rows.append([row['date'], row['category'], share, u['name'],
                            _is_guest_tag(u['role']), comment, payer['name']])
    # Owner pages hold their own spending, guest pages hold the debt
    personal = {uid: share for uid, share in shares.items()
                if registered_users[uid]['role'] == 'owner'}
    personal.update(changes)

    _, rng = append_or_queue(SHEET1_ID, sheet1_rows, 'Sheet1')
    undo = [{'sheet_id': SHEET1_ID, 'rows': sheet1_rows, 'range': rng}]
    for uid, value in personal.items():
        u = registered_users[uid]
        user_row = [row['date'], row['category'], value, comment]
        user_sheet = _user_sheet_id(u)
        _, rng = append_or_queue(user_sheet, user_row, u['name'])
        undo.append({'sheet_id': user_sheet, 'rows': [user_row], 'range': rng})
    _reset_state(chat_id)
    s['last_split'] = set(uids)
    s['last_commit'] = undo
    return {'row': row, 'payer': payer_id, 'shares': shares, 'changes': changes}


# ── Guest debts ───────────────────────────────────────────────────────────────
def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def read_debt(uid):
    """Balance (positive = guest owes), MYR/RUB rate or None, data rows, and
    whether queued rows are still missing from the page."""
    ws = get_user_sheet(uid)
    if ws is None:
        raise gspread.exceptions.WorksheetNotFound(f'no page for {uid}')
    values = ws.get('A2:F', value_render_option='UNFORMATTED_VALUE',
                    date_time_render_option='FORMATTED_STRING')
    head = values[0] if values else []
    rows = [r for r in values[1:] if len(r) > 2 and _is_number(r[2])]
    rate = None
    if len(head) > 5 and _is_number(head[4]) and _is_number(head[5]) and head[4]:
        rate = head[5] / head[4]
    return {'balance': round(sum(r[2] for r in rows), 2), 'rate': rate,
            'rows': rows, 'stale': _has_pending(ws.id)}


def commit_settlement(s, uid, delta, date, label, comment):
    """Add a repayment row to a guest page."""
    u = registered_users[uid]
    sheet_id = _user_sheet_id(u)
    row = [date, label, delta, comment]
    _, rng = append_or_queue(sheet_id, row, u['name'])
    s['last_commit'] = [{'sheet_id': sheet_id, 'rows': [row], 'range': rng}]


def clean_guest_page(uid, balance, date, label):
    """Wipe a guest page below the formula row and carry a balance over. Raises on failure."""
    u = registered_users[uid]
    ws = sheet_by_id(_user_sheet_id(u), refresh=True)
    # E3:F may hold manual notes, and older pages have an E2 that skips rows
    ws.batch_clear(['A3:F'])
    ws.update('E2', [['=SUM(C3:C)']], value_input_option='USER_ENTERED')
    with _pending_lock:
        _pending[:] = [e for e in _pending if e['sheet_id'] != ws.id]
        _save_pending()
    if balance:
        append_or_queue(ws.id, [date, label, balance, ''], u['name'])


# ── Undo ──────────────────────────────────────────────────────────────────────
def _same_date(a, b):
    try:
        return datetime.strptime(a, '%d/%m/%Y') == datetime.strptime(b, '%d/%m/%Y')
    except ValueError:
        return False


def _cells_match(actual_row, expected_row):
    for i, expected in enumerate(expected_row):
        actual = actual_row[i] if i < len(actual_row) else ''
        sa, sb = str(actual).strip(), str(expected).strip()
        # A cell may display the date unpadded: 1/1/2027
        if sa == sb or _same_date(sa, sb):
            continue
        try:
            if abs(float(sa.replace(',', '.')) - float(sb.replace(',', '.'))) < 0.005:
                continue
        except ValueError:
            pass
        return False
    return True


def _unqueue_rows(sheet_id, rows):
    """Drop queued copies of rows that never reached the sheet."""
    removed = 0
    with _pending_lock:
        for e in _pending:
            if e['sheet_id'] != sheet_id:
                continue
            for r in rows:
                if r in e['values']:
                    e['values'].remove(r)
                    removed += 1
        if removed:
            _pending[:] = [e for e in _pending if e['values']]
            _save_pending()
    return removed


def undo_last_commit(chat_id, s):
    """Delete the rows of the newest commit. None means nothing to undo,
    otherwise the number of rows actually removed."""
    entries = s.get('last_commit')
    if not entries:
        return None
    s['last_commit'] = None
    removed = 0
    for e in entries:
        sheet_id = e['sheet_id']
        if sheet_id is None:
            continue
        if e['range'] is None:
            removed += _unqueue_rows(sheet_id, e['rows'])
            continue
        start, end = e['range']
        try:
            ws = sheet_by_id(sheet_id)
            # Delete only if the rows still hold exactly what was written
            current = ws.get(f'A{start}:G{end}', value_render_option='UNFORMATTED_VALUE',
                             date_time_render_option='FORMATTED_STRING')
            ok = (len(current) == len(e['rows'])
                  and all(_cells_match(c, x) for c, x in zip(current, e['rows'])))
            if not ok:
                log.warning('undo: rows %s-%s of sheet %s changed — not deleting',
                            start, end, sheet_id)
                continue
            ws.delete_rows(start, end)
            removed += end - start + 1
        except Exception:
            log.exception('undo failed for sheet %s rows %s-%s', sheet_id, start, end)
    return removed
