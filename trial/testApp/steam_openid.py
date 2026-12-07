import hashlib
import re 
import time
from datetime import datetime, timezone
from http.client import HTTPException
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.core.cache import cache

STEAM_OPENID_URL = 'https://steamcommunity.com/openid/login'
OPENID_NS = 'http://specs.openid.net/auth/2.0'
STEAM_ID64_BASE = 76561197960265728
LINK_TIMEOUT = 600

STEAM_IDENTITY = re.compile(r'https?://steamcommunity.com/openid/id/([0-9]{17})')
SIGNED_FIELDS = {'op_endpoint', 'claimed_id', 'identity', 'return_to', 'response_nonce', 'assoc_handle'}


class SteamUnavailable(Exception):
    pass


def steam_account_id(steam_id):
    account_id = steam_id - STEAM_ID64_BASE
    return account_id if 0 < account_id <= 0xFFFFFFFF else None


def login_url(return_to, realm):
    params = {
        'openid.ns': OPENID_NS,
        'openid.mode': 'checkid_setup',
        'openid.return_to': return_to,
        'openid.realm': realm,
        'openid.identity': f'{OPENID_NS}/identifier_select',
        'openid.claimed_id': f'{OPENID_NS}/identifier_select',
    }
    return f'{STEAM_OPENID_URL}?{urlencode(params)}'


def _nonce_is_fresh(nonce):
    if not 20 <= len(nonce) <= 255 or not nonce.isascii():
        return False
    try:
        timestamp = datetime.strptime(nonce[:20], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    except ValueError:
        return False
    return -60 <= time.time() - timestamp.timestamp() <= LINK_TIMEOUT


def verify_response(query, return_to):
    fields = {}
    for key, values in query.lists():
        if key.startswith('openid.'):
            if len(values) != 1:
                return None
            fields[key] = values[0]

    claimed_id = fields.get('openid.claimed_id', '')
    identity = STEAM_IDENTITY.fullmatch(claimed_id)
    nonce = fields.get('openid.response_nonce', '')
    signed = set(fields.get('openid.signed', '').split(','))
    if (
        fields.get('openid.ns') != OPENID_NS
        or fields.get('openid.mode') != 'id_res'
        or fields.get('openid.op_endpoint') != STEAM_OPENID_URL
        or fields.get('openid.return_to') != return_to
        or not identity
        or fields.get('openid.identity') != claimed_id
        or not SIGNED_FIELDS.issubset(signed)
        or not fields.get('openid.assoc_handle')
        or not fields.get('openid.sig')
        or not _nonce_is_fresh(nonce)
    ):
        return None

    steam_id = int(identity[1])
    if steam_account_id(steam_id) is None:
        return None

    fields['openid.mode'] = 'check_authentication'
    request = Request(STEAM_OPENID_URL, data=urlencode(fields).encode('ascii'), method='POST')
    try:
        with urlopen(request, timeout=5) as response:
            lines = response.read(4096).decode('utf-8').splitlines()
    except (OSError, HTTPException, UnicodeError) as error:
        raise SteamUnavailable from error

    verification = dict(line.split(':', 1) for line in lines if ':' in line)
    if verification.get('ns') != OPENID_NS or verification.get('is_valid') != 'true':
        return None

    nonce_key = hashlib.sha256(nonce.encode('ascii')).hexdigest()
    if not cache.add(f'steam-openid:nonce:{nonce_key}', True, timeout=LINK_TIMEOUT + 60):
        return None
    return steam_id
