from datetime import date

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from core.models import Professor
from projeto.models import Projeto

CACHE_LOCMEM = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
    }
}


def _professor():
    return Professor.objects.create(
        nome='Prof API', email='prof@api.com', lattes='http://lattes.cnpq.br/0'
    )


def _projeto(coordenador, titulo='Projeto API'):
    return Projeto.objects.create(
        titulo=titulo,
        descricao='Descrição via API',
        inicio=date(2024, 1, 1),
        fim=date(2024, 12, 31),
        aprovado=True,
        coordenador=coordenador,
    )


@override_settings(CACHES=CACHE_LOCMEM)
class ProjetoListViewCacheTests(APITestCase):
    """Testa o cache da ProjetoListView (cache_page 24h, sem autenticação)."""

    def setUp(self):
        cache.clear()
        self.projeto = _projeto(_professor())

    def test_miss_retorna_200(self):
        response = self.client.get('/api/projetos/')
        self.assertEqual(response.status_code, 200)

    def test_miss_retorna_lista_de_projetos(self):
        response = self.client.get('/api/projetos/')
        dados = response.json()
        self.assertEqual(len(dados), 1)
        self.assertEqual(dados[0]['titulo'], 'Projeto API')

    def test_hit_retorna_os_mesmos_dados(self):
        r1 = self.client.get('/api/projetos/')
        r2 = self.client.get('/api/projetos/')
        self.assertEqual(r1.json(), r2.json())

    def test_hit_retorna_200(self):
        self.client.get('/api/projetos/')  # miss
        response = self.client.get('/api/projetos/')  # hit
        self.assertEqual(response.status_code, 200)

    def test_resposta_contem_campo_titulo(self):
        response = self.client.get('/api/projetos/')
        self.assertIn('titulo', response.json()[0])

    def test_resposta_contem_campo_pk(self):
        response = self.client.get('/api/projetos/')
        self.assertIn('pk', response.json()[0])


@override_settings(CACHES=CACHE_LOCMEM)
class ProjetoDetailViewCacheTests(APITestCase):
    """Testa o cache da ProjetoDetailView (cache_page 24h, requer autenticação)."""

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('apiuser', password='apipass')
        self.projeto = _projeto(_professor())

    def _url(self):
        return f'/api/projetos/{self.projeto.pk}'

    # --- autenticação ---

    def test_acesso_sem_autenticacao_retorna_401_ou_403(self):
        response = self.client.get(self._url())
        self.assertIn(response.status_code, [401, 403])

    def test_acesso_autenticado_retorna_200(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 200)

    # --- dados ---

    def test_miss_retorna_dados_corretos(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self._url())
        dados = response.json()
        self.assertEqual(dados['titulo'], 'Projeto API')
        self.assertEqual(dados['descricao'], 'Descrição via API')
        self.assertTrue(dados['aprovado'])

    def test_resposta_contem_dados_do_coordenador(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self._url())
        self.assertIn('coordenador', response.json())

    # --- cache hit ---

    def test_hit_retorna_os_mesmos_dados(self):
        self.client.force_authenticate(user=self.user)
        r1 = self.client.get(self._url())
        r2 = self.client.get(self._url())
        self.assertEqual(r1.json(), r2.json())

    def test_hit_retorna_200(self):
        self.client.force_authenticate(user=self.user)
        self.client.get(self._url())  # miss
        response = self.client.get(self._url())  # hit
        self.assertEqual(response.status_code, 200)

    # --- projetos distintos ---

    def test_projetos_distintos_retornam_dados_corretos(self):
        projeto2 = _projeto(_professor(), titulo='Projeto 2')
        self.client.force_authenticate(user=self.user)

        r1 = self.client.get(f'/api/projetos/{self.projeto.pk}')
        r2 = self.client.get(f'/api/projetos/{projeto2.pk}')

        self.assertEqual(r1.json()['titulo'], 'Projeto API')
        self.assertEqual(r2.json()['titulo'], 'Projeto 2')
