# Plano de Testes — Validação do Cache no SGC

## O que é Cache?

Cache é uma camada de armazenamento temporário que guarda o resultado de operações custosas (como consultas ao banco de dados) para que requisições futuras sejam atendidas mais rapidamente, sem repetir o trabalho já feito.

Neste projeto, o Django utiliza o **Memcached** como backend de cache, configurado em `sgc/sgc/settings.py`:

```python
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.memcached.MemcachedCache',
        'LOCATION': '127.0.0.1:11211',
    }
}
```

---

## Cache Miss e Cache Hit

### Cache Miss

Ocorre quando o dado solicitado **não está presente** no cache. Nesse caso, o sistema precisa buscar a informação na fonte original (banco de dados), retornar a resposta e, em seguida, armazenar o resultado no cache para as próximas requisições.

```
Requisição → Cache → MISS → Banco de Dados → Resposta → Armazena no Cache
```

No código do projeto, um cache miss acontece quando `cache.get()` retorna `None`:

```python
# sgc/projeto/views.py
projetos = cache.get("all_projetos")
if not projetos:                          # <-- CACHE MISS
    projetos = Projeto.objects.all()      # consulta o banco
    cache.set("all_projetos", projetos, 45)
```

**Consequência:** maior tempo de resposta, pois envolve consulta ao banco.

---

### Cache Hit

Ocorre quando o dado solicitado **está presente** no cache e pode ser retornado diretamente, sem nenhuma consulta ao banco de dados.

```
Requisição → Cache → HIT → Resposta (imediata)
```

No código do projeto, um cache hit é identificado pela mensagem impressa no console:

```python
else:
    print("usou o cache")   # <-- CACHE HIT
```

**Consequência:** menor tempo de resposta e menor carga no banco de dados.

---

### Ciclo de vida resumido

```
1ª requisição   →  MISS  →  banco consultado  →  dado armazenado no cache
2ª requisição   →  HIT   →  dado retornado do cache (sem banco)
...
Após 45s (TTL)  →  MISS  →  banco consultado novamente
```

---

## Como o Cache está Implementado no Projeto

O projeto utiliza dois mecanismos de cache:

| Mecanismo | Local | Chaves | TTL |
|---|---|---|---|
| `cache.get` / `cache.set` manual | `projeto/views.py` | `all_projetos`, `{tag}_projetos`, `{id}_projeto`, `{id}_colab`, `{id}_tags` | 45 segundos |
| `@cache_page` (decorator) | `api/views.py` | Por URL | 86400s (24h) |

---

## Pré-requisitos para os Testes

1. Subir o container do Memcached:
```bash
cd docker && docker-compose up -d
```

2. Aplicar as migrations e iniciar o servidor:
```bash
cd sgc
python manage.py migrate
python manage.py runserver
```

3. Criar um superusuário e cadastrar ao menos um `Projeto` via `/admin`.

---

## Casos de Teste

### Grupo 1 — Views HTML (`projeto/views.py`, cache manual)

#### TC-01 — Cache Miss na listagem geral

**Objetivo:** verificar que a primeira requisição consulta o banco e popula o cache.

1. Reinicie o Memcached para garantir cache limpo.
2. Acesse `GET http://127.0.0.1:8000/projetos/`.
3. Observe o console do servidor Django.

**Resultado esperado:**
- Nenhuma mensagem de `usou o cache` no console.
- A lista de projetos é retornada normalmente.
- A chave `all_projetos` é criada no Memcached.

---

#### TC-02 — Cache Hit na listagem geral

**Objetivo:** verificar que a segunda requisição usa o cache.

1. (na sequência do TC-01) Acesse `GET http://127.0.0.1:8000/projetos/` novamente dentro de 45 segundos.
2. Observe o console.

**Resultado esperado:**
- Console imprime `usou o cache`.
- Tempo de resposta menor do que no TC-01.

---

#### TC-03 — Expiração do cache (TTL = 45s)

**Objetivo:** confirmar que o cache expira corretamente após o TTL.

1. Acesse `GET /projetos/`.
2. Aguarde **46 segundos**.
3. Acesse `GET /projetos/` novamente.

**Resultado esperado:**
- Nenhuma mensagem de `usou o cache` — novo cache miss ocorre.
- Banco é consultado novamente.

---

#### TC-04 — Cache Miss e Hit na listagem por tag

**Objetivo:** verificar o cache com chave dinâmica por tag.

1. Acesse `GET /projetos/tag/<nome_da_tag>/`.
2. **Resultado esperado (1ª vez):** banco consultado, chave `{nome_da_tag}_projetos` criada.
3. Acesse a mesma URL novamente dentro de 45s.
4. **Resultado esperado (2ª vez):** console imprime `usou o cache`.

---

#### TC-05 — Cache no detalhe do projeto

**Objetivo:** verificar que as três chaves do detalhe são populadas no cache.

1. Faça login e acesse `GET /projetos/<id>/`.
2. **Resultado esperado (1ª vez):** banco consultado para projeto, colaboradores e tags (3 consultas); chaves `{id}_projeto`, `{id}_colab` e `{id}_tags` criadas.
3. Acesse novamente dentro de 45s.
4. **Resultado esperado (2ª vez):** `usou o cache` impresso **3 vezes** no console.

---

### Grupo 2 — API REST (`api/views.py`, `@cache_page`)

#### TC-06 — Cache Miss na API de listagem

**Objetivo:** verificar o primeiro acesso à API.

1. Limpe o cache.
2. `GET http://127.0.0.1:8000/api/projetos/`

**Resultado esperado:**
- Status 200 com lista de projetos.
- Banco consultado.

---

#### TC-07 — Cache Hit na API de listagem

**Objetivo:** confirmar que requisições seguintes são atendidas pelo cache por até 24h.

1. (após TC-06) Repita `GET /api/projetos/`.

**Resultado esperado:**
- Mesma resposta retornada.
- Header `Age` presente na resposta HTTP (indica tempo em segundos desde que o cache foi populado).

---

#### TC-08 — Cache no detalhe da API (autenticado)

**Objetivo:** verificar o cache no endpoint de detalhe protegido por autenticação.

1. Obtenha um token JWT:
```bash
curl -X POST http://127.0.0.1:8000/api/token/ \
  -H "Content-Type: application/json" \
  -d '{"username": "seu_usuario", "password": "sua_senha"}'
```

2. Acesse o detalhe do projeto:
```bash
curl http://127.0.0.1:8000/api/projetos/1 \
  -H "Authorization: Bearer <access_token>"
```

**Resultado esperado (1ª vez):** status 200, dados do projeto retornados, cache populado.

**Resultado esperado (2ª vez, mesma URL dentro de 24h):** mesma resposta, servida do cache.

---

#### TC-09 — Acesso não autenticado ao detalhe

**Objetivo:** verificar que o endpoint protegido rejeita acesso sem token.

1. `GET /api/projetos/1` sem header de autenticação.

**Resultado esperado:** status `401 Unauthorized` ou `403 Forbidden`.

> **Atenção:** o decorator `@cache_page` armazena por URL, sem considerar o usuário. Em endpoints autenticados, isso pode fazer com que a resposta de um usuário seja entregue a outro. Recomenda-se o uso de `@vary_on_headers('Authorization')` para isolar o cache por token.

---

### Grupo 3 — Casos de Borda

#### TC-10 — Invalidação manual de cache

**Objetivo:** confirmar que deletar a chave manualmente força um novo cache miss.

Execute no shell do Django (`python manage.py shell`):

```python
from django.core.cache import cache
cache.delete("all_projetos")
```

Acesse `GET /projetos/` em seguida.

**Resultado esperado:** cache miss; banco consultado; cache populado novamente.

---

#### TC-11 — Memcached indisponível

**Objetivo:** verificar o comportamento da aplicação quando o Memcached está fora do ar.

1. Pare o container do Memcached.
2. Acesse `GET /projetos/`.

**Resultado esperado:** a aplicação continua funcionando, consultando o banco diretamente, sem retornar erro 500.

---

### Grupo 4 — Teste de Carga com JMeter

Para medir o impacto do cache na performance, utilize o plano de testes JMeter já presente no repositório (veja a seção a seguir).

**Procedimento:**

1. Execute o plano com o cache **frio** (Memcached recém-reiniciado) e anote a latência média.
2. Execute novamente com o cache **quente** (dados já armazenados).
3. Compare os resultados.

**Resultado esperado:**
- Latência média menor na 2ª execução.
- Throughput (requisições/segundo) maior com cache quente.

---

## O que é o JMeter?

O **Apache JMeter** é uma ferramenta open source desenvolvida em Java para testes de carga e performance de aplicações. Ele permite simular múltiplos usuários acessando um sistema simultaneamente e medir métricas como tempo de resposta, throughput e taxa de erros.

No contexto deste projeto, o JMeter é utilizado para comparar o desempenho das rotas da API com e sem cache, evidenciando o ganho de performance que o Memcached proporciona ao evitar consultas repetidas ao banco de dados.

O arquivo de plano de testes do projeto está disponível no repositório:

[Cache-API.jmx](https://github.com/rodrigoclira/django-cache/blob/main/Cache-API.jmx)
