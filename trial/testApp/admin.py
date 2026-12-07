from django.contrib import admin

from .models import LFGPost


@admin.register(LFGPost)
class LFGPostAdmin(admin.ModelAdmin):
    list_display = ('title', 'author', 'rank', 'region', 'playstyle', 'created_at')
    list_filter = ('created_at',)
    search_fields = ('title', 'description', 'author__username')