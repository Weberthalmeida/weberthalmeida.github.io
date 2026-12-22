import html
import logging

import requests
from django.conf import settings

log = logging.getLogger(__name__)
TIMEOUT = 15


class TelegramError(Exception):
    """Falha no envio; a mensagem nao contem a URL (que traz o token do bot)."""


def _brl(v):
    return 'R$ ' + f'{float(v):,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def enviar_oferta(item):
    if not (settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID):
        raise TelegramError('Telegram não configurado.')
    legenda = (
        f"🔥 <b>{html.escape(item['titulo'][:200])}</b>\n\n"
        f"<s>{_brl(item['preco_original'])}</s>\n"
        f"💰 <b>{_brl(item['preco'])}</b> ({item['desconto']}% OFF)\n\n"
        f"🛒 {html.escape(item['link'])}"
    )
    base = f'https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}'
    if item.get('imagem'):
        url, data = f'{base}/sendPhoto', {'photo': item['imagem'], 'caption': legenda}
    else:
        url, data = f'{base}/sendMessage', {'text': legenda}
    data.update(chat_id=settings.TELEGRAM_CHAT_ID, parse_mode='HTML')
    try:
        r = requests.post(url, data=data, timeout=TIMEOUT)
        r.raise_for_status()
    except requests.RequestException as e:
        status = getattr(e.response, 'status_code', None)
        log.warning('Telegram falhou: status=%s tipo=%s', status, type(e).__name__)
        raise TelegramError(f'Telegram recusou o envio (HTTP {status}).' if status
                            else 'Telegram indisponível.') from None
