from datetime import date
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings

from core.models import Professor
from projeto.models import ColaboradorProjeto, Projeto, ProjetoTag, Tag

CACHE_LOCMEM = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
    }
}


def _professor(nome='Prof Teste', email='prof@teste.com'):
    return Professor.objects.create(
        nome=nome, email=email, lattes='http://lattes.cnpq.br/0'
    )


def _projeto(coordenador, titulo='Projeto Teste'):
    return Projeto.objects.create(
        titulo=titulo,
        descricao='Descrição de teste',
        inicio=date(2024, 1, 1),
        fim=date(2024, 12, 31),
        aprovado=True,
        coordenador=coordenador,
    )


@override_settings(CACHES=CACHE_LOCMEM)
class ListarCacheTests(TestCase):
    """Testa o cache manual da view listar (chave 'all_projetos', TTL 45s)."""

    def setUp(self):
        cache.clear()
        self.projeto = _projeto(_professor())

    # --- cache miss ---

    def test_miss_popula_chave_all_projetos(self):
        self.assertIsNone(cache.get('all_projetos'))
        self.client.get('/projeto/')
        self.assertIsNotNone(cache.get('all_projetos'))

    def test_miss_retorna_lista_com_projetos(self):
        response = self.client.get('/projeto/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Projeto Teste')

    # --- cache hit ---

    def test_hit_nao_consulta_banco(self):
        self.client.get('/projeto/')  # miss — popula o cache
        with patch('projeto.views.Projeto.objects') as mock_mgr:
            self.client.get('/projeto/')  # hit — não deve chamar o banco
            mock_mgr.all.assert_not_called()

    def test_hit_retorna_os_mesmos_dados(self):
        self.client.get('/projeto/')
        dados_apos_miss = list(cache.get('all_projetos'))
        self.client.get('/projeto/')
        dados_apos_hit = list(cache.get('all_projetos'))
        self.assertEqual(dados_apos_miss, dados_apos_hit)

    # --- invalidação manual ---

    def test_invalidacao_da_chave_causa_novo_miss(self):
        self.client.get('/projeto/')
        self.assertIsNotNone(cache.get('all_projetos'))

        cache.delete('all_projetos')
        self.assertIsNone(cache.get('all_projetos'))

        self.client.get('/projeto/')
        self.assertIsNotNone(cache.get('all_projetos'))


@override_settings(CACHES=CACHE_LOCMEM)
class ListarTagCacheTests(TestCase):
    """Testa o cache da view listar filtrada por tag (chave '{tag}_projetos', TTL 45s)."""

    def setUp(self):
        cache.clear()
        professor = _professor()
        self.projeto = _projeto(professor)
        self.tag = Tag.objects.create(tag='django')
        ProjetoTag.objects.create(projeto=self.projeto, tag=self.tag)

    def test_miss_popula_chave_da_tag(self):
        self.assertIsNone(cache.get('django_projetos'))
        self.client.get('/projeto/tag/django')
        self.assertIsNotNone(cache.get('django_projetos'))

    def test_hit_nao_consulta_banco(self):
        self.client.get('/projeto/tag/django')  # miss
        with patch('projeto.views.ProjetoTag.objects') as mock_mgr:
            self.client.get('/projeto/tag/django')  # hit
            mock_mgr.filter.assert_not_called()

    def test_tags_diferentes_possuem_chaves_independentes(self):
        tag2 = Tag.objects.create(tag='python')
        ProjetoTag.objects.create(projeto=self.projeto, tag=tag2)

        self.client.get('/projeto/tag/django')
        self.assertIsNotNone(cache.get('django_projetos'))
        self.assertIsNone(cache.get('python_projetos'))

        self.client.get('/projeto/tag/python')
        self.assertIsNotNone(cache.get('python_projetos'))


@override_settings(CACHES=CACHE_LOCMEM)
class ExibirCacheTests(TestCase):
    """Testa o cache manual da view exibir (chaves '{id}_projeto', '{id}_colab', '{id}_tags', TTL 45s)."""

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('testuser', password='testpass')
        professor = _professor()
        self.projeto = _projeto(professor)
        colab = _professor(nome='Colaborador', email='colab@teste.com')
        ColaboradorProjeto.objects.create(colaborador=colab, projeto=self.projeto)
        tag = Tag.objects.create(tag='cache')
        ProjetoTag.objects.create(projeto=self.projeto, tag=tag)
        self.client.login(username='testuser', password='testpass')

    def _url(self):
        return f'/projeto/{self.projeto.pk}'

    # --- cache miss ---

    def test_miss_popula_as_tres_chaves(self):
        pk = self.projeto.pk
        for chave in [f'{pk}_projeto', f'{pk}_colab', f'{pk}_tags']:
            self.assertIsNone(cache.get(chave))

        self.client.get(self._url())

        for chave in [f'{pk}_projeto', f'{pk}_colab', f'{pk}_tags']:
            self.assertIsNotNone(cache.get(chave))

    def test_miss_retorna_pagina_do_projeto(self):
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Projeto Teste')

    # --- cache hit ---

    def test_hit_nao_consulta_banco_para_projeto(self):
        self.client.get(self._url())  # miss
        with patch('projeto.views.get_object_or_404') as mock_get:
            self.client.get(self._url())  # hit
            mock_get.assert_not_called()

    def test_hit_nao_consulta_banco_para_colaboradores(self):
        self.client.get(self._url())  # miss
        with patch('projeto.views.ColaboradorProjeto.objects') as mock_mgr:
            self.client.get(self._url())  # hit
            mock_mgr.filter.assert_not_called()

    def test_hit_nao_consulta_banco_para_tags(self):
        self.client.get(self._url())  # miss
        with patch('projeto.views.ProjetoTag.objects') as mock_mgr:
            self.client.get(self._url())  # hit
            mock_mgr.filter.assert_not_called()

    # --- isolamento entre projetos ---

    def test_projetos_distintos_possuem_chaves_independentes(self):
        projeto2 = _projeto(_professor(nome='P2', email='p2@t.com'), titulo='Projeto 2')
        pk1, pk2 = self.projeto.pk, projeto2.pk

        self.client.get(f'/projeto/{pk1}')
        self.assertIsNotNone(cache.get(f'{pk1}_projeto'))
        self.assertIsNone(cache.get(f'{pk2}_projeto'))

    # --- autenticação ---

    def test_acesso_sem_login_redireciona_para_login(self):
        self.client.logout()
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 302)
        self.assertIn('/login', response['Location'])

    def test_acesso_sem_login_nao_popula_cache(self):
        self.client.logout()
        pk = self.projeto.pk
        self.client.get(self._url())
        self.assertIsNone(cache.get(f'{pk}_projeto'))
