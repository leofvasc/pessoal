# Publicação do Tomo na Cloudflare

Este roteiro parte de um computador com o Node.js 20 ou superior instalado e de uma conta gratuita na Cloudflare. Todos os comandos são executados dentro da pasta `tomo`.

## Antes de começar: o endereço das etiquetas

O endereço do sistema será `NOME.pages.dev`, em que NOME é o valor de `name` no arquivo `wrangler.toml` (hoje, `tomo`). Esse endereço é gravado em cada etiqueta. Por isso:

1. Confirme o nome antes de publicar pela primeira vez. O nome "tomo" provavelmente já está em uso na Cloudflare; nesse caso ela acrescenta caracteres (por exemplo, `tomo-4xk.pages.dev`). Prefira um nome mais específico, como `tomo-biblioteca-leonardo`, e altere `name` no `wrangler.toml` antes do primeiro envio.
2. Depois de publicar, abra o painel da Cloudflare, em Workers e Pages, e anote o endereço definitivo que aparece no projeto. É esse que vale.
3. Grave uma única etiqueta de teste, leia com um Android e com um iPhone, e só então etiquete o acervo.
4. Nunca apague nem renomeie o projeto depois que houver etiquetas gravadas: todas deixariam de funcionar.
5. Se um dia mudar de hospedagem, mantenha o projeto pages.dev ativo apenas para redirecionar os links antigos.

## Passo a passo

1. Instale as dependências:

```bash
npm install
```

2. Entre na sua conta da Cloudflare (abre o navegador para autorizar):

```bash
npx wrangler login
```

3. Crie o banco de dados:

```bash
npx wrangler d1 create tomo-db
```

4. O comando acima mostra um `database_id`. Copie-o para o campo `database_id` do arquivo `wrangler.toml`, no lugar dos zeros.

5. Crie as tabelas no banco da Cloudflare:

```bash
npm run banco:remoto
```

6. Crie o primeiro administrador (o script pede nome, e-mail e senha):

```bash
npm run criar-admin
```

7. Publique:

```bash
npm run publicar
```

8. Na primeira publicação, o Wrangler pergunta se deseja criar o projeto. Confirme e escolha `main` como ramo de produção.

9. Abra o endereço informado ao final, entre com o administrador e crie os demais usuários em "Usuários".

10. Para publicar novas versões, repita o passo 7. Se houver arquivos novos na pasta `migrations`, rode antes o passo 5.

## Capas no R2 (opcional)

Por padrão, as capas são reduzidas no navegador (largura máxima de 480 px, até 280 KB) e guardadas no próprio D1. Isso respeita o plano gratuito: mil capas ocupam cerca de 50 a 100 MB dos 5 GB do D1.

Para guardar as capas no R2, crie o bucket com `npx wrangler r2 bucket create tomo-capas` e descomente o bloco `[[r2_buckets]]` no `wrangler.toml`. Verifique antes, no painel da Cloudflare, se a ativação do R2 na sua conta exige cadastrar um meio de pagamento, mesmo dentro da franquia gratuita. Capas já gravadas no D1 continuam funcionando.

## Cópia de segurança

O D1 guarda automaticamente 30 dias de histórico (Time Travel). Para uma cópia própria, gere um arquivo SQL periodicamente:

```bash
npx wrangler d1 export tomo-db --remote --output=copia-tomo.sql
```
