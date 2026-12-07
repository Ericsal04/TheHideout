from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe

from .forms import LFGPostForm
from .models import LFGPost


@require_safe
def home(request):
    return render(request, 'testApp/home.html')


@require_http_methods(['GET', 'POST'])
def register(request):
    if request.user.is_authenticated:
        return redirect('home')

    # Bind even an empty POST so required-field errors are displayed.
    form = UserCreationForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Your account is ready. Log in to TheHideout.')
        return redirect('login')

    return render(request, 'testApp/register.html', {'form': form})

@require_safe
def lfg_list(request):
    posts = LFGPost.objects.select_related('author')
    return render(request, 'testApp/lfg_list.html', {'posts': posts})


@require_safe
def lfg_detail(request, pk):
    post = get_object_or_404(LFGPost.objects.select_related('author'), pk=pk)
    return render(request, 'testApp/lfg_detail.html', {'post': post})


@login_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def lfg_create(request):
    form = LFGPostForm(request.POST if request.method == 'POST' else None)
    if form.is_valid():
        post = form.save(commit=False)
        post.author = request.user
        post.save()
        messages.success(request, 'Your LFG post was published.')
        return redirect('lfg_detail', pk=post.pk)

    return render(request, 'testApp/lfg_form.html', {
        'form': form,
        'heading': 'Create an LFG post',
        'submit_label': 'Publish post',
        'cancel_url': reverse('lfg_list'),
    })


@login_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def lfg_edit(request, pk):
    posts = LFGPost.objects.filter(author=request.user, pk=pk)
    post = get_object_or_404(posts)
    form = LFGPostForm(request.POST if request.method == 'POST' else None, instance=post)
    if form.is_valid():
        changes = form.cleaned_data.copy()
        if changes['discord_username'] is None:
            changes.pop('discord_username')
        # A direct update avoids re-creating a post deleted during this request.
        if not posts.update(**changes):
            raise Http404
        messages.success(request, 'Your LFG post was updated.')
        return redirect('lfg_detail', pk=pk)

    return render(request, 'testApp/lfg_form.html', {
        'form': form,
        'heading': 'Edit LFG post',
        'submit_label': 'Save changes',
        'cancel_url': reverse('lfg_detail', kwargs={'pk': pk}),
    })


@login_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def lfg_delete(request, pk):
    posts = LFGPost.objects.filter(author=request.user, pk=pk)
    if request.method == 'POST':
        deleted_count, _ = posts.delete()
        if not deleted_count:
            raise Http404
        messages.success(request, 'Your LFG post was deleted.')
        return redirect('lfg_list')

    post = get_object_or_404(posts)
    return render(request, 'testApp/lfg_confirm_delete.html', {'post': post})
