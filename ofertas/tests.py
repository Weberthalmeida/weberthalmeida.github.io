from unittest.mock import patch

import requests

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from . import ml_client, telegram_client
from .models import Envio, Nicho

OFERTA = {'id': 'MLB1', 'titulo': 'Fone', 'preco': '80.00', 'preco_original': '100.00',
          'desconto': 20, 'imagem': 'https://x/i.jpg', 'link': 'https://ml/p'}


class OfertasTests(TestCase):
    def setUp(self):
        self.nicho = Nicho.objects.create(nome='Eletrônicos', category_id='MLB1000')
        User.objects.create_user('eu', password='senha-forte-123')

    def test_exige_login(self):
        r = self.client.get(reverse('lista'))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/login/', r['Location'])

    def test_login_errado(self):
        r = self.client.post(reverse('login'), {'username': 'eu', 'password': 'x'})
        self.assertEqual(r.status_code, 200)

    @patch('ofertas.ml_client.buscar_ofertas', return_value=[dict(OFERTA)])
    def test_lista_por_nicho(self, _):
        self.client.force_login(User.objects.get(username='eu'))
        r = self.client.get(reverse('lista'), {'nicho': self.nicho.pk})
        self.assertContains(r, 'Fone')

    @patch('ofertas.telegram_client.enviar_oferta')
    @patch('ofertas.ml_client.buscar_ofertas', return_value=[dict(OFERTA)])
    def test_envio_grava_e_nao_duplica(self, _, tg):
        self.client.force_login(User.objects.get(username='eu'))
        dados = {'nicho': self.nicho.pk, 'item': ['MLB1']}
        self.client.post(reverse('enviar'), dados)
        self.client.post(reverse('enviar'), dados)
        self.assertEqual(Envio.objects.count(), 1)
        self.assertEqual(tg.call_count, 1)


class CorrecoesTests(TestCase):
    def setUp(self):
        self.nicho = Nicho.objects.create(nome='Eletrônicos', category_id='MLB1000')
        User.objects.create_user('eu', password='senha-forte-123')
        self.client.force_login(User.objects.get(username='eu'))

    def test_nicho_invalido_nao_quebra(self):
        for v in ['abc', '1.5', '', '999', '²']:
            self.assertEqual(self.client.get(reverse('lista'), {'nicho': v}).status_code, 200, v)
            r = self.client.post(reverse('enviar'), {'nicho': v, 'item': ['MLB1']})
            self.assertEqual(r.status_code, 302, v)

    @patch('ofertas.telegram_client.enviar_oferta')
    @patch('ofertas.ml_client.buscar_ofertas', return_value=[dict(OFERTA)])
    def test_falha_do_telegram_libera_reserva(self, _, tg):
        tg.side_effect = telegram_client.TelegramError('Telegram indisponível.')
        self.client.post(reverse('enviar'), {'nicho': self.nicho.pk, 'item': ['MLB1']})
        self.assertEqual(Envio.objects.count(), 0)

    @patch('ofertas.telegram_client.enviar_oferta')
    @patch('ofertas.ml_client.buscar_ofertas', return_value=[dict(OFERTA)])
    def test_item_ja_reservado_nao_reenvia(self, _, tg):
        Envio.objects.create(item_id='MLB1', titulo='Fone', preco='80.00')  # outra requisicao reservou
        self.client.post(reverse('enviar'), {'nicho': self.nicho.pk, 'item': ['MLB1']})
        tg.assert_not_called()

    @patch('ofertas.ml_client.buscar_ofertas', return_value=[dict(OFERTA)])
    def test_item_ausente_avisa(self, _):
        r = self.client.post(reverse('enviar'), {'nicho': self.nicho.pk, 'item': ['MLB999']}, follow=True)
        self.assertContains(r, 'não estão mais na lista')

    @patch('ofertas.telegram_client.requests.post')
    def test_erro_http_nao_vaza_token(self, post):
        resp = requests.Response()
        resp.status_code = 400
        resp.url = 'https://api.telegram.org/botSEGREDO/sendPhoto'
        post.return_value = resp
        with self.settings(TELEGRAM_BOT_TOKEN='SEGREDO', TELEGRAM_CHAT_ID='1'):
            with self.assertRaises(telegram_client.TelegramError) as c:
                telegram_client.enviar_oferta(dict(OFERTA, desconto=20))
        self.assertNotIn('SEGREDO', str(c.exception))

    @patch('ofertas.ml_client.requests.get')
    def test_item_mal_formado_nao_derruba_lista(self, get):
        get.return_value.json.return_value = {'results': [
            {'id': 'A', 'title': 'sem link', 'price': 8, 'original_price': 10},
            {'id': 'B', 'title': 'ok', 'price': 8, 'original_price': 10, 'permalink': 'https://ml/b'},
        ]}
        with self.settings(ML_APP_ID='x', ML_SECRET='y'), patch('ofertas.ml_client._token', return_value='t'):
            itens = ml_client.buscar_ofertas('MLB-teste', usar_cache=False)
        self.assertEqual([i['id'] for i in itens], ['B'])

    def test_login_bloqueia_apos_5_erros(self):
        self.client.logout()
        for _ in range(5):
            self.client.post(reverse('login'), {'username': 'eu', 'password': 'errada'})
        r = self.client.post(reverse('login'), {'username': 'eu', 'password': 'senha-forte-123'})
        self.assertEqual(r.status_code, 429)
