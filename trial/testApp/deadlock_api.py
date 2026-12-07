import json
from dataclasses import dataclass 
from http.client import HTTPException
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.core.cache import cache

from .steam_openid import steam_account_id

API_ROOT = 'https://api.deadlock-api.com/v1'
STATS_TTL = 300
ASSETS_TTL = 24 * 60 * 60
FAILURE_TTL = 30
RANK_DIVISIONS = ('', 'I', 'II', 'III', 'IV', 'V', 'VI')
CACHE_MISS = object()


@dataclass(frozen=True)
class ProfileHero:
    name: str
    image_url: str | None
    games_played: int


@dataclass(frozen=True)
class PlayerStats:
    games_played: int | None
    win_rate: float | None
    rank: str | None
    top_heroes: tuple[ProfileHero, ...] = ()


def _get_json(path, **query):
    url = f'{API_ROOT}{path}'
    if query:
        url += '?' + urlencode(query)
    request = Request(url, headers={'Accept': 'application/json', 'User-Agent': 'TheHideout/1.0'})
    with urlopen(request, timeout=5) as response:
        return json.load(response)


def _cached(key, timeout, load, *args):
    key = f'deadlock:{key}'
    result = cache.get(key, CACHE_MISS)
    if result is not CACHE_MISS:
        return result

    try:
        result = load(*args)
    except (OSError, HTTPException, ValueError):
        result = None
    cache.set(key, result, timeout=FAILURE_TTL if result is None else timeout)
    return result


def _hero_results(account_id):
    rows = _get_json(
        '/players/hero-stats', account_ids=account_id, game_mode='normal', match_mode='ranked,unranked',
    )
    if not isinstance(rows, list):
        raise ValueError('Invalid hero stats response')

    results = []
    for row in rows:
        if not isinstance(row, dict) or row.get('account_id') != account_id:
            raise ValueError('Invalid hero stats row')
        hero_id = row.get('hero_id')
        matches = row.get('matches_played')
        wins = row.get('wins')
        if (
            type(hero_id) is not int or hero_id < 0
            or type(matches) is not int or type(wins) is not int
            or not 0 <= wins <= matches
        ):
            raise ValueError('Invalid hero match totals')
        if matches:
            results.append((hero_id, matches, wins))
    return sorted(results, key=lambda row: (-row[1], row[0]))


def _hero_image(images):
    if isinstance(images, dict):
        for field in ('icon_hero_card_webp', 'icon_hero_card', 'icon_image_small_webp', 'icon_image_small'):
            url = images.get(field)
            if isinstance(url, str) and url.startswith('https://'):
                return url
    return None


def _hero_assets():
    heroes = _get_json('/assets/heroes')
    if not isinstance(heroes, list):
        raise ValueError('Invalid hero assets response')
    return {
        hero['id']: (hero['name'], _hero_image(hero.get('images')))
        for hero in heroes
        if isinstance(hero, dict) and type(hero.get('id')) is int and hero.get('name')
    }


def _rank_names():
    ranks = _get_json('/assets/ranks')
    if not isinstance(ranks, list):
        raise ValueError('Invalid rank assets response')
    return {
        rank['tier']: rank['name']
        for rank in ranks
        if isinstance(rank, dict) and type(rank.get('tier')) is int and rank.get('name')
    }


def _player_rank(account_id):
    row = _get_json(f'/players/{account_id}/rank')
    if not isinstance(row, dict):
        raise ValueError('Invalid player rank response')
    tier, division = row.get('rank'), row.get('subrank')
    if type(tier) is not int or tier < 0 or type(division) is not int or division < 0:
        raise ValueError('Invalid player rank')
    if not tier:
        return 'Unranked'

    names = _cached('ranks', ASSETS_TTL, _rank_names) or {}
    name = names.get(tier, f'Tier {tier}')
    if not division:
        return name
    division_label = RANK_DIVISIONS[division] if division < len(RANK_DIVISIONS) else str(division)
    return f'{name} {division_label}'


def get_player_stats(steam_id):
    account_id = steam_account_id(steam_id)
    if account_id is None:
        return PlayerStats(None, None, None)

    heroes = _cached(f'heroes:{account_id}', STATS_TTL, _hero_results, account_id)
    rank = _cached(f'rank:{account_id}', STATS_TTL, _player_rank, account_id)
    if heroes is None:
        return PlayerStats(None, None, rank)
    if not heroes:
        return PlayerStats(0, None, rank)

    games_played = sum(matches for _, matches, _ in heroes)
    wins = sum(wins for _, _, wins in heroes)
    assets = _cached('hero-assets', ASSETS_TTL, _hero_assets) or {}
    top_heroes = []
    for hero_id, matches, _ in heroes[:3]:
        name, image_url = assets.get(hero_id, (f'Hero {hero_id}', None))
        top_heroes.append(ProfileHero(name, image_url, matches))

    return PlayerStats(games_played, 100 * wins / games_played, rank, tuple(top_heroes))