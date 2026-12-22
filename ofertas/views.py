import logging
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import ml_client, telegram_client
from .models import Envio, Nicho

log = logging.getLogger(__name__)


def _nicho(valor):
    """Nicho pelo id vindo da URL/POST; None se vazio, nao numerico ou inexistente."""
    if not (valor and valor.isascii() and valor.isdecimal()):
        return None
    return Nicho.objects.filter(pk=int(valor)).first()


def _volta(nicho):
    url = reverse('lista')
    return redirect(f'{url}?{urlencode({"nicho": nicho.pk})}' if nicho else url)


@login_required
def lista(request):
    nichos = Nicho.objects.all()
    nicho = _nicho(request.GET.get('nicho'))
    ofertas = []
    if nicho:
        try:
            ofertas = ml_client.buscar_ofertas(nicho.category_id)
        except ml_client.MLError as e:
            messages.error(request, str(e))
        enviados = set(Envio.objects.filter(item_id__in=[o['id'] for o in ofertas])
                       .values_list('item_id', flat=True))
        for o in ofertas:
            o['enviado'] = o['id'] in enviados
    return render(request, 'ofertas/lista.html', {'nichos': nichos, 'nicho': nicho, 'ofertas': ofertas})


@login_required
@require_POST
def enviar(request):
    nicho = _nicho(request.POST.get('nicho'))
    if not nicho:
        messages.warning(request, 'Escolha um nicho válido.')
        return redirect('lista')
    ids = set(request.POST.getlist('item'))
    if not ids:
        messages.warning(request, 'Selecione ao menos uma oferta.')
        return _volta(nicho)
    try:
        # sem cache: o preco divulgado no canal tem que ser o atual
        ofertas = ml_client.buscar_ofertas(nicho.category_id, usar_cache=False)
    except ml_client.MLError as e:
        messages.error(request, str(e))
        return _volta(nicho)
    ok = 0
    for o in ofertas:
        if o['id'] not in ids:
            continue
        ids.discard(o['id'])
        # reserva antes de enviar: o unique de item_id impede envio duplo em requisicoes simultaneas
        envio, criado = Envio.objects.get_or_create(
            item_id=o['id'], defaults={'titulo': o['titulo'][:300], 'preco': o['preco']})
        if not criado:
            messages.info(request, f"Já enviada antes: {o['titulo'][:50]}")
            continue
        try:
            telegram_client.enviar_oferta(o)
        except telegram_client.TelegramError as e:
            envio.delete()
            messages.error(request, f"Falha ao enviar {o['titulo'][:50]}: {e}")
            continue
        except Exception:
            envio.delete()
            raise
        ok += 1
    if ids:
        messages.warning(request, f'{len(ids)} oferta(s) não estão mais na lista e não foram enviadas.')
    if ok:
        messages.success(request, f'{ok} oferta(s) enviada(s) ao Telegram.')
    return _volta(nicho)
