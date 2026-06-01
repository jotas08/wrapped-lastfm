# Wrapped Last.fm

Projeto em **Python** e **Streamlit** para transformar scrobbles do Last.fm em uma experiência de análise anual, com rankings, KPIs, padrões de escuta e um mapa dos artistas mais ouvidos.

## Preparação

Instale as dependências do projeto (**Linux**):

```bash
source .venv/bin/activate
pip install -r requirements.txt
```

Depois, baixe sua planilha CSV em [lastfmstats.com](https://lastfmstats.com) usando seu usuário do Last.fm e coloque o arquivo dentro da pasta `raw/`.

O app aceita mais de um CSV em `raw/`. Cada arquivo compatível aparece na sidebar para seleção.

## Formato Esperado

O CSV exportado pelo Last.fm Stats deve usar `;` como separador e conter as colunas:

```text
Artist
Album
AlbumId
Track
Date#Usuario
```

A coluna de data muda conforme o usuário. O projeto detecta automaticamente a coluna que começa com `Date#` e interpreta o valor como Unix timestamp em milissegundos.

Arquivos CSV incompatíveis em `raw/` são ignorados na seleção do app.

## Conceitos Usados

O projeto usa uma **arquitetura medalhão** para separar a fonte original, os dados limpos e os dados prontos para análise. Isso deixa o processamento reexecutável e evita misturar leitura bruta com regra de negócio do dashboard.

As camadas processadas são salvas em Parquet. Esse formato é mais rápido e mais eficiente que reler o CSV completo a cada abertura do Streamlit, especialmente quando há mais de uma planilha em `raw/`.

As chamadas de API entram apenas no enriquecimento do mapa. O MusicBrainz é usado para encontrar metadados do artista, como área de origem, e o Nominatim/OpenStreetMap converte essa área em latitude e longitude. Esses resultados ficam cacheados localmente para evitar chamadas repetidas.

## Como Rodar

Para processar todos os CSVs compatíveis em `raw/`:

```bash
python scripts/build_data.py
```

Para processar apenas um arquivo:

```bash
python scripts/build_data.py raw/lastfmstats-Jotas08.csv
```

Para abrir o dashboard:

```bash
streamlit run app.py
```

## Prints do Projeto

### Visão Geral

![Visão geral do dashboard](docs/screenshots/visao-geral.png)

### Artista do Mês

![Artista do mês](docs/screenshots/artista-mes.png)

### Busy Hour

![Busy hour](docs/screenshots/tempo-busy-hour.png)

### Mapa dos Artistas

![Mapa dos artistas mais ouvidos](docs/screenshots/artistas-mapa.png)

## Próximos Passos

- Adicionar **DuckDB** como motor analítico local para consultar os Parquets com SQL e evitar carregar dados desnecessários em memória conforme o projeto crescer (atualmente as planilhas contém ~100k linhas).
- Criar comparativos entre usuários selecionados.
- Melhorar o enriquecimento dos artistas com metadados adicionais, como tag de gênero.