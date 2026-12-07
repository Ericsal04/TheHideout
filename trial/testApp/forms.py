from django import forms

from .models import LFGPost


class LFGPostForm(forms.ModelForm):
    discord_username = forms.RegexField(
        regex=r'\A@?(?!.*\.\.)[a-zA-Z0-9_.]{2,32}\Z',
        label='Discord username',
        max_length=33,
        required=False,
        strip=True,
        empty_value=None,
        help_text='Enter the username players can use to add you on Discord. It appears on your public post.',
        error_messages={
            'invalid': 'Use 2 to 32 letters, numbers, underscores, or periods. Keep periods separated.',
        },
        widget=forms.TextInput(attrs={'autocapitalize': 'none', 'spellcheck': 'false'}),
    )

    class Meta:
        model = LFGPost
        fields = ['title', 'description', 'discord_username', 'rank', 'region', 'playstyle']
        labels = {
            'rank': 'Rank (optional)',
            'region': 'Region (optional)',
            'playstyle': 'Playstyle (optional)',
        }
        widgets = {'description': forms.Textarea(attrs={'rows': 6})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['discord_username'].required = (
            self.instance.pk is None or bool(self.instance.discord_username)
        )

    def clean_discord_username(self):
        username = self.cleaned_data['discord_username']
        return username.removeprefix('@').lower() if username else None
