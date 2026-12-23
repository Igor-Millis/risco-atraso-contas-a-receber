# Contas a receber: painel de inadimplência e risco de atraso

**App no ar:** https://risco-atraso-contas-a-receber.onrender.com (plano grátis: a primeira visita pode levar ~1 min para acordar o servidor)

Case de estágio (financeiro, dados e automação). A base tem 304 títulos de 44 clientes, com data de
referência 30/11/2026. Fiz o trabalho em três etapas, cada uma numa pasta:

| Pasta | O que tem | Ferramenta |
|---|---|---|
| [`analise_exploratoria/`](analise_exploratoria) | Visão completa da base: cada variável, relações, dados faltantes, outliers, problemas e pontos de alavanca. O relatório está em [PDF](analise_exploratoria/EDA_Contas_a_Receber.pdf). | R + R Markdown |
| [`limpeza/`](limpeza) | Limpeza com regra explícita para cada problema da exploratória, com log e validações. A planilha [`base_limpa.xlsx`](limpeza/base_limpa.xlsx) traz a base limpa, os títulos excluídos e o log. | R |
| [`classificador_risco/`](classificador_risco) | Painel de inadimplência e classificador de risco de atraso, com API e web app. Detalhes no [README](classificador_risco/README.md). | scikit-learn, FastAPI, Streamlit, Docker |

Como cada número do painel e do classificador foi calculado (premissas, fórmulas, decisões e limitações)
está em [`metodologia/Metodologia.pdf`](metodologia/Metodologia.pdf). Os números desse PDF saem das mesmas
funções do app, por `metodologia/exportar_numeros.py`.

## Três conclusões para a diretoria financeira

São R$ 107,5 mil vencidos e em aberto, 8,6% de tudo o que venceu de junho a novembro.

1. **O atraso quase dobrou em novembro: 46%.** 46% do valor que venceu de 1 a 15/11 não foi pago em
   15 dias (R$ 62,1 mil). Nos mesmos dias de vencimento de junho a outubro, a média foi de 23%. A
   comparação usa os mesmos dias do mês porque os clientes que vencem no começo do mês atrasam mais.
2. **O atraso é hábito de poucos clientes: 89%.** 89% dos atrasos graves vieram de 14 dos 44 clientes,
   que atrasaram duas vezes ou mais. Eles carregam 77% do saldo vencido, e 24 clientes nunca passaram
   de 15 dias.
3. **Quase todo atraso vira caixa, um mês depois: 86%.** 86% do valor que atrasou mais de 15 dias entre
   junho e setembro já foi recebido, com mediana de 27 dias após o vencimento. A perda provável está nos
   R$ 21,0 mil vencidos há mais de 60 dias.

O classificador olha um passo à frente: para cada boleto de dezembro, estima a chance de ele não ser
quitado em 15 dias, usando só o histórico de pagamento do cliente. No teste fora do tempo, cobrar primeiro
os 30% de maior risco encontraria 80% dos atrasos graves. A regra simples ("já atrasou ou tem título em
aberto") encontraria 61%.

## Rodar localmente

```bash
cd classificador_risco
docker compose up --build        # web app em http://localhost:8501, API em http://localhost:8000/docs
```

O enunciado e a planilha original do case não estão no repositório. Para refazer a limpeza, coloque a
planilha na raiz com o nome `Case Estagio - Base Contas a Receber.xlsx` e rode `limpeza/01_limpeza.R`
de dentro da pasta `limpeza/`.
