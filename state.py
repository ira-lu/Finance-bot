import os

# ── Phase constants ───────────────────────────────────────────────────────────
PHASE_UNREGISTERED    = 'unregistered'
PHASE_AWAITING_NAME   = 'awaiting_name'
PHASE_IDLE            = 'idle'
PHASE_CAT_SELECTED    = 'category_selected'
PHASE_SELECTING_SPLIT = 'selecting_split'
PHASE_SETTLE_AMOUNT   = 'settle_amount'
PHASE_CLEAN_BALANCE   = 'clean_balance'

# ── Shared mutable state ──────────────────────────────────────────────────────
user_states = {}       # {chat_id: {phase, category, amount, comment, split_with, payer, pending_row, ...}}
registered_users = {}  # {chat_id: {name, role, sheet_id, language}}

# Owner-toggled, stored in the Settings tab. no_guests means nobody outside the
# owners is spending right now, so owners skip the payer/split screen.
# require_invite gates registration behind a one-time code from /invite.
settings = {'no_guests': True, 'require_invite': True}

# One-time invite codes for the QR registration flow: {code: created_at}
invites = {}

# ── Owner IDs ─────────────────────────────────────────────────────────────────
_raw = os.environ.get('OWNER_IDS', '')
OWNER_IDS = set(int(x.strip()) for x in _raw.split(',') if x.strip())
