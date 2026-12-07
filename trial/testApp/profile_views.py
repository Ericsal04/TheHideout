import secrets
import time
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.crypto import constant_time_compare
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_safe

from . import steam_openid
from .deadlock_api import get_player_stats
from .models import SteamLink


STEAM_LINK_SESSION = 'steam_link_request'


@require_safe
def player_profile(request, pk):
    players = get_user_model().objects.select_related('steam_link')
    player = get_object_or_404(players, pk=pk)
    steam_link = getattr(player, 'steam_link', None)
    return render(request, 'testApp/player_profile.html', {
        'player': player,
        'is_owner': request.user.pk == player.pk,
        'steam_linked': steam_link is not None,
        'stats': get_player_stats(steam_link.steam_id) if steam_link else None,
    })


@login_required
@require_POST
def start_steam_link(request):
    state = secrets.token_urlsafe(32)
    callback = request.build_absolute_uri(reverse('complete_steam_link'))
    return_to = callback + '?' + urlencode({'state': state})
    request.session[STEAM_LINK_SESSION] = {
        'user_id': str(request.user.pk),
        'state': state,
        'return_to': return_to,
        'expires_at': time.time() + steam_openid.LINK_TIMEOUT,
    }
    return redirect(steam_openid.login_url(return_to, request.build_absolute_uri('/')))


@never_cache
@login_required
@require_GET
def complete_steam_link(request):
    link_request = request.session.get(STEAM_LINK_SESSION)
    states = request.GET.getlist('state')
    profile = reverse('player_profile', args=[request.user.pk])
    if (
        not link_request or link_request['user_id'] != str(request.user.pk)
        or link_request['expires_at'] < time.time() or len(states) != 1
        or not constant_time_compare(states[0], link_request['state'])
        or request.build_absolute_uri(request.path) != link_request['return_to'].partition('?')[0]
    ):
        messages.error(request, 'This Steam link request is invalid or expired. Start again from your profile.')
        return redirect(profile)

    request.session.pop(STEAM_LINK_SESSION)
    if request.GET.get('openid.mode') == 'cancel':
        messages.info(request, 'Steam linking was canceled.')
        return redirect(profile)

    try:
        steam_id = steam_openid.verify_response(request.GET, link_request['return_to'])
    except steam_openid.SteamUnavailable:
        messages.error(request, 'Steam is temporarily unavailable. Try linking again in a moment.')
        return redirect(profile)
    if steam_id is None:
        messages.error(request, 'Steam could not verify this sign-in. Try linking again.')
        return redirect(profile)

    try:
        SteamLink.objects.update_or_create(user=request.user, defaults={'steam_id': steam_id})
    except IntegrityError:
        if not SteamLink.objects.filter(steam_id=steam_id).exclude(user=request.user).exists():
            raise
        messages.error(request, 'This Steam account is already linked to another TheHideout account.')
    else:
        messages.success(request, 'Your Steam account is linked.')
    return redirect(profile)