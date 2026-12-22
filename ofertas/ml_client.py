import logging
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.core.cache import cache

API = 'https://api.mercadolibre.com'
TIMEOUT = 15
log = logging.getLogger(__name__)


class MLError(Exception):
    """Falha ao falar com o Mercado Livre; a mensagem e segura para mostrar ao usuario."""


def _token():
    tok = cache.get('ml_token')
    if tok:
        return tok
    try:
        r = requests.post(f'{API}/oauth/token', data={
            'grant_type': 'client_credentials',
            'client_id': settings.ML_APP_ID,
            'client_secret': settings.ML_SECRET,
        }, timeout=TIMEOUT)
        r.raise_for_status()
        d = r.json()
        tok = d['access_token']
    except (requests.RequestException, ValueError, KeyError) as e:
        log.warning('Token do ML falhou: %s', type(e).__name__)
        raise MLError('Não foi possível autenticar no Mercado Livre. Confira as credenciais.') from None
    cache.set('ml_token', tok, max(d.get('expires_in', 3600) - 60, 60))
    return tok


def link_afiliado(permalink):
    # shortcut: parametros de tracking assumidos; confirmar formato do programa de afiliados.
    if not settings.ML_AFFILIATE_ID:
        return permalink
    sep = '&' if '?' in permalink else '?'
    return permalink + sep + urlencode({'matt_tool': settings.ML_AFFILIATE_ID})


def _parse_item(x):
    orig, preco = x.get('original_price'), x.get('price')
    if not orig or not preco or orig <= preco:
        return None
    return {
        'id': x['id'],
        'titulo': x['title'],
        'preco': str(Decimal(str(preco)).quantize(Decimal('0.01'))),
        'preco_original': str(Decimal(str(orig)).quantize(Decimal('0.01'))),
        'desconto': round((1 - preco / orig) * 100),
        'imagem': (x.get('thumbnail') or '').replace('http://', 'https://'),
        'link': link_afiliado(x['permalink']),
    }


def buscar_ofertas(category_id, limit=50, usar_cache=True):
    """Itens da categoria que tem desconto (original_price > price)."""
    key = f'ofertas:{category_id}:{limit}'
    itens = cache.get(key) if usar_cache else None
    if itens is None:
        if not (settings.ML_APP_ID and settings.ML_SECRET):
            raise MLError('Credenciais do Mercado Livre não configuradas.')
        try:
            r = requests.get(f'{API}/sites/MLB/search', params={
                'category': category_id, 'limit': limit, 'sort': 'relevance',
            }, headers={'Authorization': f'Bearer {_token()}'}, timeout=TIMEOUT)
            r.raise_for_status()
            resultados = r.json().get('results', [])
        except (requests.RequestException, ValueError) as e:
            log.warning('Busca no ML falhou (categoria %s): %s', category_id, type(e).__name__)
            raise MLError('Mercado Livre indisponível ou categoria inválida. Tente de novo.') from None
        itens = []
        for x in resultados:
            try:
                item = _parse_item(x)
            except (KeyError, TypeError, ValueError, ArithmeticError):  # item mal formado: pula so ele
                log.warning('Item do ML ignorado (formato inesperado): %s', x.get('id') if isinstance(x, dict) else '?')
                continue
            if item:
                itens.append(item)
        itens.sort(key=lambda i: -i['desconto'])
        cache.set(key, itens, 300)
    return itens
