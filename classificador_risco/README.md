# Quem vai atrasar o próximo boleto? Painel de inadimplência e risco de atraso

Painel de inadimplência (Task 1 do case) e um **classificador de risco de atraso** para contas a receber.
O modelo roda por trás de uma **API REST (FastAPI)** e de uma **web app (Streamlit)**, cada camada no
seu próprio container. A limpeza da base foi feita antes, em R (`../limpeza/01_limpeza.R`). Cada conta, com
fórmula e premissa, está explicada em [`../metodologia/Metodologia.pdf`](../metodologia/Metodologia.pdf).

> Em 30/11/2026, **R$ 107,5 mil** estão vencidos e em aberto (taxa de inadimplência de **8,57%**). Para cada
> título de dezembro, o modelo estima a chance de ele **não ser quitado até 15 dias após o vencimento**,
> usando só o histórico de pagamento do cliente. No teste fora do tempo, olhar primeiro os **30% de maior
> risco encontrou 80% dos atrasos graves**. A regra simples ("já atrasou ou tem título em aberto") encontrou 61%.

| | Teste: novembro (27 títulos) | Todas as previsões fora do tempo (ago–nov, 159) |
|---|---|---|
| ROC-AUC, modelo | **0,886** (IC 95%: 0,74–1,00) | **0,871** (IC 95%: 0,80–0,93) |
| ROC-AUC, regra simples | 0,838 | 0,848 (IC 95%: 0,78–0,90) |
| PR-AUC, modelo | 0,813 | 0,690 (aleatório ≈ 0,26) |
| Recall / precisão (corte 0,216) | 73% / 73% | 76% / 74% |
| Brier | 0,180 | 0,119 |

---

## O que tem na web app

Duas abas, com estética inspirada no site da AEVO:

| Aba | Para quê |
|---|---|
| **Painel de inadimplência** | Os números do dia, as premissas do cálculo (data de referência, regra do saldo, o que é vencido e atraso grave) e as três conclusões para a diretoria, cada uma com o gráfico que a sustenta: a tendência (saldo vencido no fim de cada mês e a comparação dos mesmos dias do mês), a concentração dos atrasos em clientes recorrentes e do saldo nos maiores devedores (e por responsável) e a recuperação por faixa de atraso, com os pagamentos parciais. Mais a lista de títulos vencidos para cobrar e a checagem do status da planilha. |
| **Classificador de risco** | A fila preventiva dos boletos de dezembro, ordenada por risco, com ação sugerida e download em CSV. Também a ficha de cada cliente (probabilidade, motivos e histórico de pagamento), um simulador com a curva "e se o último atraso fosse maior" e, recolhido, como o modelo foi validado. |

## Como o alvo e a validação foram montados

- **Alvo (`atraso_grave`)**: o título **não** foi quitado integralmente até 15 dias depois do vencimento.
  Pago em parte conta como atraso, porque o saldo continua aberto (regra do enunciado). Só entram títulos
  com vencimento até 15/11, os únicos com a janela de 15 dias completa em 30/11. São 243 títulos, 22,6% de atrasos.
- **Momento do score**: 5 dias antes do vencimento, quando a régua de cobrança ainda consegue agir.
- **Sem vazamento**: as variáveis só usam o que era conhecido nesse dia. Um pagamento feito depois não
  existe para o modelo, e há um teste automatizado que altera o próprio título e o futuro e confere que nada muda.
- **Validação fora do tempo**: para cada mês de vencimento, o modelo treina só com títulos cujo desfecho
  já era conhecido no início daquele mês (61 → 191 títulos) e prevê o mês. Agosto a outubro escolhem o
  modelo e o corte; **novembro é o teste**, visto uma vez só.

## Decisões que eu tomei (e por quê)

**1. Só o histórico do cliente como variável.** Na análise exploratória, 97% dos atrasos acima de 15 dias
vieram de 9 clientes recorrentes, que pagam "um ciclo atrás". As variáveis são: % de títulos pagos com
atraso, maior atraso, atraso do último título, títulos e saldo vencidos em aberto, flag de cliente novo,
valor e dia do vencimento. O responsável ficou de fora: cada cliente tem um só, então a variável não traz
informação própria e o modelo não deve "aprender" quem cobra.

**2. Tirei duas variáveis depois de testar.** "Quantos títulos o cliente já teve" virou um relógio disfarçado:
a inadimplência subiu mês a mês, e o modelo extrapolava a tendência para todo mundo. Sem ela a AUC ficou igual
(0,871 contra 0,873) e o Brier melhorou (0,119 contra 0,142). Ficou só a flag "cliente novo", feita com
`MissingIndicator`, nativo do scikit-learn. O atraso médio também saiu: repetia o maior atraso e o % de atrasos.

**3. Regressão logística, não boosting.** Com ~160 títulos rotulados, o gradient boosting não mostrou
vantagem (PR-AUC 0,643 contra 0,653 na validação). A logística ainda dá probabilidades calibradas, sem
`class_weight`, e **motivos legíveis**: cada cliente vem com as variáveis que mais somaram no risco.

**4. A régua é a regra simples.** O modelo só se justifica se ganhar do que um analista faria sem ele.
Ele ganha em 3 de 4 meses e no conjunto (AUC 0,871 contra 0,848; ganho no top 30%: 80% contra 61%). Os
intervalos de confiança se sobrepõem: o ganho é consistente, mas a base é pequena, e eu deixo isso escrito no painel.

**5. Corte escolhido na validação.** O corte que maximiza o F1 em agosto a outubro é 0,216. Ele define o
risco alto; médio vai da metade dele até ele; baixo fica abaixo. O corte fica abaixo de 0,5 porque deixar
escapar um atraso custa mais caro que uma ligação a mais.

**6. O painel compara meses pela mesma régua e pelos mesmos dias.** "Saldo em aberto hoje" favorece os meses
antigos, que tiveram mais tempo para receber. Por isso a tendência usa a mesma janela de 15 dias para todos.
Em 30/11, só os vencimentos de novembro até o dia 15 fecharam essa janela, e o dia de vencimento é de cada
cliente: quem vence no começo do mês atrasa mais. Comparar esse pedaço de novembro com meses inteiros dava
41% contra 20% dos títulos e exagerava a alta. Comparando os mesmos dias, fica **46% do valor em novembro contra 23%** de
junho a outubro, ainda quase o dobro.

**7. Cores validadas.** A estética segue o site da AEVO (branco, grafite e laranja), mas o laranja da marca
fica 2,9:1 no branco: nos gráficos e botões uso um tom vizinho que passa no contraste. As classes de risco e o
aging são ordenados, então usam uma rampa de uma cor só, validada com o `validate_palette.js` (ordinal) contra o
fundo branco. O histórico de pagamento (teal, laranja e cinza) passou no teste de daltonismo. O texto fica
sempre na cor de texto; a cor vai só nas marcas.

## Arquitetura

```
 limpeza/ (R)          ┌──────────────┐  artifacts   ┌──────────────┐     HTTP      ┌──────────────┐
 base_limpa.csv ─────> │    model     │ ───────────> │     api      │ <──────────── │    webapp    │
                       │ scikit-learn │   (volume)   │   FastAPI    │   /v1/...     │  Streamlit   │
                       │ treina e sai │              │    :8000     │               │    :8501     │
                       └──────────────┘              └──────────────┘               └──────────────┘
```

- **model/**: lê a base limpa, monta as variáveis no ponto do tempo, faz o backtest, escolhe modelo e corte,
  retreina com tudo e pontua a carteira. Salva `model.joblib`, `metadata.json`, `carteira.json` e `clientes.json`.
- **api/**: carrega tudo uma vez no startup, valida a entrada com Pydantic (inclusive a coerência do
  histórico) e expõe predição individual, em lote, a carteira e os clientes.
- **webapp/**: nunca toca no modelo nem na base; tudo passa pela API. As contas do painel ficam em
  `painel.py`, separadas da interface, para poderem ser testadas.

## Como rodar

### Com Docker

```bash
docker compose up --build
```

- Web app: http://localhost:8501
- API (Swagger): http://localhost:8000/docs

### Sem Docker

```bash
python -m venv .venv && source .venv/bin/activate   # no Windows: .venv\Scripts\activate
pip install -r model/requirements.txt -r api/requirements.txt -r webapp/requirements.txt

cd model && python -m riscoar.train && cd ..                               # treina (~10 s)
cd api && MODEL_DIR=../model/artifacts uvicorn app.main:app --port 8000    # terminal 1
cd webapp && API_URL=http://localhost:8000 streamlit run app.py            # terminal 2
```

### Produção (um container só)

O `Dockerfile` desta pasta junta as três camadas numa imagem só. Ele treina o modelo no build, sobe a
API em `127.0.0.1:8000` e expõe o Streamlit na porta definida por `PORT` (7860 por padrão). É essa imagem
que roda no Render, configurado pelo `render.yaml` da raiz do repositório.

### Atualizar com uma base nova

Rodar a limpeza em R (`limpeza/01_limpeza.R`), que regrava `model/data/base_limpa.csv`, e treinar de novo.
A data de referência, a janela de 15 dias e a antecedência do score ficam no `model/config.yaml`.

## Usando a API

```bash
curl -X POST http://localhost:8000/v1/predict \
  -H "Content-Type: application/json" \
  -d '{"valor_titulo": 4900, "dia_vencimento": 20, "titulos_anteriores": 6,
       "pct_titulos_atrasados": 0.83, "atraso_maximo_dias": 66, "atraso_ultimo_dias": 20,
       "titulos_em_aberto": 3, "saldo_em_aberto": 14700}'
```

| Método | Rota | O que faz |
|---|---|---|
| `GET` | `/v1/health` | status, versão do modelo e data de referência |
| `GET` | `/v1/model/info` | backtest, métricas, corte, calibração, efeitos e faixas dos campos |
| `GET` | `/v1/carteira` | todos os títulos com situação, aging e risco do cliente (`?situacao=Vencido`) |
| `GET` | `/v1/clientes` | um registro por cliente, com classe de risco e motivos (`?classe=alto`) |
| `POST` | `/v1/predict` | risco de um título |
| `POST` | `/v1/predict/batch` | até 1000 títulos, mantendo a ordem |

Entrada inválida ou incoerente volta com **422** e a lista de problemas: percentual acima de 1, campo a mais,
cliente "novo" com atraso no histórico, último atraso maior que o maior atraso. Cada resposta traz
`X-Request-ID` e `X-Process-Time-ms`.

## Testes

```bash
cd model  && pytest -q   # 11 testes: alvo, ponto no tempo, vazamento, flag de cliente novo, treino ponta a ponta
cd api    && pytest -q   # 16 testes: endpoints, validação de coerência, lote, mesmo risco pela carteira e pelo /predict
cd webapp && pytest -q   # 14 testes: cliente HTTP simulado e contas do painel batendo com a limpeza em R
```

## Limites

São 6 meses de história, 44 clientes e uma base fictícia. Os intervalos de confiança são largos, e a
calibração subestima um pouco o meio da escala, porque o atraso vinha subindo e o modelo treina com o passado.
É um classificador para **priorizar a cobrança**, não para conceder crédito. Com mais meses, o próximo passo é
retreinar mensalmente e acompanhar a calibração.

## Estrutura

```
├── model/        riscoar/ (data, features, train) · config.yaml · data/base_limpa.csv · tests/
├── api/          app/ (main, routes, schemas, predictor) · tests/
├── webapp/       app.py · views/ (as duas abas) · painel.py (contas) · client.py · ui.py (design system) · tests/
├── docker-compose.yml   # um container por camada
└── Dockerfile + start.sh  # imagem única
```
