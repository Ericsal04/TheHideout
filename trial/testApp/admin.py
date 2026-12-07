from django.contrib import admin

from .forms import LFGPostForm
from .models import LFGPost


@admin.register(LFGPost)
class LFGPostAdmin(admin.ModelAdmin):
    form = LFGPostForm
    fields = ('author', *LFGPostForm.Meta.fields)
    list_display = ('title', 'author', 'rank', 'region', 'playstyle', 'created_at')
    list_filter = ('created_at',)
    search_fields = ('title', 'description', 'author__username')