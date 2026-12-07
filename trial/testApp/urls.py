from django.contrib.auth import views as auth_views
from django.urls import path

from . import profile_views, views


urlpatterns = [
    path('', views.home, name='home'),
    path('lfg/', views.lfg_list, name='lfg_list'),
    path('lfg/new/', views.lfg_create, name='lfg_create'),
    path('lfg/<int:pk>/', views.lfg_detail, name='lfg_detail'),
    path('lfg/<int:pk>/edit/', views.lfg_edit, name='lfg_edit'),
    path('lfg/<int:pk>/delete/', views.lfg_delete, name='lfg_delete'),
    path('players/<int:pk>/', profile_views.player_profile, name='player_profile'),
    path('accounts/steam/link/', profile_views.start_steam_link, name='start_steam_link'),
    path('accounts/steam/complete/', profile_views.complete_steam_link, name='complete_steam_link'),
    path('accounts/register/', views.register, name='register'),
    path(
        'accounts/login/',
        auth_views.LoginView.as_view(
            template_name='testApp/login.html',
            redirect_authenticated_user=True,
        ),
        name='login',
    ),
    path('accounts/logout/', auth_views.LogoutView.as_view(), name='logout'),
]