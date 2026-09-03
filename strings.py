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
    'split_question':      {'en': 'Amount: {amount} RM. Split with others?',
                            'ru': 'Сумма: {amount} RM. Разделить с другими?'},
    'split_yes_label':     {'en': 'Yes, split',       'ru': 'Да, разделить'},
    'split_no_label':      {'en': 'No, just me',       'ru': 'Нет, только я'},
    'split_select':        {'en': 'Select who to split with:',
                            'ru': 'Выберите, с кем разделить:'},
    'split_confirm_label': {'en': 'Confirm split',     'ru': 'Подтвердить'},
    'split_cancel_label':  {'en': 'Cancel',            'ru': 'Отмена'},
    'no_other_users':      {'en': 'No other registered users to split with.',
                            'ru': 'Нет других зарегистрированных пользователей.'},
    'split_result':        {'en': 'Split {total} RM among {names}. Each share: {share} RM.',
                            'ru': 'Разделено {total} RM между {names}. Доля каждого: {share} RM.'},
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
    # btn_lang_toggle shows the OPPOSITE language (what you will switch TO)
    'btn_lang_toggle':     {'en': '🇷🇺 RU',           'ru': '🇬🇧 EN'},
    # Owners only — checked means "no guests around, don't ask about splitting"
    'btn_no_guests':       {'en': 'No guests',        'ru': 'Без гостей'},
    'guests_off':          {'en': 'No guests — expenses are saved without asking about splitting.',
                            'ru': 'Гостей нет — расходы сохраняются без вопроса о разделении.'},
    'guests_on':           {'en': 'Guests are around — you will be asked about splitting again.',
                            'ru': 'Гости есть — бот снова будет спрашивать о разделении.'},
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
