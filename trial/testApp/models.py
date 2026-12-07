from django.conf import settings
from django.db import models

# Create your models here.
class LFGPost(models.Model):
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='lfg_posts',)
    title = models.CharField(max_length=100)
    description = models.TextField(max_length=2000)
    discord_username = models.CharField(max_length=32, blank=True, null=True)
    rank = models.CharField(max_length=50, blank = True)
    region = models.CharField(max_length=50, blank = True)
    playstyle = models.CharField(max_length=80, blank = True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']

    def __str__(self):
        return self.title


class SteamLink(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='steam_link',
    )
    steam_id = models.PositiveBigIntegerField(unique=True)