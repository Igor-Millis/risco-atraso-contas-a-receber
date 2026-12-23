# =============================================================================
# 01_limpeza.R  -  Limpeza da base de Contas a Receber
# -----------------------------------------------------------------------------
# Entrada : ../Case Estagio - Base Contas a Receber.xlsx (aba Titulos)
# Saidas  : base_limpa.xlsx (base limpa + excluidos + log + validacoes +
#           premissas + resumo), base_limpa.rds (para as proximas analises)
#           e base_limpa.csv (entrada do classificador de risco em Python)
#
# Principios:
#   * Nada e apagado sem registro: exclusoes vao para a aba "Excluidos" e
#     toda alteracao de celula vai para o "Log_Alteracoes".
#   * Valores originais corrigidos ficam guardados em colunas *_original.
#   * As regras sao genericas (detectam o problema), nao listas de IDs fixos.
#   * O script para (stop) se alguma validacao final falhar.
#
# Rodar a partir da pasta "limpeza" (o arquivo e UTF-8):
#   Rscript -e "source('01_limpeza.R', encoding = 'UTF-8')"
# =============================================================================

suppressPackageStartupMessages(library(openxlsx))
ARQ_BASE <- "../Case Estagio - Base Contas a Receber.xlsx"
source("../analise_exploratoria/00_leitura.R", encoding = "UTF-8")   # raw, tipos, df, DATA_REF, parsers

# ---------------------------------------------------------------- utilitarios
moda <- function(x) { x <- x[!is.na(x)]; ux <- unique(x); ux[which.max(tabulate(match(x, ux)))] }
fmt_val <- function(x) ifelse(is.na(x), "", formatC(x, format = "f", digits = 2, big.mark = ".", decimal.mark = ","))
fmt_dt  <- function(x) ifelse(is.na(x), "", format(x, "%d/%m/%Y"))

LOG <- tibble(id = character(), linha_original = numeric(), coluna = character(),
              valor_original = character(), valor_novo = character(),
              regra = character(), problema = character())
registrar <- function(d, coluna, de, para, regra, problema) {
  if (nrow(d) == 0) return(invisible())
  LOG <<- bind_rows(LOG, tibble(id = d$id, linha_original = d$linha, coluna = coluna,
                                valor_original = as.character(de), valor_novo = as.character(para),
                                regra = regra, problema = problema))
}
celula_txt <- function(col) map_chr(raw[[col]], function(v) {
  if (length(v) == 0 || (length(v) == 1 && is.na(v))) return(NA_character_)
  if (inherits(v, "POSIXct")) return(format(as.Date(v), "%Y-%m-%d"))
  as.character(v)
})

# =============================================================================
# ETAPA 1 - Padronizar tipos (valores e datas) e textos
# =============================================================================
b <- df %>% select(linha, id, cliente, cnpj, nf, emissao, vencimento, valor,
                   dt_pagamento, valor_pago, status, responsavel,
                   fmt_emissao, fmt_venc, fmt_pag, fmt_valor)

# trava: nenhuma celula preenchida pode ter virado vazio na conversao
for (c in c("emissao", "vencimento", "dt_pagamento", "valor", "valor_pago", "nf")) {
  if (sum(is.na(b[[c]])) != sum(tipos[[c]] == "vazio"))
    stop("Conversao gerou vazio indevido na coluna ", c)
}
txt <- list(emissao = celula_txt("emissao"), vencimento = celula_txt("vencimento"),
            dt_pagamento = celula_txt("dt_pagamento"), valor = celula_txt("valor"))
reg_fmt <- function(fmtcol, col, nome, conv) {
  i <- which(!b[[fmtcol]] %in% c("data Excel", "numero", "vazio"))
  registrar(b[i, ], nome, txt[[col]][i], conv(b[[col]][i]),
            paste0("Texto convertido (", b[[fmtcol]][i], ")"), "P11/P12 Formato")
}
reg_fmt("fmt_emissao", "emissao", "Emissão", fmt_dt)
reg_fmt("fmt_venc", "vencimento", "Vencimento", fmt_dt)
reg_fmt("fmt_pag", "dt_pagamento", "Data Pagamento", fmt_dt)
reg_fmt("fmt_valor", "valor", "Valor", fmt_val)

b <- b %>% mutate(id = str_trim(id), cnpj = str_trim(cnpj), status = str_squish(status),
                  responsavel = str_squish(responsavel), cliente_bruto = cliente,
                  cliente = str_squish(cliente)) %>%
  select(-starts_with("fmt_"))

# =============================================================================
# ETAPA 2 - Corrigir CNPJ invalido
#   Regra: CNPJ com digito verificador invalido e trocado pelo CNPJ valido do
#   mesmo cliente (nome normalizado igual) que difere em exatamente 1 digito.
# =============================================================================
b <- b %>% mutate(cliente_norm = norm_nome(cliente), cnpj_original = cnpj,
                  cnpj_valido = map_lgl(cnpj, cnpj_valido))
dist_dig <- function(a, z) sum(strsplit(gsub("\\D", "", a), "")[[1]] != strsplit(gsub("\\D", "", z), "")[[1]])
for (ci in unique(b$cnpj[!b$cnpj_valido])) {
  nomes <- unique(b$cliente_norm[b$cnpj == ci])
  cand  <- unique(b$cnpj[b$cnpj_valido & b$cliente_norm %in% nomes])
  cand  <- cand[map_int(cand, ~ dist_dig(ci, .x)) == 1]
  if (length(cand) != 1) stop("CNPJ invalido sem correcao unica: ", ci)
  i <- which(b$cnpj == ci)
  registrar(b[i, ], "CNPJ", ci, cand, "Dígito verificador inválido; CNPJ válido do mesmo cliente com 1 dígito de diferença", "P09 CNPJ")
  b$cnpj[i] <- cand
}
b <- b %>% mutate(flag_cnpj_corrigido = cnpj != cnpj_original) %>% select(-cnpj_valido)

# =============================================================================
# ETAPA 3 - Remover duplicidades (com registro)
#   3a. Linhas identicas (mesmo ID e mesmos dados): mantem a 1a ocorrencia.
#   3b. Relancamentos: mesma NF com IDs diferentes. So remove se TODOS os
#       campos de negocio coincidem; mantem o menor ID (o da sequencia normal).
# =============================================================================
campos_neg <- c("cnpj", "nf", "emissao", "vencimento", "valor", "dt_pagamento",
                "valor_pago", "status", "responsavel")
dup_exata <- duplicated(b[c("id", campos_neg)])
excl_a <- b[dup_exata, ] %>% mutate(motivo = "Linha idêntica (mesmo ID e mesmos dados)", problema = "P01", id_mantido = id)
b <- b[!dup_exata, ]

b <- b %>% mutate(id_num = as.integer(str_remove(id, "T-")))
grupos_nf <- b %>% group_by(nf) %>% filter(n() > 1) %>% ungroup()
if (nrow(grupos_nf)) {
  conflito <- grupos_nf %>% group_by(nf) %>%
    summarise(across(all_of(setdiff(campos_neg, "nf")), ~ n_distinct(.x) > 1), .groups = "drop") %>%
    filter(if_any(-nf, identity))
  if (nrow(conflito)) stop("NF repetida com dados divergentes: ", paste(conflito$nf, collapse = ", "))
}
manter <- b %>% group_by(nf) %>% slice_min(id_num, n = 1, with_ties = FALSE) %>% ungroup()
excl_b <- b %>% filter(!linha %in% manter$linha) %>%
  left_join(manter %>% select(nf, id_mantido = id), by = "nf") %>%
  mutate(motivo = "Relançamento: mesma NF e mesmos dados, ID fora da sequência", problema = "P02")
b <- manter %>% arrange(linha)
excluidos <- bind_rows(excl_a, excl_b) %>% arrange(linha)

# =============================================================================
# ETAPA 4 - Nome canonico por CNPJ (grafia mais frequente apos tirar espacos)
# =============================================================================
canon <- b %>% count(cnpj, cliente) %>% group_by(cnpj) %>%
  arrange(desc(n), cliente) %>% slice(1) %>% ungroup() %>% select(cnpj, cliente_canon = cliente)
b <- b %>% left_join(canon, by = "cnpj")
i <- which(b$cliente_bruto != b$cliente_canon)
registrar(b[i, ], "Cliente", b$cliente_bruto[i], b$cliente_canon[i],
          "Nome canônico do CNPJ (grafia mais frequente, sem espaços extras)", "P10 Nome")
b <- b %>% mutate(cliente = cliente_canon) %>% select(-cliente_canon, -cliente_norm)

# =============================================================================
# ETAPA 5 - Padrao de cada cliente (calculado na base JA deduplicada)
# =============================================================================
padrao <- b %>% group_by(cnpj) %>%
  summarise(valor_tipico = moda(valor), dia_venc_tipico = moda(day(vencimento)),
            n_valores = n_distinct(valor), n_dias = n_distinct(na.omit(day(vencimento))), .groups = "drop")
b <- b %>% left_join(padrao %>% select(cnpj, valor_tipico, dia_venc_tipico), by = "cnpj")

# =============================================================================
# ETAPA 6 - Corrigir valor 10x e data de pagamento com ano errado
# =============================================================================
b <- b %>% mutate(valor_original = valor,
                  razao = valor / valor_tipico,
                  flag_valor_corrigido = abs(razao - 10) < 1e-9 | abs(razao - 0.1) < 1e-9)
i <- which(b$flag_valor_corrigido)
registrar(b[i, ], "Valor", fmt_val(b$valor[i]), fmt_val(b$valor_tipico[i]),
          "Valor exatamente 10x (ou 1/10) a mensalidade fixa do cliente: erro de digitação", "P04 Valor")
b$valor[i] <- b$valor_tipico[i]
outros <- b %>% filter(valor != valor_tipico)
if (nrow(outros)) warning("Valores fora do padrão do cliente NÃO corrigidos: ", paste(outros$id, collapse = ", "))
b <- b %>% select(-razao)

b <- b %>% mutate(dt_pagamento_original = dt_pagamento,
                  dt_cand = dt_pagamento %m+% years(1),
                  flag_data_pag_corrigida = !is.na(dt_pagamento) & dt_pagamento < emissao &
                    dt_cand >= emissao & dt_cand <= DATA_REF)
i <- which(b$flag_data_pag_corrigida)
registrar(b[i, ], "Data Pagamento", fmt_dt(b$dt_pagamento[i]), fmt_dt(b$dt_cand[i]),
          "Pagamento anterior à emissão; ano corrigido (+1) para data plausível", "P08 Data")
b$dt_pagamento[i] <- b$dt_cand[i]
b <- b %>% select(-dt_cand)

# =============================================================================
# ETAPA 7 - Reconstruir vencimentos vazios
#   Regra: dia de vencimento fixo do cliente, no mes seguinte ao da emissao
#   (padrao valido para 100% dos titulos com vencimento preenchido).
# =============================================================================
b <- b %>% mutate(flag_venc_imputado = is.na(vencimento),
                  venc_sug = make_date(year(emissao %m+% months(1)), month(emissao %m+% months(1)), dia_venc_tipico))
i <- which(b$flag_venc_imputado)
registrar(b[i, ], "Vencimento", "(vazio)", fmt_dt(b$venc_sug[i]),
          "Dia de vencimento do cliente no mês seguinte à emissão", "P05 Vencimento")
b <- b %>% mutate(vencimento = coalesce(vencimento, venc_sug)) %>% select(-venc_sug)

# =============================================================================
# ETAPA 8 - Variaveis derivadas (situacao calculada; status so para auditoria)
# =============================================================================
b <- b %>% mutate(
  valor_pago = coalesce(valor_pago, 0),
  saldo = round(valor - valor_pago, 2),
  tipo_pagamento = case_when(valor_pago == 0 ~ "Sem pagamento",
                             saldo > 0.005 ~ "Parcial", TRUE ~ "Integral"),
  situacao = case_when(saldo <= 0.005 ~ "Quitado",
                       vencimento >= DATA_REF ~ "A vencer",
                       TRUE ~ "Vencido"),
  dias_vencido = ifelse(situacao == "Vencido", as.numeric(DATA_REF - vencimento), NA_real_),
  faixa_aging = case_when(situacao == "Quitado" ~ "Quitado",
                          situacao == "A vencer" ~ "A vencer",
                          dias_vencido <= 15 ~ "01-15 dias",
                          dias_vencido <= 30 ~ "16-30 dias",
                          dias_vencido <= 60 ~ "31-60 dias",
                          dias_vencido <= 90 ~ "61-90 dias",
                          TRUE ~ "Mais de 90 dias"),
  atraso_pagamento_dias = as.numeric(dt_pagamento - vencimento),
  pago_no_prazo = case_when(is.na(dt_pagamento) ~ NA_character_,
                            atraso_pagamento_dias <= 0 ~ "Sim", TRUE ~ "Não"),
  mes_vencimento = floor_date(vencimento, "month"),
  status_original = status,
  flag_status_divergente = (status == "Em aberto" & situacao == "Quitado") |
                           (status == "Pago" & saldo > 0.005) |
                           (status == "Pago parcial" & tipo_pagamento != "Parcial"),
  flag_parcial_residual = tipo_pagamento == "Parcial" & valor_pago / valor >= 0.9)

# =============================================================================
# ETAPA 9 - Validacoes (o script para se alguma falhar)
# =============================================================================
nf_orig <- sort(unique(df$nf))
soma_esperada <- sum(df$valor) - sum(excluidos$valor) -
  sum(b$valor_original[b$flag_valor_corrigido] - b$valor[b$flag_valor_corrigido])
val <- tribble(
  ~`Validação`, ~Esperado, ~Obtido,
  "Linhas originais = limpas + excluídas", nrow(df), nrow(b) + nrow(excluidos),
  "Uma linha por NF (NFs distintas da base original)", length(nf_orig), nrow(b),
  "NFs contíguas, sem lacuna nem repetição", 1, as.numeric(length(b$nf) == length(seq(min(nf_orig), max(nf_orig))) &&
                                                      all(sort(b$nf) == seq(min(nf_orig), max(nf_orig)))),
  "IDs únicos", nrow(b), n_distinct(b$id),
  "Campos obrigatórios sem vazio", 0, sum(is.na(select(b, id, nf, cnpj, cliente, emissao, vencimento, valor, status, responsavel))),
  "CNPJs com dígito verificador válido", nrow(b), sum(map_lgl(b$cnpj, cnpj_valido)),
  "CNPJs com mais de um nome", 0, sum(tapply(b$cliente, b$cnpj, n_distinct) > 1),
  "CNPJs com mais de um valor de mensalidade", 0, sum(tapply(b$valor, b$cnpj, n_distinct) > 1),
  "CNPJs com mais de um dia de vencimento", 0, sum(tapply(day(b$vencimento), b$cnpj, n_distinct) > 1),
  "CNPJs com mais de um responsável", 0, sum(tapply(b$responsavel, b$cnpj, n_distinct) > 1),
  "Vencimento no mês seguinte à emissão", nrow(b), sum(floor_date(b$emissao %m+% months(1), "month") == b$mes_vencimento),
  "Saldo negativo (pago a maior)", 0, sum(b$saldo < -0.005),
  "Pagamento antes da emissão", 0, sum(b$dt_pagamento < b$emissao, na.rm = TRUE),
  "Pagamento depois da data de referência", 0, sum(b$dt_pagamento > DATA_REF, na.rm = TRUE),
  "Valor pago > 0 sem data de pagamento (ou o contrário)", 0, sum((b$valor_pago > 0) != !is.na(b$dt_pagamento)),
  "Soma dos valores reconcilia (original - excluídos - correções)", round(soma_esperada, 2), round(sum(b$valor), 2)
) %>% mutate(Resultado = ifelse(abs(Esperado - Obtido) < 0.005, "OK", "FALHOU"))
if (any(val$Resultado != "OK")) { print(val); stop("Validação falhou") }

# =============================================================================
# ETAPA 10 - Resumo antes x depois e exportacao
# =============================================================================
indic <- function(valor, saldo, venc) {
  v <- !is.na(venc) & venc < DATA_REF
  c(linhas = length(valor), carteira = sum(valor), valor_vencido = sum(valor[v]),
    saldo_vencido = sum(pmax(saldo[v], 0)), taxa = sum(pmax(saldo[v], 0)) / sum(valor[v]))
}
antes  <- indic(df$valor, df$saldo, df$vencimento)
depois <- indic(b$valor, b$saldo, b$vencimento)
resumo <- tibble(Indicador = c("Linhas (títulos)", "Carteira total (R$)", "Valor já vencido (R$)",
                               "Saldo vencido (R$)", "Taxa de inadimplência (saldo vencido / valor vencido)"),
                 `Base bruta` = antes, `Base limpa` = depois)

premissas <- tibble(`Nº` = 1:13, Premissa = c(
  "Data de referência: 30/11/2026. Vencido = vencimento anterior a 30/11/2026 e saldo maior que zero.",
  "Saldo em aberto = Valor - Valor Pago (Valor Pago vazio = 0). Título pago parcialmente continua com saldo (regra do enunciado).",
  "A situação (Quitado / A vencer / Vencido) é calculada por valores e datas. O Status original é mantido só para auditoria.",
  "Mesma NF = mesmo título. Duplicidades só são removidas se todos os campos de negócio coincidem; mantém-se o menor ID (sequência normal).",
  "CNPJ com dígito verificador inválido é corrigido para o CNPJ válido do mesmo cliente que difere em 1 dígito.",
  "Nome do cliente = grafia mais frequente do CNPJ, sem espaços extras. O CNPJ é a chave do cliente.",
  "Padrões do cliente (mensalidade e dia de vencimento) são calculados depois da deduplicação e da correção de CNPJ.",
  "Valor exatamente 10x a mensalidade fixa do cliente é erro de digitação: corrigido e original guardado em 'Valor original'. Pendente de confirmação por e-mail.",
  "Data de pagamento anterior à emissão: ano corrigido (+1) quando resulta em data entre a emissão e a data de referência.",
  "Vencimento vazio = dia de vencimento fixo do cliente, no mês seguinte à emissão (padrão de 100% dos demais títulos).",
  "Parciais com 90% ou mais pago seguem como saldo em aberto, mas ficam marcados ('Parcial residual') para análise de sensibilidade (possível retenção de impostos).",
  "Data Pagamento é tratada como data do pagamento, embora o dicionário a defina como data de identificação.",
  "Faixas de aging dos vencidos: 01-15, 16-30, 31-60, 61-90 e mais de 90 dias."))

sim_nao <- function(x) ifelse(x, "Sim", "Não")
saida <- b %>% arrange(nf) %>% transmute(
  `ID Título` = id, `Nº NF` = nf, CNPJ = cnpj, Cliente = cliente, `Responsável` = responsavel,
  `Emissão` = emissao, Vencimento = vencimento, `Mês vencimento` = format(mes_vencimento, "%Y-%m"),
  Valor = valor, `Valor Pago` = valor_pago, `Data Pagamento` = dt_pagamento, Saldo = saldo,
  `Tipo de pagamento` = tipo_pagamento, `Situação (calculada)` = situacao,
  `Dias vencido` = dias_vencido, `Faixa aging` = faixa_aging,
  `Atraso pagamento (dias)` = atraso_pagamento_dias, `Pago no prazo` = pago_no_prazo,
  `Status original` = status_original,
  `Status divergente` = sim_nao(flag_status_divergente),
  `Parcial residual` = sim_nao(flag_parcial_residual),
  `Valor corrigido` = sim_nao(flag_valor_corrigido), `Valor original` = valor_original,
  `Vencimento imputado` = sim_nao(flag_venc_imputado),
  `Data pag. corrigida` = sim_nao(flag_data_pag_corrigida), `Data pag. original` = dt_pagamento_original,
  `CNPJ corrigido` = sim_nao(flag_cnpj_corrigido), `CNPJ original` = cnpj_original,
  `Linha original` = linha)

excl_out <- excluidos %>% transmute(`Linha original` = linha, `ID Título` = id, `ID mantido` = id_mantido,
                                    `Nº NF` = nf, CNPJ = cnpj, Cliente = cliente_bruto, Vencimento = vencimento,
                                    Valor = valor, Status = status, Problema = problema, Motivo = motivo)
log_out <- LOG %>% arrange(linha_original, coluna) %>%
  transmute(`Linha original` = linha_original, `ID Título` = id, Coluna = coluna,
            `Valor original` = valor_original, `Valor novo` = valor_novo, Regra = regra, Problema = problema)

wb <- createWorkbook()
est_cab <- createStyle(textDecoration = "bold", fgFill = "#E7E7E7", border = "bottom", wrapText = TRUE, valign = "center")
est_dt  <- createStyle(numFmt = "dd/mm/yyyy")
est_rs  <- createStyle(numFmt = "#,##0.00")
add_aba <- function(nome, d, datas = NULL, moedas = NULL, larg = NULL) {
  addWorksheet(wb, nome)
  writeDataTable(wb, nome, d, tableStyle = "TableStyleLight1", headerStyle = est_cab, withFilter = TRUE)
  freezePane(wb, nome, firstRow = TRUE)
  for (c in datas)  addStyle(wb, nome, est_dt, rows = 2:(nrow(d) + 1), cols = which(names(d) == c), gridExpand = TRUE)
  for (c in moedas) addStyle(wb, nome, est_rs, rows = 2:(nrow(d) + 1), cols = which(names(d) == c), gridExpand = TRUE)
  setColWidths(wb, nome, cols = seq_along(d), widths = if (is.null(larg)) "auto" else larg)
}
add_aba("Titulos_Limpos", saida,
        datas = c("Emissão", "Vencimento", "Data Pagamento", "Data pag. original"),
        moedas = c("Valor", "Valor Pago", "Saldo", "Valor original"))
add_aba("Excluidos", excl_out, datas = "Vencimento", moedas = "Valor")
add_aba("Log_Alteracoes", log_out, larg = c(10, 10, 15, 32, 32, 70, 16))
add_aba("Validacoes", val, larg = c(60, 14, 14, 11))
add_aba("Premissas", premissas, larg = c(5, 150))
resumo_x <- resumo %>% mutate(across(-Indicador, ~ ifelse(str_detect(Indicador, "Taxa"), round(.x, 4), round(.x, 2))))
add_aba("Resumo", resumo_x, moedas = c("Base bruta", "Base limpa"), larg = c(55, 16, 16))
addStyle(wb, "Resumo", createStyle(numFmt = "0.00%"), rows = 6, cols = 2:3, gridExpand = TRUE)
addStyle(wb, "Resumo", createStyle(numFmt = "0"), rows = 2, cols = 2:3, gridExpand = TRUE)
saveWorkbook(wb, "base_limpa.xlsx", overwrite = TRUE)
saveRDS(b, "base_limpa.rds")

# CSV (UTF-8, datas ISO, ponto decimal): entrada do classificador de risco em
# Python (../classificador_risco). Uma copia vai para model/data/ do app.
csv_out <- b
for (v in names(csv_out)) if (inherits(csv_out[[v]], "Date")) csv_out[[v]] <- format(csv_out[[v]], "%Y-%m-%d")
write.csv(csv_out, "base_limpa.csv", row.names = FALSE, na = "", fileEncoding = "UTF-8")
dir_app <- "../classificador_risco/model/data"
if (dir.exists(dir_app)) file.copy("base_limpa.csv", file.path(dir_app, "base_limpa.csv"), overwrite = TRUE)

# ------------------------------------------------------------- relatorio no console
cat("\n=== LIMPEZA CONCLUIDA ===\n")
cat(sprintf("Linhas: %d originais -> %d limpas (%d excluídas)\n", nrow(df), nrow(b), nrow(excluidos)))
cat("Alterações registradas por problema:\n"); print(table(LOG$problema))
cat("Validações:", sum(val$Resultado == "OK"), "de", nrow(val), "OK\n")
print(resumo %>% mutate(across(-Indicador, ~ round(.x, 4))), width = 200)
cat("Situação:\n"); print(table(b$situacao)); cat("Aging:\n"); print(table(b$faixa_aging))
