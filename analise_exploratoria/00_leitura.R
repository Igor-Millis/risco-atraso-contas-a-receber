# ---------------------------------------------------------------
# Leitura bruta da base de Contas a Receber
# Mantem o tipo original de cada celula (col_types = "list") para
# podermos diagnosticar formatos misturados ANTES de qualquer limpeza.
# ---------------------------------------------------------------
suppressPackageStartupMessages({
  library(readxl); library(dplyr); library(tidyr); library(stringr)
  library(lubridate); library(purrr)
})

DATA_REF <- as.Date("2026-11-30")

arq <- if (exists("ARQ_BASE")) ARQ_BASE else
  "../Case Estagio - Base Contas a Receber.xlsx"

raw <- read_excel(arq, sheet = "Titulos", col_types = "list", trim_ws = FALSE)  # sem aparar espaços: leitura 100% bruta
dic <- read_excel(arq, sheet = "Dicionario", col_names = FALSE)

nomes_orig <- names(raw)
names(raw) <- c("id", "cliente", "cnpj", "nf", "emissao", "vencimento",
                "valor", "dt_pagamento", "valor_pago", "status", "responsavel")
mapa_nomes <- setNames(nomes_orig, names(raw))

# ---- tipo bruto de cada celula --------------------------------
tipo_celula <- function(x) {
  map_chr(x, function(v) {
    if (length(v) == 0 || (length(v) == 1 && is.na(v))) return("vazio")
    if (inherits(v, "POSIXct")) return("data")
    if (is.numeric(v)) return("numero")
    if (is.logical(v)) return("logico")
    "texto"
  })
}
tipos <- raw %>% mutate(linha = row_number() + 1) %>%   # +1 = cabecalho do Excel
  mutate(across(-linha, tipo_celula))

# ---- parsers ---------------------------------------------------
cel_txt <- function(v) if (length(v) == 0 || all(is.na(v))) NA_character_ else as.character(v)

parse_data <- function(v) {
  if (length(v) == 0 || (length(v) == 1 && is.na(v))) return(as.Date(NA))
  if (inherits(v, "POSIXct")) return(as.Date(v))
  if (is.numeric(v)) return(as.Date(v, origin = "1899-12-30"))
  s <- str_trim(as.character(v))
  if (str_detect(s, "^\\d{4}-\\d{2}-\\d{2}$")) return(as.Date(s))
  if (str_detect(s, "^\\d{2}[/.\\-]\\d{2}[/.\\-]\\d{4}$")) return(dmy(s, quiet = TRUE))
  as.Date(NA)
}
formato_data <- function(v) {
  if (length(v) == 0 || (length(v) == 1 && is.na(v))) return("vazio")
  if (inherits(v, "POSIXct")) return("data Excel")
  s <- str_trim(as.character(v))
  case_when(str_detect(s, "^\\d{4}-\\d{2}-\\d{2}$") ~ "texto AAAA-MM-DD",
            str_detect(s, "^\\d{2}/\\d{2}/\\d{4}$") ~ "texto DD/MM/AAAA",
            str_detect(s, "^\\d{2}\\.\\d{2}\\.\\d{4}$") ~ "texto DD.MM.AAAA",
            TRUE ~ "outro")
}
parse_valor <- function(v) {
  if (length(v) == 0 || (length(v) == 1 && is.na(v))) return(NA_real_)
  if (is.numeric(v)) return(as.numeric(v))
  s <- str_trim(str_remove_all(as.character(v), "R\\$|\\s"))
  if (str_detect(s, ",")) s <- str_replace_all(str_remove_all(s, "\\."), ",", ".")
  suppressWarnings(as.numeric(s))
}
formato_valor <- function(v) {
  if (length(v) == 0 || (length(v) == 1 && is.na(v))) return("vazio")
  if (is.numeric(v)) return("numero")
  s <- as.character(v)
  case_when(str_detect(s, "^R\\$") ~ "texto 'R$ 9.999,99'",
            str_detect(s, "^\\d+\\.\\d{2}$") ~ "texto '9999.99'",
            TRUE ~ "texto outro")
}

# ---- base convertida (sem remover nada) ------------------------
df <- tibble(
  linha        = seq_len(nrow(raw)) + 1,
  id           = map_chr(raw$id, cel_txt),
  cliente      = map_chr(raw$cliente, cel_txt),
  cnpj         = map_chr(raw$cnpj, cel_txt),
  nf           = map_dbl(raw$nf, ~ parse_valor(.x)),
  emissao      = do.call(c, map(raw$emissao, parse_data)),
  vencimento   = do.call(c, map(raw$vencimento, parse_data)),
  valor        = map_dbl(raw$valor, parse_valor),
  dt_pagamento = do.call(c, map(raw$dt_pagamento, parse_data)),
  valor_pago   = map_dbl(raw$valor_pago, parse_valor),
  status       = map_chr(raw$status, cel_txt),
  responsavel  = map_chr(raw$responsavel, cel_txt),
  fmt_emissao  = map_chr(raw$emissao, formato_data),
  fmt_venc     = map_chr(raw$vencimento, formato_data),
  fmt_pag      = map_chr(raw$dt_pagamento, formato_data),
  fmt_valor    = map_chr(raw$valor, formato_valor)
)

# ---- variaveis derivadas (apenas para explorar) ----------------
norm_nome <- function(x) {
  x %>% str_squish() %>% str_to_upper() %>%
    stringi::stri_trans_general("Latin-ASCII") %>%
    str_remove_all("[.,]") %>%
    str_remove("\\s+(LTDA|S/?A|ME|EIRELI)$") %>% str_squish()
}
df <- df %>% mutate(
  cliente_norm   = norm_nome(cliente),
  saldo          = valor - coalesce(valor_pago, 0),
  prazo_dias     = as.numeric(vencimento - emissao),
  atraso_pag     = as.numeric(dt_pagamento - vencimento),
  dias_vencido   = ifelse(is.na(dt_pagamento) | saldo > 0.005,
                          as.numeric(DATA_REF - vencimento), NA),
  mes_venc       = floor_date(vencimento, "month"),
  mes_emis       = floor_date(emissao, "month"),
  dia_venc       = day(vencimento),
  situacao_ref   = case_when(
    is.na(vencimento)            ~ "Sem vencimento",
    saldo <= 0.005               ~ "Quitado",
    vencimento >= DATA_REF       ~ "A vencer",
    TRUE                         ~ "Vencido com saldo")
)

# ---- validacao de CNPJ (digitos verificadores) -----------------
cnpj_valido <- function(c) {
  d <- as.integer(strsplit(gsub("\\D", "", c), "")[[1]])
  if (length(d) != 14 || length(unique(d)) == 1) return(FALSE)
  p1 <- c(5,4,3,2,9,8,7,6,5,4,3,2); p2 <- c(6, p1)
  dv <- function(x, p) { r <- sum(x * p) %% 11; ifelse(r < 2, 0, 11 - r) }
  dv(d[1:12], p1) == d[13] && dv(d[1:13], p2) == d[14]
}
df$cnpj_formato_ok <- str_detect(df$cnpj, "^\\d{2}\\.\\d{3}\\.\\d{3}/\\d{4}-\\d{2}$")
df$cnpj_dv_ok      <- map_lgl(df$cnpj, cnpj_valido)
