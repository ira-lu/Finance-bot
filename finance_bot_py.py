import telebot
import gspread
from datetime import datetime
import threading
from flask import Flask
import io
import json
import logging
import math
import os
import requests
import secrets
import sys
import time

import state
import sheets
from state import registered_users
from strings import (t, checkbox_label, ADD_EXPENSE_LABELS, MY_EXPENSES_LABELS,
                     LANG_TOGGLE_LABELS, NO_GUESTS_LABELS, DEBTS_LABELS)

logging.basicConfig(level=logging.INFO,
                    format='%(asctime)s %(levelname)s %(name)s: %(message)s')
log = logging.getLogger(__name__)

# ── Google Sheets connection ──────────────────────────────────────────────────
# Env vars override the defaults; the defaults match the current deployment so
# nothing has to change on the server side.
TABLE_NAME = os.environ.get('SPREADSHEET_NAME', 'LuOv_finance')
CREDENTIALS_FILE = os.environ.get('GOOGLE_CREDENTIALS_FILE',
                                  'luov-finance-project-b33b78877788.json')

_creds_json = os.environ.get('GOOGLE_CREDENTIALS_JSON')
if _creds_json:
    gs = gspread.service_account_from_dict(json.loads(_creds_json))
else:
    gs = gspread.service_account(filename=CREDENTIALS_FILE)
work_sheet = gs.open(TABLE_NAME)
sheets.init(work_sheet)

# ── Categories ────────────────────────────────────────────────────────────────
categories_sheet = work_sheet.worksheet('Categories')
title_categories = []


def load_categories():
    global title_categories
    values = categories_sheet.col_values(1)[1:]  # skip heading row
    title_categories = [c for c in values if c]


load_categories()

# ── Bot ───────────────────────────────────────────────────────────────────────
bot_token = os.getenv('BOT_TOKEN')
if not bot_token:
    sys.exit('BOT_TOKEN environment variable is not set')
bot = telebot.TeleBot(bot_token)


# ── Keyboard builders ─────────────────────────────────────────────────────────
def create_category_keyboard(chat_id):
    kb = telebot.types.InlineKeyboardMarkup(row_width=2)
    # Index-based callback data: a category name can exceed Telegram's 64-byte
    # callback_data limit or collide with control callbacks like 'finish'.
    buttons = [telebot.types.InlineKeyboardButton(text=c, callback_data=f'cat_{i}')
               for i, c in enumerate(title_categories)]
    kb.add(*buttons)
    kb.add(telebot.types.InlineKeyboardButton(
        text=t('cancel_label', chat_id), callback_data='flow_cancel'))
    return kb


def create_question_keyboard(chat_id):
    kb = telebot.types.InlineKeyboardMarkup()
    kb.add(
        telebot.types.InlineKeyboardButton(text=t('add_another_yes', chat_id), callback_data='add_another'),
        telebot.types.InlineKeyboardButton(text=t('add_another_no', chat_id), callback_data='finish'),
    )
    kb.add(telebot.types.InlineKeyboardButton(text=t('undo_label', chat_id),
                                              callback_data='undo_last'))
    return kb


def create_cancel_keyboard(chat_id):
    kb = telebot.types.InlineKeyboardMarkup()
    kb.add(telebot.types.InlineKeyboardButton(
        text=t('cancel_label', chat_id), callback_data='flow_cancel'))
    return kb


def inline_keyboard(*rows):
    """Inline keyboard from rows of (text, callback_data) pairs."""
    kb = telebot.types.InlineKeyboardMarkup()
    for row in rows:
        kb.row(*[telebot.types.InlineKeyboardButton(text=text, callback_data=data)
                 for text, data in row])
    return kb


def create_split_keyboard(chat_id, s):
    rows = [[(t('payer_label', chat_id).format(name=registered_users[s['payer']]['name']),
              'pick_payer')]]
    for uid, u in registered_users.items():
        box = '[x]' if uid in s['split_with'] else '[ ]'
        rows.append([(f"{box} {u['name']}", f'toggle_{uid}')])
    rows.append([(t('save_label', chat_id), 'split_save'),
                 (t('cancel_label', chat_id), 'flow_cancel')])
    return inline_keyboard(*rows)


def is_owner(chat_id):
    user = registered_users.get(chat_id)
    return bool(user) and user['role'] == 'owner'


def create_main_menu_keyboard(chat_id):
    kb = telebot.types.ReplyKeyboardMarkup(resize_keyboard=True, is_persistent=True)
    button = telebot.types.KeyboardButton
    if is_owner(chat_id):
        kb.row(button(t('btn_add_expense', chat_id)), button(t('btn_my_expenses', chat_id)))
        kb.row(button(t('btn_debts', chat_id)),
               button(checkbox_label('btn_no_guests', chat_id, state.settings['no_guests'])))
    else:
        kb.row(button(t('btn_add_expense', chat_id)), button(t('btn_debts', chat_id)))
    kb.row(button(t('btn_lang_toggle', chat_id)))
    return kb


def show_main_menu(chat_id, text=None):
    bot.send_message(chat_id, text or t('choose_category', chat_id),
                     reply_markup=create_main_menu_keyboard(chat_id))


def strip_keyboard(call):
    """Remove the inline keyboard from a consumed message so stale taps do nothing."""
    try:
        bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id,
                                      reply_markup=None)
    except Exception:
        pass


def expire_callback(call):
    bot.answer_callback_query(call.id, t('button_expired', call.message.chat.id))
    strip_keyboard(call)


def edit_or_send(call, text, kb=None):
    """Update the tapped message in place; fall back to a fresh message."""
    try:
        return bot.edit_message_text(text, call.message.chat.id,
                                     call.message.message_id, reply_markup=kb)
    except Exception:
        strip_keyboard(call)
        return bot.send_message(call.message.chat.id, text, reply_markup=kb)


def fmt_amount(value):
    return ('%.2f' % value).rstrip('0').rstrip('.')


def clear_cancel_button(chat_id, s):
    """Remove the amount prompt's cancel button once it can no longer apply."""
    mid = s.get('cancel_msg_id')
    s['cancel_msg_id'] = None
    if mid:
        try:
            bot.edit_message_reply_markup(chat_id, mid, reply_markup=None)
        except Exception:
            pass


# ── Commands ──────────────────────────────────────────────────────────────────
@bot.message_handler(commands=['start'])
def start(message):
    chat_id = message.chat.id
    s = sheets.ensure_state(chat_id)
    user = sheets.get_user(chat_id)
    if user:
        s['phase'] = state.PHASE_IDLE
        show_main_menu(chat_id)
        return
    parts = (message.text or '').split(maxsplit=1)
    payload = parts[1].strip() if len(parts) > 1 else ''
    if (chat_id in state.OWNER_IDS or not state.settings['require_invite']
            or consume_invite(payload)):
        s['phase'] = state.PHASE_AWAITING_NAME
        bot.send_message(chat_id, t('welcome_ask_name', chat_id))
    else:
        bot.send_message(chat_id, t('invite_required', chat_id))


@bot.message_handler(commands=['reloadusers'])
def reloadusers(message):
    chat_id = message.chat.id
    user = sheets.get_user(chat_id)
    if not user or user['role'] != 'owner':
        bot.send_message(chat_id, t('not_authorized', chat_id))
        return
    sheets.load_registered_users()
    sheets.load_settings()
    load_categories()
    bot.send_message(chat_id,
                     t('users_reloaded', chat_id).format(count=len(registered_users),
                                                         cats=len(title_categories)),
                     reply_markup=create_main_menu_keyboard(chat_id))


@bot.message_handler(commands=['cancel'])
def cancel(message):
    chat_id = message.chat.id
    if not sheets.get_user(chat_id):
        bot.send_message(chat_id, t('please_register', chat_id))
        return
    clear_cancel_button(chat_id, sheets.ensure_state(chat_id))
    sheets.reset_flow(chat_id)
    show_main_menu(chat_id, t('cancelled', chat_id))


# ── Invites ───────────────────────────────────────────────────────────────────
INVITE_TTL = 24 * 3600


def consume_invite(code):
    if not code:
        return False
    created = state.invites.pop(code, None)
    return created is not None and time.time() - created < INVITE_TTL


def make_qr(link):
    try:
        import qrcode
        buf = io.BytesIO()
        qrcode.make(link).save(buf)
        buf.seek(0)
        return buf
    except Exception:
        log.warning('qrcode unavailable — sending the invite as a plain link')
        return None


@bot.message_handler(commands=['invite'])
def invite(message):
    chat_id = message.chat.id
    user = sheets.get_user(chat_id)
    if not user or user['role'] != 'owner':
        bot.send_message(chat_id, t('not_authorized', chat_id))
        return
    cutoff = time.time() - INVITE_TTL
    for stale in [c for c, ts in state.invites.items() if ts < cutoff]:
        state.invites.pop(stale, None)
    code = secrets.token_urlsafe(8)
    state.invites[code] = time.time()
    link = f'https://t.me/{bot.get_me().username}?start={code}'
    caption = t('invite_created', chat_id).format(link=link)
    img = make_qr(link)
    if img:
        bot.send_photo(chat_id, img, caption=caption)
    else:
        bot.send_message(chat_id, caption)


# ── Category callback ─────────────────────────────────────────────────────────
@bot.callback_query_handler(func=lambda call: call.data.startswith('cat_'))
def handle_category_callback(call):
    chat_id = call.message.chat.id
    s = sheets.ensure_state(chat_id)
    user = sheets.get_user(chat_id)
    if not user:
        bot.answer_callback_query(call.id)
        bot.send_message(chat_id, t('please_register', chat_id))
        return
    try:
        category = title_categories[int(call.data[4:])]
    except (ValueError, IndexError):
        expire_callback(call)
        return
    s['category'] = category
    s['phase'] = state.PHASE_CAT_SELECTED
    bot.answer_callback_query(call.id)
    sent = edit_or_send(call, t('enter_amount', chat_id).format(cat=category),
                        create_cancel_keyboard(chat_id))
    s['cancel_msg_id'] = getattr(sent, 'message_id', call.message.message_id)


# ── Payer / split screen ──────────────────────────────────────────────────────
def split_header(chat_id, s):
    row = s['pending_row']
    return t('split_header', chat_id).format(cat=row['category'],
                                             amount=fmt_amount(row['amount']))


def split_screen_state(call):
    """State behind a tapped split screen, or None if that screen is outdated."""
    s = sheets.ensure_state(call.message.chat.id)
    if (s['phase'] != state.PHASE_SELECTING_SPLIT or not s['pending_row']
            or s['split_msg_id'] != call.message.message_id
            or s['payer'] not in registered_users):
        expire_callback(call)
        return None
    return s


def redraw_split(call, s):
    chat_id = call.message.chat.id
    sent = edit_or_send(call, split_header(chat_id, s), create_split_keyboard(chat_id, s))
    s['split_msg_id'] = sent.message_id


@bot.callback_query_handler(func=lambda call: call.data.startswith('toggle_'))
def handle_toggle(call):
    s = split_screen_state(call)
    if not s:
        return
    bot.answer_callback_query(call.id)
    uid = int(call.data.split('_', 1)[1])
    if uid in registered_users:
        s['split_with'] ^= {uid}
    redraw_split(call, s)


@bot.callback_query_handler(func=lambda call: call.data == 'pick_payer')
def pick_payer(call):
    s = split_screen_state(call)
    if not s:
        return
    bot.answer_callback_query(call.id)
    rows = [[(u['name'], f'payer_{uid}')] for uid, u in registered_users.items()]
    sent = edit_or_send(call, t('payer_select', call.message.chat.id), inline_keyboard(*rows))
    s['split_msg_id'] = sent.message_id


@bot.callback_query_handler(func=lambda call: call.data.startswith('payer_'))
def set_payer(call):
    s = split_screen_state(call)
    if not s:
        return
    bot.answer_callback_query(call.id)
    uid = int(call.data.split('_', 1)[1])
    if uid in registered_users:
        s['payer'] = uid
    redraw_split(call, s)


@bot.callback_query_handler(func=lambda call: call.data == 'split_save')
def split_save(call):
    chat_id = call.message.chat.id
    s = split_screen_state(call)
    if not s:
        return
    s['split_with'] &= set(registered_users)
    if not s['split_with']:
        bot.answer_callback_query(call.id, t('split_nobody', chat_id), show_alert=True)
        return
    if s['split_with'] == {s['payer']} and not is_owner(s['payer']):
        bot.answer_callback_query(call.id, t('split_no_debt', chat_id), show_alert=True)
        return
    result = sheets.commit_shared_expense(chat_id, s)
    if result is None:
        expire_callback(call)
        return
    bot.answer_callback_query(call.id)
    total = fmt_amount(result['row']['amount'])
    payer = registered_users[result['payer']]['name']
    shares = ', '.join(f"{registered_users[uid]['name']} {fmt_amount(share)}"
                       for uid, share in result['shares'].items())
    debts = read_debts(result['changes'])
    lines = [t('split_result', chat_id).format(total=total, payer=payer, shares=shares),
             *debt_lines(chat_id, debts), t('add_another_prompt', chat_id)]
    edit_or_send(call, '\n'.join(lines), create_question_keyboard(chat_id))
    notify_debts(chat_id, s, debts, 'notify_expense', cat=result['row']['category'],
                 total=total, payer=payer)


# ── Debts ─────────────────────────────────────────────────────────────────────
_dialog_lock = threading.Lock()


def guest_ids():
    return [uid for uid, u in registered_users.items() if u['role'] != 'owner']


def read_debts(uids):
    """{uid: debt, or None if the page could not be read}"""
    debts = {}
    for uid in uids:
        try:
            debts[uid] = sheets.read_debt(uid)
        except Exception:
            log.exception('could not read the debt page of %s', uid)
            debts[uid] = None
    return debts


def fmt_debt(amount, rate):
    text = f'{fmt_amount(abs(amount))} RM'
    if rate:
        text += f' (~{abs(amount) * rate:,.0f} RUB)'.replace(',', ' ')
    return text


def debt_line(viewer, uid, debt):
    name = registered_users[uid]['name']
    if debt is None or debt['stale']:
        return t('debt_later', viewer).format(name=name)
    balance = debt['balance']
    if viewer == uid:
        key = ('debt_guest_owes' if balance > 0 else
               'debt_guest_credit' if balance < 0 else 'debt_zero')
    else:
        key = ('debt_owes_you' if balance > 0 else
               'debt_you_owe' if balance < 0 else 'debt_name_zero')
    return t(key, viewer).format(name=name, sum=fmt_debt(balance, debt['rate']))


def debt_lines(viewer, debts):
    """Owners see every debt, a guest only their own."""
    return [debt_line(viewer, uid, debt) for uid, debt in debts.items()
            if is_owner(viewer) or viewer == uid]


def notify(actor_id, uids, key, debts, **fields):
    for uid in uids:
        text = t(key, uid).format(actor=registered_users[actor_id]['name'], **fields)
        try:
            bot.send_message(uid, '\n'.join([text, *debt_lines(uid, debts)]))
        except Exception:
            log.warning('could not notify %s', uid)


def notify_debts(actor_id, s, debts, key, **fields):
    """Tell the other owners and the affected guests that a debt has changed."""
    s['last_notified'] = None
    if not debts:
        return
    uids = [uid for uid in registered_users
            if uid != actor_id and (is_owner(uid) or uid in debts)]
    s['last_notified'] = {'uids': uids, 'guests': list(debts)}
    notify(actor_id, uids, key, debts, **fields)


def handle_debts(message):
    chat_id = message.chat.id
    if not sheets.get_user(chat_id):
        bot.send_message(chat_id, t('please_register', chat_id))
        return
    if not is_owner(chat_id):
        debt = read_debts([chat_id])[chat_id]
        if debt is None:
            bot.send_message(chat_id, t('read_error', chat_id))
            return
        lines = [debt_line(chat_id, chat_id, debt)]
        if debt['rows']:
            lines += ['', t('last_entries', chat_id)]
        for row in debt['rows'][-5:]:
            comment = f' — {row[3]}' if len(row) > 3 and row[3] else ''
            sign = '+' if row[2] > 0 else ''
            lines.append(f'{row[0]} | {row[1]} | {sign}{fmt_amount(row[2])} RM{comment}')
        bot.send_message(chat_id, '\n'.join(lines))
        return
    debts = {uid: debt for uid, debt in read_debts(guest_ids()).items()
             if debt is None or debt['stale'] or debt['balance']}
    rows = [[(t('settle_label', chat_id).format(name=registered_users[uid]['name']),
              f'settlepick_{uid}')]
            for uid, debt in debts.items() if debt and debt['balance']]
    bot.send_message(chat_id, '\n'.join(debt_lines(chat_id, debts)) or t('debt_zero', chat_id),
                     reply_markup=inline_keyboard(*rows) if rows else None)


@bot.callback_query_handler(func=lambda call: call.data.startswith('settlepick_'))
def settle_pick(call):
    chat_id = call.message.chat.id
    uid = int(call.data.split('_', 1)[1])
    if not is_owner(chat_id) or uid not in guest_ids():
        expire_callback(call)
        return
    debt = read_debts([uid])[uid]
    if debt is None:
        bot.answer_callback_query(call.id, t('read_error', chat_id), show_alert=True)
        return
    if not debt['balance']:
        expire_callback(call)
        return
    bot.answer_callback_query(call.id)
    sheets.reset_flow(chat_id)
    s = sheets.ensure_state(chat_id)
    key = 'settle_received' if debt['balance'] > 0 else 'settle_paid_out'
    text = t(key, chat_id).format(name=registered_users[uid]['name'],
                                  sum=fmt_debt(debt['balance'], debt['rate']))
    sent = edit_or_send(call, text, inline_keyboard(
        [(t('settle_all_label', chat_id), 'settle_all'),
         (t('settle_other_label', chat_id), 'settle_other')],
        [(t('cancel_label', chat_id), 'flow_cancel')]))
    s['settle'] = {'uid': uid, 'balance': debt['balance'], 'rate': debt['rate'],
                   'msg_id': sent.message_id}


def take_dialog(chat_id, key, call=None):
    """Atomically consume a pending settle/cleanup dialog, so a double tap runs it once."""
    s = sheets.ensure_state(chat_id)
    with _dialog_lock:
        dialog = s[key]
        if (not dialog or not is_owner(chat_id) or dialog['uid'] not in registered_users
                or (call and dialog['msg_id'] != call.message.message_id)):
            return None
        s[key] = None
    return dialog


def save_settlement(chat_id, dialog, amount):
    s = sheets.ensure_state(chat_id)
    s['phase'] = state.PHASE_IDLE
    uid, rate = dialog['uid'], dialog['rate']
    delta = -amount if dialog['balance'] > 0 else amount
    comment = f'~{amount * rate:.0f} RUB, rate {rate:.2f}' if rate else ''
    sheets.commit_settlement(s, uid, delta, datetime.now().strftime('%d/%m/%Y'),
                             t('settle_row', chat_id), comment)
    debts = read_debts([uid])
    lines = [t('settle_done', chat_id).format(amount=fmt_amount(amount)),
             *debt_lines(chat_id, debts)]
    bot.send_message(chat_id, '\n'.join(lines),
                     reply_markup=inline_keyboard([(t('undo_label', chat_id), 'undo_last')]))
    notify_debts(chat_id, s, debts, 'notify_settle', name=registered_users[uid]['name'],
                 amount=fmt_amount(amount))


@bot.callback_query_handler(func=lambda call: call.data == 'settle_all')
def settle_all(call):
    chat_id = call.message.chat.id
    dialog = take_dialog(chat_id, 'settle', call)
    if not dialog:
        expire_callback(call)
        return
    bot.answer_callback_query(call.id)
    strip_keyboard(call)
    save_settlement(chat_id, dialog, abs(dialog['balance']))


def ask_dialog_amount(call, key, phase, prompt):
    chat_id = call.message.chat.id
    s = sheets.ensure_state(chat_id)
    dialog = s[key]
    if not dialog or dialog['msg_id'] != call.message.message_id:
        expire_callback(call)
        return
    bot.answer_callback_query(call.id)
    s['phase'] = phase
    sent = edit_or_send(call, t(prompt, chat_id), create_cancel_keyboard(chat_id))
    s['cancel_msg_id'] = sent.message_id


@bot.callback_query_handler(func=lambda call: call.data == 'settle_other')
def settle_other(call):
    ask_dialog_amount(call, 'settle', state.PHASE_SETTLE_AMOUNT, 'settle_enter')


def handle_settle_amount(message, s):
    chat_id = message.chat.id
    amount = parse_amount(message.text)
    if amount is None or amount <= 0:
        bot.send_message(chat_id, t('invalid_amount', chat_id))
        return
    clear_cancel_button(chat_id, s)
    dialog = take_dialog(chat_id, 'settle')
    if dialog:
        save_settlement(chat_id, dialog, amount)


# ── Guest page cleanup ────────────────────────────────────────────────────────
@bot.message_handler(commands=['cleanguest'])
def cleanguest(message):
    chat_id = message.chat.id
    if not is_owner(chat_id):
        bot.send_message(chat_id, t('not_authorized', chat_id))
        return
    guests = guest_ids()
    if not guests:
        bot.send_message(chat_id, t('clean_no_guests', chat_id))
        return
    rows = [[(registered_users[uid]['name'], f'cleanpick_{uid}')] for uid in guests]
    rows.append([(t('cancel_label', chat_id), 'flow_cancel')])
    bot.send_message(chat_id, t('clean_pick', chat_id), reply_markup=inline_keyboard(*rows))


@bot.callback_query_handler(func=lambda call: call.data.startswith('cleanpick_'))
def clean_pick(call):
    chat_id = call.message.chat.id
    uid = int(call.data.split('_', 1)[1])
    if not is_owner(chat_id) or uid not in guest_ids():
        expire_callback(call)
        return
    bot.answer_callback_query(call.id)
    sheets.reset_flow(chat_id)
    s = sheets.ensure_state(chat_id)
    debt = debt_line(chat_id, uid, read_debts([uid])[uid])
    sent = edit_or_send(call, t('clean_confirm', chat_id).format(debt=debt), inline_keyboard(
        [(t('clean_zero_label', chat_id), 'clean_zero'),
         (t('clean_rest_label', chat_id), 'clean_rest')],
        [(t('cancel_label', chat_id), 'flow_cancel')]))
    s['cleanup'] = {'uid': uid, 'msg_id': sent.message_id}


def run_cleanup(chat_id, dialog, balance):
    sheets.ensure_state(chat_id)['phase'] = state.PHASE_IDLE
    uid = dialog['uid']
    try:
        sheets.clean_guest_page(uid, balance, datetime.now().strftime('%d/%m/%Y'),
                                t('clean_row', chat_id))
    except Exception:
        log.exception('could not clean the page of %s', uid)
        bot.send_message(chat_id, t('clean_failed', chat_id))
        return
    show_main_menu(chat_id, '\n'.join([t('clean_done', chat_id),
                                       *debt_lines(chat_id, read_debts([uid]))]))


@bot.callback_query_handler(func=lambda call: call.data == 'clean_zero')
def clean_zero(call):
    chat_id = call.message.chat.id
    dialog = take_dialog(chat_id, 'cleanup', call)
    if not dialog:
        expire_callback(call)
        return
    bot.answer_callback_query(call.id)
    strip_keyboard(call)
    run_cleanup(chat_id, dialog, 0)


@bot.callback_query_handler(func=lambda call: call.data == 'clean_rest')
def clean_rest(call):
    ask_dialog_amount(call, 'cleanup', state.PHASE_CLEAN_BALANCE, 'clean_enter')


def handle_clean_balance(message, s):
    chat_id = message.chat.id
    balance = parse_amount(message.text)
    if balance is None:
        bot.send_message(chat_id, t('invalid_amount', chat_id))
        return
    clear_cancel_button(chat_id, s)
    dialog = take_dialog(chat_id, 'cleanup')
    if dialog:
        run_cleanup(chat_id, dialog, balance)


# ── Add-another / finish callbacks ────────────────────────────────────────────
@bot.callback_query_handler(func=lambda call: call.data == 'add_another')
def add_another(call):
    chat_id = call.message.chat.id
    s = sheets.ensure_state(chat_id)
    s['phase'] = state.PHASE_IDLE
    bot.answer_callback_query(call.id)
    # Go straight to category keyboard — user explicitly wants another expense
    edit_or_send(call, t('choose_category', chat_id), create_category_keyboard(chat_id))


@bot.callback_query_handler(func=lambda call: call.data == 'finish')
def finish(call):
    chat_id = call.message.chat.id
    s = sheets.ensure_state(chat_id)
    s['phase'] = state.PHASE_IDLE
    bot.answer_callback_query(call.id)
    strip_keyboard(call)
    show_main_menu(chat_id, t('data_saved', chat_id))


@bot.callback_query_handler(func=lambda call: call.data == 'flow_cancel')
def flow_cancel(call):
    chat_id = call.message.chat.id
    s = sheets.ensure_state(chat_id)
    s['cancel_msg_id'] = None
    sheets.reset_flow(chat_id)
    bot.answer_callback_query(call.id)
    strip_keyboard(call)
    show_main_menu(chat_id, t('cancelled', chat_id))


@bot.callback_query_handler(func=lambda call: call.data == 'undo_last')
def undo_last(call):
    chat_id = call.message.chat.id
    s = sheets.ensure_state(chat_id)
    removed = sheets.undo_last_commit(chat_id, s)
    if removed is None:
        expire_callback(call)
        return
    bot.answer_callback_query(call.id)
    strip_keyboard(call)
    notified, s['last_notified'] = s['last_notified'], None
    debts = read_debts(notified['guests']) if notified else {}
    show_main_menu(chat_id, '\n'.join([t('undo_done' if removed else 'undo_failed', chat_id),
                                       *debt_lines(chat_id, debts)]))
    if removed and notified:
        notify(chat_id, notified['uids'], 'notify_undo', debts)


# Must stay the last callback handler: catches buttons left over from older bot versions
@bot.callback_query_handler(func=lambda call: True)
def unknown_callback(call):
    expire_callback(call)


# ── Catch-all message handler ─────────────────────────────────────────────────
@bot.message_handler(func=lambda m: True)
def dispatch_message(message):
    chat_id = message.chat.id
    s = sheets.ensure_state(chat_id)
    text = message.text or ''

    # Main menu button routing — checked before phase logic
    if text in LANG_TOGGLE_LABELS:
        handle_language_toggle(message)
        return
    if text in NO_GUESTS_LABELS:
        handle_no_guests_toggle(message)
        return
    if text in ADD_EXPENSE_LABELS:
        handle_add_expense_button(message)
        return
    if text in MY_EXPENSES_LABELS:
        # Guests may still have the old keyboard with this button
        (handle_my_expenses if is_owner(chat_id) else handle_debts)(message)
        return
    if text in DEBTS_LABELS:
        handle_debts(message)
        return

    phase = s['phase']
    if phase == state.PHASE_AWAITING_NAME:
        handle_name_input(message, s)
    elif phase == state.PHASE_CAT_SELECTED:
        handle_amount_input(message, s)
    elif phase == state.PHASE_SETTLE_AMOUNT:
        handle_settle_amount(message, s)
    elif phase == state.PHASE_CLEAN_BALANCE:
        handle_clean_balance(message, s)
    elif sheets.get_user(chat_id):
        show_main_menu(chat_id, t('use_menu_hint', chat_id))
    else:
        bot.send_message(chat_id, t('please_register', chat_id))


def handle_name_input(message, s):
    chat_id = message.chat.id
    name = message.text.strip()
    if not name or len(name) > 32:
        bot.send_message(chat_id, t('invalid_name', chat_id))
        return
    lang = 'ru' if (message.from_user.language_code or '').startswith('ru') else 'en'
    safe_name = sheets.unique_sheet_name(name)
    sheets.register_new_user(chat_id, safe_name, lang)
    s['phase'] = state.PHASE_IDLE
    show_main_menu(chat_id, t('welcome_registered', chat_id).format(name=safe_name))


def parse_amount(text):
    """Amount rounded to cents, or None if the text is not a finite number."""
    try:
        amount = float((text or '').strip().replace(',', '.'))
    except ValueError:
        return None
    return round(amount, 2) if math.isfinite(amount) else None


def handle_amount_input(message, s):
    chat_id = message.chat.id
    parts = (message.text or '').split(None, 1)
    amount = parse_amount(parts[0]) if parts else None
    comment = parts[1].strip() if len(parts) > 1 else ''
    if amount is None or amount <= 0:
        bot.send_message(chat_id, t('invalid_amount', chat_id))
        return

    clear_cancel_button(chat_id, s)
    formatted_date = datetime.fromtimestamp(message.date).strftime('%d/%m/%Y')
    s['amount'] = amount
    s['comment'] = comment
    s['pending_row'] = {
        'date': formatted_date,
        'category': s['category'],
        'amount': amount,
        'comment': comment,
    }
    if is_owner(chat_id) and (state.settings['no_guests'] or len(registered_users) == 1):
        # Nobody to share with, save without asking
        sheets.commit_expense(chat_id, s)
        s['last_notified'] = None
        bot.send_message(chat_id,
                         f'{t("data_saved", chat_id)}\n{t("add_another_prompt", chat_id)}',
                         reply_markup=create_question_keyboard(chat_id))
        return

    s['phase'] = state.PHASE_SELECTING_SPLIT
    s['payer'] = chat_id
    s['split_with'] = (s['last_split'] & set(registered_users)) or {chat_id}
    sent = bot.send_message(chat_id, split_header(chat_id, s),
                            reply_markup=create_split_keyboard(chat_id, s))
    s['split_msg_id'] = sent.message_id


def handle_add_expense_button(message):
    chat_id = message.chat.id
    if not sheets.get_user(chat_id):
        bot.send_message(chat_id, t('please_register', chat_id))
        return
    clear_cancel_button(chat_id, sheets.ensure_state(chat_id))
    sheets.reset_flow(chat_id)
    bot.send_message(chat_id, t('choose_category', chat_id),
                     reply_markup=create_category_keyboard(chat_id))


def handle_my_expenses(message):
    chat_id = message.chat.id
    user = registered_users.get(chat_id)
    ws = sheets.get_user_sheet(chat_id)
    if not user or ws is None:
        bot.send_message(chat_id, t('please_register', chat_id))
        return
    try:
        all_data = ws.get_all_values()   # single API call
    except Exception:
        log.exception('could not read expenses of %s', chat_id)
        bot.send_message(chat_id, t('read_error', chat_id))
        return
    # Row index 1 (0-based) = row 2 in sheet = formula row
    formula_row = all_data[1] if len(all_data) > 1 else []
    total_rm  = formula_row[4] if len(formula_row) > 4 else '0'   # E2 = Total RM
    total_rub = formula_row[5] if len(formula_row) > 5 else '0'   # F2 = Total RUB
    # Data rows start at index 2 (row 3 in sheet)
    data_rows = [r for r in all_data[2:] if any(r)]

    now = datetime.now()
    month_total = 0.0
    by_category = {}
    for row in data_rows:
        try:
            day = datetime.strptime(row[0], '%d/%m/%Y')
            value = float(str(row[2]).replace(',', '.').replace('\xa0', '').replace(' ', ''))
        except (ValueError, IndexError):
            continue
        if (day.year, day.month) == (now.year, now.month):
            month_total += value
            cat = row[1] if len(row) > 1 else ''
            by_category[cat] = by_category.get(cat, 0.0) + value

    lines = []
    for row in data_rows[-5:]:
        date   = row[0] if len(row) > 0 else ''
        cat    = row[1] if len(row) > 1 else ''
        amount = row[2] if len(row) > 2 else ''
        comment_val = row[3] if len(row) > 3 else ''   # D = comment
        suffix = f' — {comment_val}' if comment_val else ''
        lines.append(f'{date} | {cat} | {amount} RM{suffix}')

    parts = [t('my_expenses_header', chat_id).format(total_rm=total_rm, total_rub=total_rub),
             '',
             t('month_summary', chat_id).format(total=fmt_amount(month_total))]
    for cat, value in sorted(by_category.items(), key=lambda kv: -kv[1]):
        parts.append(f'  {cat}: {fmt_amount(value)} RM')
    parts.append('')
    parts.append(t('last_entries', chat_id))
    parts.append('\n'.join(lines) if lines else t('no_expenses_yet', chat_id))
    bot.send_message(chat_id, '\n'.join(parts))


def handle_no_guests_toggle(message):
    chat_id = message.chat.id
    user = registered_users.get(chat_id)
    if not user or user['role'] != 'owner':
        bot.send_message(chat_id, t('not_authorized', chat_id))
        return
    no_guests = not state.settings['no_guests']
    sheets.set_setting('no_guests', no_guests)
    bot.send_message(chat_id, t('guests_off' if no_guests else 'guests_on', chat_id),
                     reply_markup=create_main_menu_keyboard(chat_id))


def handle_language_toggle(message):
    chat_id = message.chat.id
    user = registered_users.get(chat_id)
    if not user:
        return
    new_lang = 'ru' if user.get('language', 'en') == 'en' else 'en'
    user['language'] = new_lang
    try:
        users_ws = work_sheet.worksheet('Users')
        cell = users_ws.find(str(chat_id), in_column=1)
        if cell:
            users_ws.update_cell(cell.row, 4, new_lang)
    except Exception:
        pass
    key = 'lang_switched_ru' if new_lang == 'ru' else 'lang_switched_en'
    bot.send_message(chat_id, t(key, chat_id),
                     reply_markup=create_main_menu_keyboard(chat_id))


# ── Infrastructure ────────────────────────────────────────────────────────────
COMMAND_DESCRIPTIONS = {
    'start':       {'en': 'Start / show the menu',    'ru': 'Старт / главное меню'},
    'cancel':      {'en': 'Cancel the current entry', 'ru': 'Отменить текущий ввод'},
    'invite':      {'en': 'Create an invite QR (owners)',
                    'ru': 'Создать QR-приглашение (владельцы)'},
    'cleanguest':  {'en': 'Clean a guest page (owners)',
                    'ru': 'Очистить страницу гостя (владельцы)'},
    'reloadusers': {'en': 'Reload users and categories (owners)',
                    'ru': 'Перезагрузить пользователей и категории (владельцы)'},
}


def register_bot_commands():
    def cmds(names, lang):
        return [telebot.types.BotCommand(n, COMMAND_DESCRIPTIONS[n][lang])
                for n in names]
    try:
        bot.set_my_commands(cmds(['start', 'cancel'], 'en'))
        bot.set_my_commands(cmds(['start', 'cancel'], 'ru'), language_code='ru')
    except Exception:
        log.warning('could not register the public command menu')
    owner_names = ['start', 'cancel', 'invite', 'cleanguest', 'reloadusers']
    for uid in state.OWNER_IDS:
        try:
            bot.set_my_commands(cmds(owner_names, 'en'),
                                scope=telebot.types.BotCommandScopeChat(uid))
        except Exception:
            pass  # the owner has not talked to the bot yet


def run_bot():
    bot.infinity_polling()


def self_ping():
    url = os.environ.get('RENDER_EXTERNAL_URL')
    if not url:
        return
    while True:
        time.sleep(10 * 60)
        try:
            requests.get(url, timeout=10)
        except Exception:
            pass


flask_app = Flask(__name__)


@flask_app.route('/')
def home():
    return "Bot's working!"


if __name__ == '__main__':
    sheets.load_registered_users()
    sheets.load_settings()
    sheets.ensure_payer_column()
    sheets.start_retry_worker()
    register_bot_commands()

    threading.Thread(target=run_bot, daemon=True).start()
    threading.Thread(target=self_ping, daemon=True).start()

    port = int(os.environ.get('PORT', 5000))
    flask_app.run(host='0.0.0.0', port=port)
