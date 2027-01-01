from state import registered_users

STRINGS = {
    # Registration
    'welcome_ask_name':    {'en': "Welcome! What's your name?",
                            'ru': 'Добро пожаловать! Как вас зовут?'},
    'welcome_registered':  {'en': 'Welcome, {name}!',
                            'ru': 'Добро пожаловать, {name}!'},
    'invalid_name':        {'en': 'Please enter a valid name (1–32 characters).',
                            'ru': 'Введите корректное имя (1–32 символа).'},
    # Category / amount
    'choose_category':     {'en': 'Choose the category:',
                            'ru': 'Выберите категорию:'},
    'enter_amount':        {'en': 'Category "{cat}" selected.\n'
                                  'Enter amount (RM), optionally followed by a comment.\n'
                                  'Example: "50 coffee"',
                            'ru': 'Категория "{cat}" выбрана.\n'
                                  'Введите сумму (RM), можно добавить комментарий.\n'
                                  'Пример: "50 кофе"'},
    'invalid_amount':      {'en': 'Please enter a valid number for the amount.',
                            'ru': 'Введите корректное число для суммы.'},
    # Split flow
    'split_header':        {'en': '{cat} · {amount} RM\nWho paid, and who is it for?',
                            'ru': '{cat} · {amount} RM\nКто платил и на кого делим?'},
    'payer_label':         {'en': '💳 Paid by: {name}', 'ru': '💳 Кто платил: {name}'},
    'payer_select':        {'en': 'Who paid?', 'ru': 'Кто платил?'},
    'save_label':          {'en': 'Save', 'ru': 'Сохранить'},
    'cancel_label':        {'en': 'Cancel', 'ru': 'Отмена'},
    'split_nobody':        {'en': 'Pick at least one person.',
                            'ru': 'Выберите хотя бы одного человека.'},
    'split_no_debt':       {'en': 'No debt here — nothing to save.',
                            'ru': 'Долга нет, записывать нечего.'},
    'split_result':        {'en': 'Saved: {total} RM, paid by {payer}\nShares: {shares} RM',
                            'ru': 'Сохранено: {total} RM, платил(а) {payer}\nДоли: {shares} RM'},
    # Debts
    'debt_you_owe':        {'en': '{name}: you owe {sum}', 'ru': '{name}: вы должны {sum}'},
    'debt_owes_you':       {'en': '{name}: owes you {sum}', 'ru': '{name}: вам должны {sum}'},
    'debt_name_zero':      {'en': '{name}: settled up', 'ru': '{name}: в расчёте'},
    'debt_guest_credit':   {'en': 'You are owed: {sum}', 'ru': 'Вам должны: {sum}'},
    'debt_guest_owes':     {'en': 'You owe: {sum}', 'ru': 'Вы должны: {sum}'},
    'debt_zero':           {'en': 'No debts.', 'ru': 'Долгов нет.'},
    'debt_later':          {'en': '{name}: the balance will update later',
                            'ru': '{name}: баланс обновится позже'},
    'settle_label':        {'en': 'Settle up: {name}', 'ru': 'Рассчитались: {name}'},
    'settle_paid_out':     {'en': '{name}: did you pay back {sum}?',
                            'ru': '{name}: вы отдали {sum}?'},
    'settle_received':     {'en': '{name}: did you receive {sum}?',
                            'ru': '{name}: вам вернули {sum}?'},
    'settle_all_label':    {'en': 'Yes, all of it', 'ru': 'Да, всё'},
    'settle_other_label':  {'en': 'Another amount', 'ru': 'Другая сумма'},
    'settle_enter':        {'en': 'Enter the amount in RM:', 'ru': 'Введите сумму в RM:'},
    'settle_row':          {'en': 'Settlement', 'ru': 'Расчёт'},
    'settle_done':         {'en': 'Settlement saved: {amount} RM',
                            'ru': 'Расчёт записан: {amount} RM'},
    # Notifications
    'notify_expense':      {'en': '{actor} added: {cat}, {total} RM, paid by {payer}',
                            'ru': 'Новая запись ({actor}): {cat}, {total} RM, платил(а) {payer}'},
    'notify_settle':       {'en': '{actor} recorded a settlement with {name}: {amount} RM',
                            'ru': 'Расчёт записан ({actor} — {name}): {amount} RM'},
    'notify_undo':         {'en': '{actor}: the last entry was removed',
                            'ru': '{actor}: последняя запись отменена'},
    # Guest page cleanup
    'clean_pick':          {'en': 'Whose page should be cleaned?', 'ru': 'Чью страницу очистить?'},
    'clean_no_guests':     {'en': 'There are no guests.', 'ru': 'Гостей нет.'},
    'clean_confirm':       {'en': '{debt}\n\nAll rows on this page will be deleted, Sheet1 stays '
                                  'as is. The bot cannot undo this. Start from what balance?',
                            'ru': '{debt}\n\nВсе строки на этой странице удалятся, Sheet1 не '
                                  'изменится. Отменить из бота нельзя. С какого остатка начать?'},
    'clean_zero_label':    {'en': 'From zero', 'ru': 'С нуля'},
    'clean_rest_label':    {'en': 'Enter a balance', 'ru': 'Ввести остаток'},
    'clean_enter':         {'en': 'Enter the balance in RM.\n-200 — you owe the guest 200\n'
                                  '200 — the guest owes you 200',
                            'ru': 'Введите остаток в RM.\n-200 — вы должны гостю 200\n'
                                  '200 — гость должен вам 200'},
    'clean_row':           {'en': 'Opening balance', 'ru': 'Остаток'},
    'clean_done':          {'en': 'Page cleaned.', 'ru': 'Страница очищена.'},
    'clean_failed':        {'en': 'Could not clean the page — please try again later.',
                            'ru': 'Не удалось очистить страницу — попробуйте позже.'},
    # Saving
    'data_saved':          {'en': 'Saved!', 'ru': 'Сохранено!'},
    'add_another_prompt':  {'en': 'Add another expense?', 'ru': 'Добавить ещё расход?'},
    'add_another_yes':     {'en': 'Yes', 'ru': 'Да'},
    'add_another_no':      {'en': 'No',  'ru': 'Нет'},
    # Admin
    'not_authorized':      {'en': 'Not authorized.',    'ru': 'Нет доступа.'},
    'users_reloaded':      {'en': 'Reloaded: {count} users, {cats} categories.',
                            'ru': 'Перезагружено: пользователей — {count}, категорий — {cats}.'},
    'please_register':     {'en': 'Please use /start to register.',
                            'ru': 'Используйте /start для регистрации.'},
    'use_menu_hint':       {'en': 'Use the menu below — tap "Add expenses" to log an expense.',
                            'ru': 'Используйте меню ниже — нажмите «Добавить расход», чтобы записать трату.'},
    'button_expired':      {'en': 'This button has expired.',
                            'ru': 'Эта кнопка устарела.'},
    'read_error':          {'en': 'Could not read your expenses — please try again later.',
                            'ru': 'Не удалось прочитать расходы — попробуйте позже.'},
    'cancelled':           {'en': 'Cancelled.', 'ru': 'Отменено.'},
    'undo_label':          {'en': '↩ Undo', 'ru': '↩ Отменить запись'},
    'undo_done':           {'en': 'Last expense removed.',
                            'ru': 'Последняя запись удалена.'},
    'undo_failed':         {'en': 'Could not undo — please remove the row in the sheet.',
                            'ru': 'Не удалось отменить — удалите строку в таблице.'},
    'invite_required':     {'en': 'This bot is invite-only. Ask the owner for an invite link or QR code.',
                            'ru': 'Бот доступен только по приглашению. Попросите у владельца ссылку или QR-код.'},
    'invite_created':      {'en': 'Invite (one-time, valid 24 h):\n{link}',
                            'ru': 'Приглашение (одноразовое, действует 24 ч):\n{link}'},
    # Main menu buttons
    'btn_add_expense':     {'en': 'Add expenses',    'ru': 'Добавить расход'},
    'btn_my_expenses':     {'en': 'My expenses',     'ru': 'Мои расходы'},
    'btn_debts':           {'en': 'Debts',           'ru': 'Расчёты'},
    # btn_lang_toggle shows the OPPOSITE language (what you will switch TO)
    'btn_lang_toggle':     {'en': '🇷🇺 RU',           'ru': '🇬🇧 EN'},
    # Owners only — checked means "no guests around, don't ask about splitting"
    'btn_no_guests':       {'en': 'No guests',        'ru': 'Без гостей'},
    'guests_off':          {'en': 'No guests — expenses are saved without asking who paid.',
                            'ru': 'Гостей нет — расходы сохраняются без вопроса, кто платил.'},
    'guests_on':           {'en': 'Guests are around — you will be asked who paid and how to split.',
                            'ru': 'Гости есть — бот будет спрашивать, кто платил и на кого делить.'},
    # My expenses summary
    'my_expenses_header':  {'en': 'Your expenses:\nTotal: {total_rm} RM (~{total_rub} RUB)',
                            'ru': 'Ваши расходы:\nИтого: {total_rm} RM (~{total_rub} RUB)'},
    'month_summary':       {'en': 'This month: {total} RM',
                            'ru': 'В этом месяце: {total} RM'},
    'last_entries':        {'en': 'Last 5 entries:',
                            'ru': 'Последние 5 записей:'},
    'no_expenses_yet':     {'en': 'No expenses yet.',  'ru': 'Расходов пока нет.'},
    # Language switch confirmations (always shown in the new language)
    'lang_switched_en':    {'en': 'Language set to English.',   'ru': 'Language set to English.'},
    'lang_switched_ru':    {'en': 'Язык изменён на русский.',   'ru': 'Язык изменён на русский.'},
}

CHECKED, UNCHECKED = '☑', '☐'

# Pre-computed label sets for fast matching in dispatch_message
ADD_EXPENSE_LABELS = {STRINGS['btn_add_expense']['en'], STRINGS['btn_add_expense']['ru']}
MY_EXPENSES_LABELS = {STRINGS['btn_my_expenses']['en'], STRINGS['btn_my_expenses']['ru']}
DEBTS_LABELS = {STRINGS['btn_debts']['en'], STRINGS['btn_debts']['ru']}
LANG_TOGGLE_LABELS = {STRINGS['btn_lang_toggle']['en'], STRINGS['btn_lang_toggle']['ru']}
# Both boxes in both languages — the label carries the state, so it changes as
# it is toggled and every variant has to be recognised on the way back.
NO_GUESTS_LABELS = {f'{box} {text}'
                    for box in (CHECKED, UNCHECKED)
                    for text in STRINGS['btn_no_guests'].values()}


def t(key, chat_id):
    """Return the localised string for key based on chat_id's language preference."""
    user = registered_users.get(chat_id)
    lang = user.get('language', 'en') if user else 'en'
    entry = STRINGS.get(key, {})
    return entry.get(lang) or entry.get('en', f'[{key}]')


def checkbox_label(key, chat_id, checked):
    """Localised button label prefixed with a checked or unchecked box."""
    return f'{CHECKED if checked else UNCHECKED} {t(key, chat_id)}'
