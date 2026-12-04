# Tomo

Sistema web de identificação e gestão de uma biblioteca física por etiquetas NFC, construído a partir do documento "Planejamento do sistema Tomo". Roda no plano gratuito da Cloudflare (Pages, Pages Functions e D1), sem domínio próprio.

A publicação passo a passo está em [docs/PUBLICACAO.md](docs/PUBLICACAO.md). As decisões técnicas e as pendências estão em [docs/DECISOES.md](docs/DECISOES.md). As orientações sobre as etiquetas estão em [docs/ETIQUETAS.md](docs/ETIQUETAS.md).

## Estrutura

| Pasta | Conteúdo |
|---|---|
| `public/` | Interface (HTML, CSS e JavaScript sem etapa de compilação), fontes Fraunces e Atkinson Hyperlegible Next servidas localmente. |
| `functions/api/[[path]].js` | Ponto de entrada único da API, com verificação de sessão, CSRF e perfil em toda requisição. |
| `functions/lib/` | Rotas, autenticação, auditoria e regras de cada área (`handlers/`). |
| `migrations/` | Esquema do banco D1. |
| `scripts/criar-admin.mjs` | Cria o primeiro administrador. |
| `tests/api.test.mjs` | Testes de ponta a ponta da API (permissões, etiquetas, conferência, busca, mudança, auditoria, bloqueio de login, capas). |

## Desenvolvimento local

```bash
npm install
```

```bash
npm run banco:local
```

```bash
npm run criar-admin -- --local
```

```bash
npm run dev
```

O sistema fica em http://localhost:8788. Com o servidor rodando, os testes usam o administrador criado acima:

```bash
TOMO_ADMIN_EMAIL=seu@email TOMO_ADMIN_SENHA='sua senha' npm test
```
