from django import forms

from .models import LFGPost


class LFGPostForm(forms.ModelForm):
    class Meta:
        model = LFGPost
        fields = ['title', 'description', 'rank', 'region', 'playstyle']
        labels = {
            'rank': 'Rank (optional)',
            'region': 'Region (optional)',
            'playstyle': 'Playstyle (optional)',
        }
        widgets = {'description': forms.Textarea(attrs={'rows': 6})}