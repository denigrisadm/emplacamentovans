"""Motor da Performance Comercial — sem Streamlit (testável isolado).

Fontes:
  vendas     → planilha DASHBOARD / aba FATURAMENTO (Google Sheets ou xlsx)
  consorcio  → Excel "VENDAS - POR GERENTE/VENDEDOR" da Mercabenco
  checkins   → Excel "Atividades Registradas" (visitas presenciais)
  leads      → planilha Controle de Indicações / aba BASE_LEADS
  mercado    → base de emplacamentos do próprio app (calculada fora e passada pronta)
"""
import io, re, math, unicodedata, difflib, datetime as _dt
import pandas as pd
import numpy as np

MESES = {1: "Janeiro", 2: "Fevereiro", 3: "Março", 4: "Abril", 5: "Maio", 6: "Junho",
         7: "Julho", 8: "Agosto", 9: "Setembro", 10: "Outubro", 11: "Novembro", 12: "Dezembro"}
MESES_CURTO = {k: v[:3] for k, v in MESES.items()}

DEFAULT_CFG = {
    "pesos": {"visitas": 50, "prospeccao": 50, "vendas": 70, "consorcio": 30, "esforco_na_nota": 50},
    # prospecção sem meta: o número é uma aproximação (1ª visita fora da carteira), não o cadastro do CIMBB
    "metas_padrao": {"vendas": 3, "visitas": 48, "consorcio": 1, "prospeccao": 0},
    # check-ins nestes endereços não contam (a própria loja)
    "enderecos_excluidos": ["AV DR RUDGE RAMOS"],
    # Acordo de Metas 2026: Caminhão 72 veículos/ano, 12 cotas/ano, 12 check-ins/semana (576/ano);
    # Van (confirmado pelo gestor em 09/12/2026): 4 veículos/mês, 32 check-ins/mês, 1 cota/mês, 4 clientes novos/mês (meta).
    "metas_equipe": {"Caminhão": {"vendas": 3, "visitas": 48, "consorcio": 1, "prospeccao": 0},
                     "Van": {"vendas": 4, "visitas": 32, "consorcio": 1, "prospeccao": 4}},
    "equipes": {"Caminhão": {"gestor_nome": "Wagner Marcelino", "gestor_email": ""},
                "Van": {"gestor_nome": "Nina Barbato", "gestor_email": ""}},
    "email": {"cc": "", "assunto": "Sua Performance — {mes}", "remetente_nome": "Gestão Comercial De Nigris"},
    "fontes_google": {
        "vendas": {"id": "1JSMgwkWG_DYLDe8L4cUwv-B5LskEdp73_ZUodDAQGrU", "aba": "FATURAMENTO"},
        "leads": {"id": "1J4J0W0iZrG5uPYKwoQic8T-CRZmbfVRBHPxlj1-DlMk", "aba": "BASE_LEADS"},
    },
    "vendedores": {},
}

# Confirmado pelo gestor em 09/12/2026: início no time (meses antes não têm meta) e vendedores internos
# (sem check-in nem leads do SDR: cobrados só por vendas e consórcio).
SEED_INICIO = {"EDUARDO GARBIM": "2026-09", "REGIANE INAMORATO": "2026-06"}
SEED_INTERNOS = {"SIMONE A TAUBER LIVIDATTI"}

# Apelidos encontrados nas fontes reais (análise de 08/12/2026). O gestor edita na aba Cadastro.
SEED_ALIASES = {
    "SUZAN ODA": ["SUSAN MARY", "SODA", "SODAVENDAS", "SUZAN PONCE", "SPONCE"],
    "LEONARDO CARNEIRO": ["LEONARDO NETTO", "LCARNEIRO"],
    "SIMONE A. TAUBER LIVIDATTI": ["SIMONE LIZIDATTI", "SIMONE TAUBER", "SIMONE LIVIDATTI", "STAUBER", "SLIZIDATTI"],
    "PAULO CESAR LAMEU": ["PAULO LAMEU", "PLAMEU"],
    "CARLOS ALBERTO FERREIRA": ["CARLOS ALBERTO", "CARLOS FERREIRA", "CFERREIRA", "CALBERTO"],
    "FRANCISCO CARLOS DE ANDRADE": ["FRANCISCO ANDRADE", "FRANCISCO DE ANDRADE", "FANDRADE"],
    "GLADSTON BARBOSA": ["GLADSTON DE ARAUJO", "GLADSTON BRABOSA", "GBARBOSA", "GARAUJO"],
    "JANAINA BROGLIO": ["JBROGLIO"],
    "VALMIR DE OLIVEIRA": ["VALMIR OLIVEIRA", "VOLIVEIRA"],
    "ROSANGELA CAETANO": ["RCAETANO"],
    "REGIANE INAMORATO": ["RINAMORATO"],
    "EDUARDO GARBIM": ["EGARBIM"],
    # Van
    "EDIVANDA FERNANDES": ["EDFERNANDE", "EDFERNANDES", "EFERNANDES", "EDFERNADES", "EDIVANDA RODRIGUES"],
    "HELDER FARIA": ["HELDER FARIAS", "HFARIAS", "HFARIA"],
    "MARCIA HENKEL": ["MHENKEL", "MARCIA HENKEL FELIPPE", "MFELIPPE", "MARCIA FELIPPE", "MARCIA FILIPPE",
                      "MARCIA FELIPPE HENKEL", "MFILIPPE", "MARCIA FELLIPE", "MARCIA FELLIPPE HENKEL", "MFELLIPE", "MHENKELL"],
    "MARIA PAULA BORELLI BARBOZA": ["PAULA BORELLI", "MARIA PAULA BORELLI", "MARIA PAULA BORELI", "PBORELLI", "MBARBOZA", "MBORELLI", "MBARBOSA"],
    "HADASSA REGINA PALLONE VASCONCELOS": ["HADASSA PALLONE", "HADASSA PALONE", "HADASSA VASCONCELOS", "HADASSA REGINA", "HADASSA",
                                           "HVASCONCELOS", "HVASCONCEL", "HREGINA", "HPALONE"],
    "OZENI RODRIGUES": ["MARIA OZENI", "MARIA OZENI SILVA", "MARIA OZENI RODRIGUES", "MARIA OZENI RODRIGUES DA SILVA",
                        "MSILVA", "MSILA", "MOZENI", "OZENI"],
}


# ─────────────────────────── utilidades ───────────────────────────
def norm(s):
    if s is None or (isinstance(s, float) and math.isnan(s)):
        return ""
    s = unicodedata.normalize("NFKD", str(s).upper())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^A-Z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def norm_empresa(s):
    """Nome de empresa sem sufixos (LTDA, ME, EIRELI, S/A…) para casar grafias diferentes."""
    n = norm(s)
    n = re.sub(r"\b(LTDA|LTD|ME|EPP|EIRELI|S A|SA|S/A|CIA|E CIA|COMERCIO|COM)\b", " ", n)
    return re.sub(r"\s+", " ", n).strip()


def so_digitos(v):
    return re.sub(r"\D", "", str(v or ""))


def dinheiro(v):
    """'R$ 908.000,00' → 908000.0 ; números passam direto."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return 0.0
    if isinstance(v, (int, float, np.number)):
        return float(v)
    s = re.sub(r"[^\d,.-]", "", str(v))
    if not s:
        return 0.0
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0


def brl(v, casas=0):
    s = f"{v:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return "R$ " + s


def fmt_int(n):
    return f"{int(round(n)):,}".replace(",", ".")


def periodo(ano, mes):
    return pd.Period(year=int(ano), month=int(mes), freq="M")


def dias_uteis(inicio, fim):
    return int(np.busday_count(inicio.date(), (fim + pd.Timedelta(days=1)).date()))


def ritmo_do_mes(per, hoje=None):
    """Fração do mês útil já decorrida (1.0 se o mês já fechou)."""
    hoje = pd.Timestamp(hoje or _dt.date.today()).normalize()
    ini, fim = per.start_time.normalize(), per.end_time.normalize()
    if hoje > fim:
        return 1.0
    if hoje < ini:
        return 0.0
    tot = max(dias_uteis(ini, fim), 1)
    return min(1.0, dias_uteis(ini, hoje) / tot)


# ─────────────────────────── nomes ───────────────────────────
def aliases_padrao(*nomes):
    """Apelidos conhecidos de um vendedor, achados pelo nome em qualquer grafia (com/sem ponto, acento)."""
    alvo = {norm(n) for n in nomes if n}
    out = []
    for k, al in SEED_ALIASES.items():
        if norm(k) in alvo:
            out += al
    return out


class ResolvedorNomes:
    """Liga as várias grafias de um vendedor (SGRIGNOLI/SGRINOLLI, SUSAN MARY…) à chave do app."""

    def __init__(self, vendedores_cfg):
        self.alias = {}      # alias normalizado → chave
        self.tokens = []     # (chave, tokens do alias)
        for chave, v in vendedores_cfg.items():
            nomes = {chave, v.get("nome", "")} | set(v.get("aliases", [])) | set(aliases_padrao(chave, v.get("nome", "")))
            for n in nomes:
                nn = norm(n)
                if nn:
                    self.alias.setdefault(nn, chave)
                    self.tokens.append((chave, nn.split()))
        self.cache = {}

    def __call__(self, bruto):
        n = norm(bruto)
        if not n:
            return None
        if n in self.cache:
            return self.cache[n]
        r = self.alias.get(n)
        if r is None:
            t = n.split()
            cands = set()
            for chave, a in self.tokens:
                if len(t) >= 2 and len(a) >= 2 and t[0] == a[0] and (t[-1] in a or a[-1] in t):
                    cands.add(chave)
            if not cands:   # sobrenome com erro de digitação (LIZIDATTI x LIVIDATTI)
                for chave, a in self.tokens:
                    if len(t) >= 2 and len(a) >= 2 and t[0] == a[0] and len(t[-1]) >= 5 and any(
                            len(x) >= 5 and difflib.SequenceMatcher(None, t[-1], x).ratio() >= 0.85 for x in a[1:]):
                        cands.add(chave)
            if len(cands) == 1:
                r = cands.pop()
            else:
                m = difflib.get_close_matches(n, list(self.alias), n=1, cutoff=0.88)
                r = self.alias[m[0]] if m else None
        self.cache[n] = r
        return r


# ─────────────────────────── leitura das fontes ───────────────────────────
def _tabelas_texto(raw_bytes):
    """Exportação em texto com '## Sheet name: X' (formato dos conectores)."""
    t = raw_bytes.decode("utf-8", errors="ignore")
    partes = re.split(r"^## Sheet name: (.*)$", t, flags=re.M)
    return {partes[i].strip(): partes[i + 1] for i in range(1, len(partes), 2)}


def _csv_irregular(txt, sep):
    """CSV com linhas de tamanhos diferentes (títulos acima do cabeçalho)."""
    import csv
    linhas = list(csv.reader(io.StringIO(txt), delimiter=sep))
    largura = max((len(l) for l in linhas), default=0)
    return pd.DataFrame([l + [None] * (largura - len(l)) for l in linhas])


def _achar_cabecalho(df_raw, chave):
    for i in range(min(15, len(df_raw))):
        linha = [norm(x) for x in df_raw.iloc[i].tolist()]
        if any(chave in x for x in linha):
            return i
    return None


def _ler_generico(fonte, aba_pref, chave_cab):
    """fonte: bytes de xlsx/csv/texto exportado OU DataFrame cru (Google Sheets). → DataFrame com cabeçalho."""
    if isinstance(fonte, pd.DataFrame):
        raw = fonte
    else:
        b = fonte if isinstance(fonte, (bytes, bytearray)) else fonte.read()
        if b[:2] == b"PK":
            xl = pd.ExcelFile(io.BytesIO(b))
            aba = next((s for s in xl.sheet_names if norm(s) == norm(aba_pref)), None)
            if aba is None:
                aba = next((s for s in xl.sheet_names
                            if _achar_cabecalho(xl.parse(s, header=None, nrows=15), chave_cab) is not None),
                           xl.sheet_names[0])
            raw = xl.parse(aba, header=None)
        elif b.lstrip().startswith(b"## Sheet name"):
            tabs = _tabelas_texto(b)
            txt = tabs.get(aba_pref) or next(iter(tabs.values()))
            raw = _csv_irregular(txt.strip("\n"), ",")
        else:
            txt = b.decode("utf-8-sig", errors="ignore")
            sep = ";" if txt[:2000].count(";") > txt[:2000].count(",") else ","
            raw = _csv_irregular(txt, sep)
    h = _achar_cabecalho(raw, chave_cab)
    if h is None:
        raise ValueError(f"Não achei a coluna '{chave_cab}' na planilha.")
    df = raw.iloc[h + 1:].copy()
    df.columns = [str(c).strip() for c in raw.iloc[h].tolist()]
    df = df.loc[:, [c for c in df.columns if c and c.lower() != "nan"]]
    return df.reset_index(drop=True)


def _col(df, *opcoes):
    alvo = {norm(c): c for c in df.columns}
    for o in opcoes:
        if norm(o) in alvo:
            return alvo[norm(o)]
    for o in opcoes:
        for k, c in alvo.items():
            if norm(o) in k:
                return c
    return None


def _datas(serie):
    s = serie.copy()
    num = pd.to_numeric(s, errors="coerce")
    out = pd.to_datetime(s.astype(str).str.strip().str[:19], dayfirst=True, errors="coerce", format="mixed")
    iso = s.astype(str).str.match(r"^\d{4}-\d{2}-\d{2}")
    if iso.any():
        out[iso] = pd.to_datetime(s[iso].astype(str).str[:19], errors="coerce", format="mixed")
    serial = num.between(30000, 60000)
    if serial.any():
        out[serial] = pd.to_datetime("1899-12-30") + pd.to_timedelta(num[serial], unit="D")
    dt = s.apply(lambda x: isinstance(x, (_dt.datetime, pd.Timestamp)))
    if dt.any():
        out[dt] = pd.to_datetime(s[dt])
    return out


def ler_vendas(fonte):
    """Aceita a aba FATURAMENTO (caminhão) ou o MAPA DE VANS (uma aba por mês: JAN 26, FEV 26…)."""
    b = fonte if isinstance(fonte, (bytes, bytearray)) else None
    if b is not None and b[:2] == b"PK":
        xl = pd.ExcelFile(io.BytesIO(b))
        mensais = [s_ for s_ in xl.sheet_names if re.match(r"^\s*[A-ZÇ]{3,5}\.?\s*\d{2}\s*$", norm(s_) or "")]
        if len(mensais) >= 2:
            partes = []
            for s_ in mensais:
                raw = xl.parse(s_, header=None)
                if _achar_cabecalho(raw, "DATA VENDA") is not None:
                    partes.append(_vendas_de(_ler_generico(raw, s_, "DATA VENDA")))
            out = pd.concat(partes, ignore_index=True) if partes else pd.DataFrame()
            return _dedup_vendas(out)
    return _dedup_vendas(_vendas_de(_ler_generico(fonte, "FATURAMENTO", "DATA VENDA")))


def _dedup_vendas(out):
    if out.empty:
        return out
    tem_chassi = out["chassi"].str.len() > 5
    return pd.concat([out[tem_chassi].drop_duplicates("chassi", keep="last"), out[~tem_chassi]]).reset_index(drop=True)


def _vendas_de(df):
    c_dt, c_nome = _col(df, "Data venda"), _col(df, "Nome Vendedor")
    c_cod, c_val = _col(df, "Vendedor"), _col(df, "Vlr Venda")
    out = pd.DataFrame({
        "data": _datas(df[c_dt]),
        "vendedor_bruto": df[c_nome].astype(str).str.strip(),
        "codigo": df[c_cod].astype(str).str.strip() if c_cod and c_cod != c_nome else "",
        "valor": df[c_val].map(dinheiro) if c_val else 0.0,
        "cliente": df[_col(df, "Cliente")].astype(str).str.strip() if _col(df, "Cliente") else "",
        "cnpj": df[_col(df, "CNPJ")].map(so_digitos) if _col(df, "CNPJ") else "",
        "modelo": df[_col(df, "Modelo")].astype(str).str.strip() if _col(df, "Modelo") else "",
        "chassi": df[_col(df, "Chassi Completo", "Chassi")].astype(str).str.strip() if _col(df, "Chassi Completo", "Chassi") else "",
    })
    out = out[out["data"].notna() & (out["vendedor_bruto"].str.len() > 1)]
    # Ano digitado errado na planilha (ex.: 07/08/2027 lançado em 2026): data no futuro volta para o ano corrente
    hoje = pd.Timestamp(_dt.date.today())
    fut = out["data"] > hoje + pd.Timedelta(days=31)
    if fut.any():
        out = out.copy()
        out.loc[fut, "data"] = out.loc[fut, "data"].map(lambda d: d.replace(year=hoje.year) if d.replace(year=hoje.year) <= hoje + pd.Timedelta(days=31) else d.replace(year=hoje.year - 1))
    return out


def ler_consorcio(fonte, ano=None, nome_arquivo=""):
    """Blocos mensais (VALOR/QT por representante). O ano do cabeçalho vem errado (2025) no arquivo
    de 2026, então o ano usado é o do nome do arquivo ou o informado."""
    b = fonte if isinstance(fonte, (bytes, bytearray)) else fonte.read()
    raw = pd.read_excel(io.BytesIO(b), header=None)
    if ano is None:
        anos = re.findall(r"20\d\d", nome_arquivo or "")
        ano = int(anos[-1]) if anos else None
    linhas, meses_cols, gerente = [], None, ""
    for _, r in raw.iterrows():
        vals = r.tolist()
        datas = [(j, v) for j, v in enumerate(vals) if isinstance(v, (_dt.datetime, pd.Timestamp))]
        if datas:
            meses_cols = [(j, v.month, ano or v.year) for j, v in datas]
            continue
        txt = [norm(v) for v in vals]
        if "TOTAL ANO" in txt:
            meses_cols = None
            continue
        if meses_cols is None:
            continue
        nome = str(vals[2]).strip() if len(vals) > 2 and isinstance(vals[2], str) else ""
        if isinstance(vals[1], str) and norm(vals[1]) not in ("GERENCIA",):
            gerente = vals[1].strip()
        if not nome or norm(nome) in ("REPRESENTANTES", "TOTAL"):
            continue
        for j, m, a in meses_cols:
            val = vals[j] if j < len(vals) else None
            qt = vals[j + 1] if j + 1 < len(vals) else None
            qt = pd.to_numeric(qt, errors="coerce")
            if pd.notna(qt) and qt > 0:
                linhas.append({"vendedor_bruto": nome, "gerencia": gerente, "mes": periodo(a, m),
                               "qt": int(qt), "valor": dinheiro(val)})
    return pd.DataFrame(linhas, columns=["vendedor_bruto", "gerencia", "mes", "qt", "valor"])


def ler_checkins(fonte):
    df = _ler_generico(fonte, "Export", "VENDEDOR")
    c_dt = _col(df, "Data/Hora", "Data")
    out = pd.DataFrame({
        "vendedor_bruto": df[_col(df, "Vendedor")].astype(str).str.strip(),
        "data": _datas(df[c_dt]),
        "cliente": df[_col(df, "Cliente")].astype(str).str.strip(),
        "cnpj": df[_col(df, "CNPJ")].map(so_digitos),
        "endereco": df[_col(df, "Endereço", "Endereco")].astype(str) if _col(df, "Endereço", "Endereco") else "",
    })
    # Check-in sem CNPJ = cliente não selecionado no CIMBB (hábito do vendedor, não falha do sistema).
    # O nome do cliente vira a chave para não perder a visita.
    out["nome_key"] = "N:" + out["cliente"].map(norm_empresa)
    sem = out["cnpj"].str.len() < 11
    out["sem_cnpj"] = sem
    out.loc[sem, "cnpj"] = out.loc[sem, "nome_key"]
    out = out[out["cnpj"] != "N:"]
    return out[out["data"].notna()].reset_index(drop=True)


_RX_RUA = r"\b(AV|AVENIDA)\s+(DR|DOUTOR)\s+"


def marcar_loja(ck, enderecos):
    """Marca check-ins feitos na própria loja (ex.: Av. Dr. Rudge Ramos, SBC): não contam como visita."""
    if ck is None or len(ck) == 0 or "endereco" not in ck:
        return ck
    ck = ck.copy()
    end = ck["endereco"].map(norm)
    m = pd.Series(False, index=ck.index)
    for e in enderecos or []:
        alvo = norm(e)
        alvo_rx = re.sub(r"^(AV|AVENIDA)\s+(DR|DOUTOR)\s+", "", alvo)
        if alvo_rx != alvo:     # "AV DR X" casa com AV/AVENIDA + DR/DOUTOR + X
            m |= end.str.contains(_RX_RUA + re.escape(alvo_rx) + r"\b", regex=True)
        else:
            m |= end.str.contains(re.escape(alvo), regex=True)
    ck["na_loja"] = m
    return ck


def ler_leads(fonte):
    df = _ler_generico(fonte, "BASE_LEADS", "CONSULTOR")
    g = lambda *n: df[_col(df, *n)].astype(str).str.strip().replace({"nan": "", "None": ""}) if _col(df, *n) else ""
    out = pd.DataFrame({
        "id": g("ID"), "data": _datas(df[_col(df, "DATA")]), "sdr": g("SDR"),
        "consultor_bruto": g("CONSULTOR"), "status": g("STATUS"), "cliente": g("CLIENTE"),
        "empresa": g("EMPRESA"), "telefone": g("TELEFONE"), "segmento": g("SEGMENTO"),
        "motivo_perda": g("MOTIVO_PERDA"), "temperatura": g("TEMPERATURA"),
        "atualizado": _datas(df[_col(df, "ULTIMA_ATUALIZACAO")]) if _col(df, "ULTIMA_ATUALIZACAO") else pd.NaT,
    })
    st = out["status"].map(norm)
    out["situacao"] = np.select([st.str.contains("VEND"), st.str.contains("NAO CONVERT|PERD"), st.str.contains("ANDAMENTO")],
                                ["vendido", "perdido", "aberto"], "aberto")
    return out[out["data"].notna()].reset_index(drop=True)


def aplicar_resolvedor(df, col, resolver, col_alt=None):
    if df is None or df.empty:
        return df
    df = df.copy()
    df["vendedor"] = df[col].map(resolver)
    if col_alt and col_alt in df.columns:
        falta = df["vendedor"].isna()
        df.loc[falta, "vendedor"] = df.loc[falta, col_alt].map(resolver)
    return df


def nomes_sem_vinculo(df, col):
    if df is None or df.empty or "vendedor" not in df.columns:
        return pd.Series(dtype=int)
    return df[df["vendedor"].isna()][col].value_counts()


# ─────────────────────────── cálculo ───────────────────────────
def _ating(real, meta):
    if not meta:
        return None
    return min(real / meta, 1.2)


def _status(real, meta, ritmo):
    """Semáforo honesto: mês fechado compara com a meta; mês aberto compara com o ritmo esperado."""
    if not meta:
        return "info", "Sem meta"
    if real >= meta:
        return "ok", "Meta atingida"
    esperado = meta * ritmo
    if ritmo < 1.0:
        return ("ok", "No ritmo") if real >= esperado * 0.95 else ("alerta", "Fora do ritmo")
    return ("atencao", "Quase lá") if real >= meta * 0.8 else ("alerta", "Abaixo da meta")


def _vazio(data=(), mes=(), num=(), txt=(), boo=()):
    """Tabela vazia com os tipos certos (senão .dt quebra quando a fonte ainda não foi enviada)."""
    cols = {}
    for c in data:
        cols[c] = pd.Series(dtype="datetime64[ns]")
    for c in mes:
        cols[c] = pd.Series(dtype="period[M]")
    for c in num:
        cols[c] = pd.Series(dtype="float64")
    for c in txt:
        cols[c] = pd.Series(dtype="object")
    for c in boo:
        cols[c] = pd.Series(dtype="bool")
    return pd.DataFrame(cols)


def metas_de(v, cfg):
    eq = (cfg.get("metas_equipe") or {}).get(v.get("equipe", "Caminhão")) or cfg["metas_padrao"]
    m = {**cfg["metas_padrao"], **eq, **{k: x for k, x in (v.get("metas") or {}).items() if x not in (None, "")}}
    if v.get("interno"):                     # vendedor interno: não faz visita nem recebe lead
        m["visitas"], m["prospeccao"] = None, None
    return m


def inicio_de(v):
    """Mês de início do vendedor no time (pd.Period) ou None."""
    try:
        return pd.Period(str(v.get("inicio")), freq="M") if v.get("inicio") else None
    except Exception:
        return None


def calcular(per, vendedores_cfg, cfg, vendas, consorcio, checkins, leads, mercado=None,
             carteiras=None, hoje=None, acessos=None, com_diagnostico=True, equipes_sem_vendas=(), ini_per=None):
    # Fonte que ainda não chegou = indicador "sem dados" (fora da nota e dos alertas), nunca "abaixo da meta".
    vazio = lambda df: df is None or len(df) == 0
    sem_dados = set()
    if vazio(checkins):
        sem_dados |= {"visitas", "prospeccao"}
    if vazio(consorcio):
        sem_dados.add("consorcio")
    if vazio(vendas):
        sem_dados.add("vendas")
    """Devolve {chave: resultado} para o mês `per`.
    mercado: {chave: dict} (de calcular_mercado no app); carteiras: {chave: set(cnpj)}."""
    pesos, metas_pad = cfg["pesos"], cfg["metas_padrao"]
    ini_per = ini_per or per
    n_meses = (per - ini_per).n + 1
    ritmo_ult = ritmo_do_mes(per, hoje)
    ritmo = (n_meses - 1 + ritmo_ult) / n_meses      # fração do período já decorrida
    ini, fim = ini_per.start_time, per.end_time
    seis = [per - i for i in range(5, -1, -1)]
    mercado, carteiras = mercado or {}, carteiras or {}
    res = {}
    for chave, v in vendedores_cfg.items():
        if not v.get("ativo", True):
            continue
        metas = metas_de(v, cfg)
        sem_fonte_vendas = v.get("equipe", "Caminhão") in equipes_sem_vendas or "vendas" in sem_dados
        if sem_fonte_vendas:
            metas = {**metas, "vendas": None}
        metas = {k: (None if k in sem_dados else x) for k, x in metas.items()}
        r = {"chave": chave, "nome": v.get("nome") or chave.title(), "equipe": v.get("equipe", "Caminhão"),
             "email": v.get("email", ""), "periodo": per, "periodo_ini": ini_per, "n_meses": n_meses, "ritmo": ritmo,
             "metas_mes": dict(metas), "interno": bool(v.get("interno")), "inicio": inicio_de(v),
             "metas": {k: (x * n_meses if x else x) for k, x in metas.items()}}
        iv = inicio_de(v)
        if iv is not None and iv > ini_per:          # entrou no time no meio do período: só cobra os meses dele
            n_at = max(0, (per - iv).n + 1)
            r["metas"] = {k: (x * n_at if x and n_at else None) for k, x in r["metas_mes"].items()}
        metas = r["metas"]

        # vendas
        vd = vendas[vendas["vendedor"] == chave] if vendas is not None and not vendas.empty else _vazio(data=["data"], num=["valor"], txt=["cliente", "modelo"])
        vd_m = vd[(vd["data"] >= ini) & (vd["data"] <= fim)]
        r["vendas"] = len(vd_m)
        r["faturamento"] = float(vd_m["valor"].sum()) if len(vd_m) else 0.0
        r["vendas_lista"] = vd_m.sort_values("data")[["data", "cliente", "modelo", "valor"]].to_dict("records") if len(vd_m) else []
        r["vendas_ano"] = int(((vd["data"].dt.year == per.year) & (vd["data"] <= fim)).sum()) if len(vd) else 0
        r["serie_vendas"] = [int(((vd["data"] >= p.start_time) & (vd["data"] <= p.end_time)).sum()) if len(vd) else 0 for p in seis]

        # consórcio
        cs = consorcio[consorcio["vendedor"] == chave] if consorcio is not None and not consorcio.empty else _vazio(mes=["mes"], num=["qt", "valor"])
        cs_m = cs[(cs["mes"] >= ini_per) & (cs["mes"] <= per)]
        r["consorcio"] = int(cs_m["qt"].sum()) if len(cs_m) else 0
        r["consorcio_valor"] = float(cs_m["valor"].sum()) if len(cs_m) else 0.0
        com = cs[cs["mes"] <= per]
        r["meses_sem_consorcio"] = None if com.empty else int((per - com["mes"].max()).n)
        r["consorcio_ano"] = int(cs[(cs["mes"].dt.year == per.year) & (cs["mes"] <= per)]["qt"].sum()) if len(cs) else 0

        # visitas / prospecção
        ck = checkins[checkins["vendedor"] == chave] if checkins is not None and not checkins.empty else _vazio(data=["data"], txt=["cnpj", "cliente", "nome_key"], boo=["sem_cnpj"])
        if "na_loja" in ck:
            r["checkins_loja"] = int(((ck["data"] >= ini) & (ck["data"] <= fim) & ck["na_loja"]).sum())
            ck = ck[~ck["na_loja"]]
        else:
            r["checkins_loja"] = 0
        ck_m = ck[(ck["data"] >= ini) & (ck["data"] <= fim)]
        _ant = ck[ck["data"] < ini]
        antes = set(_ant["cnpj"]) | set(_ant.get("nome_key", pd.Series(dtype=str)))
        cart = carteiras.get(chave, set())   # CNPJs e "N:nome" da carteira
        r["visitas"] = len(ck_m)
        r["checkin_sem_cnpj"] = float(ck_m["sem_cnpj"].mean()) if len(ck_m) and "sem_cnpj" in ck_m else 0.0
        r["clientes_visitados"] = ck_m["cnpj"].nunique()
        nk = ck_m["nome_key"] if "nome_key" in ck_m else ck_m["cnpj"]
        novos = ck_m[~ck_m["cnpj"].isin(antes) & ~nk.isin(antes) & ~ck_m["cnpj"].isin(cart) & ~nk.isin(cart)]
        novos = novos.drop_duplicates("cnpj")
        r["prospeccao"] = len(novos)
        r["prospeccao_lista"] = novos[["cliente", "data"]].to_dict("records")
        r["serie_visitas"] = [int(((ck["data"] >= p.start_time) & (ck["data"] <= p.end_time)).sum()) for p in seis]
        _v90 = ck[(ck["data"] > fim - pd.Timedelta(days=90)) & (ck["data"] <= fim)]
        vis90 = set(_v90["cnpj"]) | set(_v90.get("nome_key", pd.Series(dtype=str)))
        r["visitados_90d"] = vis90
        cart_cnpj = {c for c in cart if not str(c).startswith("N:")}
        r["carteira_tam"] = len(cart_cnpj)
        v6 = sum(r["serie_visitas"]); s6 = sum(r["serie_vendas"])
        r["visitas_por_venda"] = (v6 / s6) if s6 else None

        # leads do SDR
        ld = leads[leads["vendedor"] == chave] if leads is not None and not leads.empty else _vazio(data=["data"], txt=["situacao", "cliente", "empresa", "telefone", "segmento", "motivo_perda"])
        ld_m = ld[(ld["data"] >= ini) & (ld["data"] <= fim)]
        ld_a = ld[(ld["data"].dt.year == per.year) & (ld["data"] <= fim)]
        r["leads_mes"] = len(ld_m)
        r["leads_ano"] = len(ld_a)
        r["leads_vendidos_ano"] = int((ld_a["situacao"] == "vendido").sum()) if len(ld_a) else 0
        r["leads_conv"] = (r["leads_vendidos_ano"] / len(ld_a)) if len(ld_a) else None
        ab = ld[(ld["situacao"] == "aberto") & (ld["data"] <= fim) & (ld["data"] > fim - pd.Timedelta(days=365))].copy()
        if len(ab):
            ab["dias"] = (min(pd.Timestamp(hoje or _dt.date.today()), fim) - ab["data"]).dt.days.clip(lower=0)
            ab = ab.sort_values("dias", ascending=False)
        r["leads_abertos"] = len(ab)
        r["leads_parados_15d"] = int((ab["dias"] > 15).sum()) if len(ab) else 0
        r["leads_abertos_lista"] = ab[["cliente", "empresa", "telefone", "segmento", "dias"]].head(10).to_dict("records") if len(ab) else []
        perd = ld_a[ld_a["situacao"] == "perdido"]
        r["motivos_perda"] = perd["motivo_perda"].replace("", "Sem motivo informado").value_counts().head(3).to_dict() if len(perd) else {}

        # mês a mês dentro do período (para as tabelas do PDF)
        mm = metas_de(v, cfg)
        mm = {k: (None if (k in sem_dados or (k == "vendas" and sem_fonte_vendas)) else x) for k, x in mm.items()}
        mensal = []
        for i in range(n_meses):
            p_ = ini_per + i
            a_, b_ = p_.start_time, p_.end_time
            vdm = vd[(vd["data"] >= a_) & (vd["data"] <= b_)]
            csm = cs[cs["mes"] == p_]
            ckm = ck[(ck["data"] >= a_) & (ck["data"] <= b_)]
            ant_ = ck[ck["data"] < a_]
            antes_ = set(ant_["cnpj"]) | set(ant_.get("nome_key", pd.Series(dtype=str)))
            nk_ = ckm["nome_key"] if "nome_key" in ckm else ckm["cnpj"]
            nov_ = ckm[~ckm["cnpj"].isin(antes_) & ~nk_.isin(antes_) & ~ckm["cnpj"].isin(cart) & ~nk_.isin(cart)]
            ldm = ld[(ld["data"] >= a_) & (ld["data"] <= b_)]
            em_and = ritmo_do_mes(p_, hoje) < 1
            antes_inicio = r["inicio"] is not None and p_ < r["inicio"]
            mensal.append({"mes": p_, "em_andamento": em_and, "metas": {k: None for k in mm} if antes_inicio else mm,
                           "antes_inicio": antes_inicio,
                           "vendas": len(vdm), "faturamento": float(vdm["valor"].sum()) if len(vdm) else 0.0,
                           "visitas": len(ckm), "consorcio": int(csm["qt"].sum()) if len(csm) else 0,
                           "consorcio_valor": float(csm["valor"].sum()) if len(csm) else 0.0,
                           "prospeccao": int(nov_["cnpj"].nunique()), "leads": len(ldm),
                           "leads_vendidos": int((ldm["situacao"] == "vendido").sum()) if len(ldm) else 0})
        r["mensal"] = mensal

        # mercado (informativo)
        r["mercado"] = mercado.get(chave)

        # acesso ao app de emplacamentos (o vendedor está olhando a própria área?)
        # (situação de hoje: o relatório sai agora, então mede o hábito atual)
        ac = (acessos or {}).get(chave, [] if acessos is not None else None)   # sem login no app = sem acesso
        r["acesso_ultimo"], r["dias_sem_acesso"] = None, None
        if ac is not None:
            ref = pd.Timestamp(hoje or _dt.date.today())
            ult = [pd.Timestamp(x) for x in ac if x and pd.notna(pd.Timestamp(x))]
            r["acesso_ultimo"] = max(ult) if ult else None
            r["dias_sem_acesso"] = max(0, (ref - r["acesso_ultimo"]).days) if ult else 999

        # nota
        a = {k: _ating(r[k], metas.get(k)) for k in ("vendas", "visitas", "consorcio", "prospeccao")}
        def media(itens):
            tot = sum(p for k, p in itens if a[k] is not None)
            return (sum(a[k] * p for k, p in itens if a[k] is not None) / tot * 100) if tot else 0.0
        r["ating"] = a
        r["esforco"] = round(min(media([("visitas", pesos["visitas"]), ("prospeccao", pesos["prospeccao"])]), 100))
        r["resultado"] = round(min(media([("vendas", pesos["vendas"]), ("consorcio", pesos["consorcio"])]), 100))
        w = pesos["esforco_na_nota"] / 100
        # Mês em andamento: a nota é projetada pelo ritmo (senão todo dia 5 seria nota 10).
        fator = 1 / ritmo if 0 < ritmo < 1 else 1
        r["nota"] = int(round(min(100, (r["esforco"] * w + r["resultado"] * (1 - w)) * fator)))
        r["status"] = {k: _status(r[k], metas.get(k), ritmo) for k in ("vendas", "visitas", "consorcio", "prospeccao")}
        r["sem_fonte_vendas"] = sem_fonte_vendas
        r["sem_dados"] = sorted(sem_dados)
        for k in sem_dados:
            r["status"][k] = ("info", "Sem dados ainda")
        if sem_fonte_vendas and "vendas" not in sem_dados:
            r["status"]["vendas"] = ("info", "Sem fonte de vendas")
        r["quadrante"] = _quadrante(r["esforco"] * fator, r["resultado"] * fator)
        res[chave] = r

    _ranking(res)
    if com_diagnostico:
        for r in res.values():
            r["diagnostico"] = diagnosticar(r, res)
    return res


# ─────────────────────────── recorrência (meses seguidos) ───────────────────────────
INDICADORES = {
    "vendas": "abaixo da meta de vendas",
    "visitas": "abaixo da meta de visitas",
    "consorcio": "sem bater a meta de consórcio",
    "prospeccao": "sem bater a meta de prospecção",
}


def _falhou(r, ind):
    m = r["metas"]
    if ind in ("vendas", "visitas", "consorcio", "prospeccao"):
        return bool(m.get(ind)) and r[ind] < m[ind]
    if ind == "checkin":
        return r["visitas"] >= 5 and r["checkin_sem_cnpj"] >= 0.3
    if ind == "leads":
        return r["leads_parados_15d"] > 0
    return False


def recorrencia(series, inicio_fonte=None, inicio_vendedor=None):
    """series: resultados de calcular() do mais antigo ao mais novo (último = mês analisado).
    Conta meses SEGUIDOS de falha terminando no mês analisado. Mês em andamento não conta
    (exceto check-in e leads, que já dá para afirmar no meio do mês)."""
    out = {}
    atual = series[-1]
    for chave, r in atual.items():
        seq = {}
        for ind in INDICADORES:
            n = 0
            for res in reversed(series):
                x = res.get(chave)
                if x is None:
                    break
                ini_m = x["periodo"].start_time
                lim = (inicio_fonte or {}).get(ind)
                if inicio_fonte is not None and lim is None:
                    break                      # fonte ainda não enviada: não há sequência a contar
                if lim is not None and ini_m < lim:
                    break                      # antes da fonte existir não há como dizer
                lv = (inicio_vendedor or {}).get(chave)
                if lv is not None and x["periodo"].end_time < lv:
                    break                      # antes do vendedor começar
                if x["ritmo"] < 1:
                    if ind == "checkin" and _falhou(x, ind):
                        n += 1
                    continue
                if _falhou(x, ind):
                    n += 1
                else:
                    break
            seq[ind] = n
        sinais = []
        for ind, n in sorted(seq.items(), key=lambda t: -t[1]):
            if n >= 2:
                desde = (r["periodo"] - (n - 1))
                txt = f"{n} meses seguidos {INDICADORES[ind]} (desde {MESES_CURTO[desde.month].lower()}/{str(desde.year)[2:]})"
                sinais.append({"ind": ind, "meses": n, "texto": txt, "grave": n >= 3})
        d = r.get("dias_sem_acesso")
        if d is not None and d >= 30:
            txt = "Sem registro de acesso ao app de emplacamentos" if d >= 999 else f"{d} dias sem abrir o app de emplacamentos"
            sinais.insert(0, {"ind": "acesso", "meses": min(d, 999) // 30, "texto": txt, "grave": d >= 60})
        out[chave] = {"seq": seq, "sinais": sinais}
    return out


def _quadrante(esf, resu):
    if esf >= 80 and resu >= 80:
        return ("Alta performance", "Processo e resultado andando juntos. O desafio agora é sustentar.")
    if esf >= 80:
        return ("Esforço sem conversão", "A atividade está lá; o ponto é técnica de negociação e qualidade da carteira.")
    if resu >= 80:
        return ("Resultado sem processo", "Os números vieram, mas a atividade está baixa — isso não se sustenta.")
    return ("Atividade insuficiente", "Pouca rua e pouco fechamento. O primeiro passo é volume de visitas.")


def _ranking(res):
    for eq in {r["equipe"] for r in res.values()}:
        grupo = sorted([r for r in res.values() if r["equipe"] == eq], key=lambda r: (-r["nota"], -r["vendas"], r["nome"]))
        for i, r in enumerate(grupo, 1):
            r["posicao"], r["tamanho_equipe"] = i, len(grupo)
        med = lambda k: float(np.mean([g[k] for g in grupo])) if grupo else 0
        bench = {k: med(k) for k in ("vendas", "visitas", "prospeccao", "consorcio", "nota")}
        top = sorted(grupo, key=lambda r: -r["visitas"])[: max(1, len(grupo) // 3)]
        bench["visitas_top"] = float(np.mean([t["visitas"] for t in top])) if top else 0
        for r in grupo:
            r["equipe_media"] = bench


# ─────────────────────────── diagnóstico ───────────────────────────
def _curto(nome, n=30):
    t = str(nome).title().strip().rstrip(".")
    if len(t) <= n:
        return t
    t = t[:n].rsplit(" ", 1)[0]
    while t and len(t.split()[-1]) <= 2 and len(t.split()) > 1:
        t = t.rsplit(" ", 1)[0]
    return t


def diagnosticar(r, todos):
    """Regras objetivas → frases com número. Nada de opinião sem dado."""
    al, ok = [], []
    m, bench = r["metas"], r.get("equipe_media", {})
    seq = (r.get("recorrencia") or {}).get("seq", {})
    def serie(ind):
        n = seq.get(ind, 0)
        return f" É o {n}º mês seguido." if n >= 2 else ""
    fechado = r["ritmo"] >= 1.0
    falta = lambda k: max(0, m.get(k, 0) - r[k])
    mk = r.get("mercado") or {}

    # visitas
    if m.get("visitas") and r["status"]["visitas"][0] in ("alerta", "atencao"):
        txt = f"Você fez {r['visitas']} de {m['visitas']} visitas"
        if bench.get("visitas_top", 0) > r["visitas"]:
            txt += f"; o terço mais ativo da equipe fez {fmt_int(bench['visitas_top'])}"
        txt += "."
        if r["visitas_por_venda"]:
            nec = math.ceil(r["visitas_por_venda"] * m.get("vendas", 0))
            if nec <= m["visitas"] * 1.5:
                txt += (f" Nos últimos 6 meses você precisou de {r['visitas_por_venda']:.0f} visitas para cada venda — "
                        f"para bater {m.get('vendas', 0)} vendas, a conta pede cerca de {nec} visitas no mês.")
            else:
                txt += (f" Nos últimos 6 meses foram {r['visitas_por_venda']:.0f} visitas para cada venda: além do volume, "
                        f"falta converter — priorize clientes com compra prevista e propostas abertas.")
        meta_sem = math.ceil((r.get("metas_mes") or m).get("visitas", 0) / 4)          # meta semanal do acordo
        if fechado or r.get("n_meses", 1) > 1:
            sem = meta_sem
        else:                                                                         # mês em andamento: ritmo para alcançar
            sem = max(meta_sem, math.ceil(falta("visitas") / max(1, 4 * (1 - r["ritmo"]))))
        al.append({"peso": 90 + falta("visitas") + 10 * seq.get("visitas", 0), "titulo": f"Faltaram {falta('visitas')} visitas" if fechado else f"Faltam {falta('visitas')} visitas",
                   "texto": txt + serie("visitas"), "acao": f"Agendar {sem} visitas presenciais por semana, com check-in no CIMBB em cada uma."})
    elif m.get("visitas") and r["visitas"] >= m["visitas"]:
        ok.append(f"Visitas: {r['visitas']} no mês, meta de {m['visitas']} batida.")

    # olhando a própria área?
    d_ac = r.get("dias_sem_acesso")
    if d_ac is not None and d_ac >= 30:
        extra = ""
        if mk.get("area_mes"):
            extra = f" Só no mês, {mk.get('onde', 'sua área')} emplacou {mk['area_mes']} veículos — {mk['area_mes'] - mk['dn_mes']} na concorrência."
        al.append({"peso": 72 + min(d_ac, 120) // 6, "titulo": "Sem registro de acesso ao app de emplacamentos" if d_ac >= 999 else f"{d_ac} dias sem abrir o app de emplacamentos",
                   "texto": f"O app mostra quem está comprando {mk.get('onde_em', 'na sua área')}, quem da sua carteira foi para a concorrência e a lista da semana." + extra,
                   "acao": "Abrir o Vendedor 360 toda segunda-feira e trabalhar o Plano de Ataque da semana."})

    # repetição de clientes
    if r["visitas"] >= 10 and r["clientes_visitados"] and r["visitas"] / r["clientes_visitados"] >= 2.5:
        rep = r["visitas"] / r["clientes_visitados"]
        extra = f" Enquanto isso, {fmt_int(mk['parada_sem_visita'])} clientes da sua carteira estão sem comprar há 12 meses e sem visita há 90 dias." if mk.get("parada_sem_visita") else ""
        al.append({"peso": 70, "titulo": "Visitas concentradas nos mesmos clientes",
                   "texto": f"Foram {r['visitas']} visitas em apenas {r['clientes_visitados']} clientes ({rep:.1f} por cliente).{extra}",
                   "acao": "Trocar metade das visitas de relacionamento por clientes parados da lista da página 3."})

    # carteira comprando na concorrência
    if mk.get("cart_conc_n"):
        nomes = ", ".join(_curto(x["nome"]) for x in mk.get("perdidos", [])[:3])
        al.append({"peso": 80 + min(mk["cart_conc_veic"], 40), "titulo": f"{mk['cart_conc_n']} clientes seus compraram na concorrência",
                   "texto": f"Nos últimos 12 meses, {mk['cart_conc_n']} clientes da sua carteira emplacaram {mk['cart_conc_veic']} veículos em outras concessionárias"
                            + (f" — entre eles {nomes}." if nomes else "."),
                   "acao": "Ligar para os 3 primeiros da lista 'Recuperar' esta semana e entender o que a concorrência ofereceu."})

    # leads do SDR
    if r["leads_parados_15d"]:
        al.append({"peso": 75 + r["leads_parados_15d"], "titulo": f"{r['leads_parados_15d']} leads do SDR parados há mais de 15 dias",
                   "texto": f"Você tem {r['leads_abertos']} leads em andamento; {r['leads_parados_15d']} estão sem desfecho há mais de 15 dias." + serie("leads")
                            + (f" No ano, {r['leads_vendidos_ano']} de {r['leads_ano']} leads viraram venda ({r['leads_conv']:.0%})." if r["leads_conv"] is not None else ""),
                   "acao": "Dar retorno a cada lead aberto até sexta: vendido, perdido (com motivo) ou nova data de contato."})
    elif r["leads_ano"] and r["leads_conv"] is not None and r["leads_conv"] >= 0.1:
        ok.append(f"Leads: {r['leads_conv']:.0%} de conversão no ano ({r['leads_vendidos_ano']} de {r['leads_ano']}).")

    # consórcio
    if m.get("consorcio") and r["consorcio"] < m["consorcio"]:
        ms = r["meses_sem_consorcio"]
        tit = "Nenhum consórcio no mês" if ms in (None, 0) else f"{ms} meses sem vender consórcio"
        if ms is None:
            tit = "Nenhum consórcio vendido no ano"
        al.append({"peso": 60 + (ms or 6) * 3, "titulo": tit,
                   "texto": f"Meta de {m['consorcio']} cota por mês. No ano: {r['consorcio_ano']} cota(s)." + serie("consorcio"),
                   "acao": "Apresentar o consórcio como alternativa em toda proposta que não fechar no financiamento."})
    elif m.get("consorcio") and r["consorcio"] >= m["consorcio"]:
        ok.append(f"Consórcio: {r['consorcio']} cota(s) no mês ({brl(r['consorcio_valor'])}).")

    # prospecção
    if m.get("prospeccao") and r["status"]["prospeccao"][0] in ("alerta", "atencao"):
        extra = f" {mk.get('onde_em', 'Na sua área').capitalize()}, {mk['conquistar_n']} frotas sem cadastro emplacaram nos últimos 12 meses." if mk.get("conquistar_n") else ""
        al.append({"peso": 55 + falta("prospeccao") * 5, "titulo": "Nenhum cliente novo visitado" if r["prospeccao"] == 0 else (f"Só {r['prospeccao']} cliente novo visitado" if r["prospeccao"] == 1 else f"Só {r['prospeccao']} clientes novos visitados"),
                   "texto": f"Meta de {m['prospeccao']} clientes novos por mês (primeira visita, fora da carteira).{extra}" + serie("prospeccao"),
                   "acao": "Visitar 1 frota da lista 'Conquistar' por semana e cadastrar no CIMBB."})
    elif m.get("prospeccao") and r["prospeccao"] >= m["prospeccao"]:
        ok.append(f"Prospecção: {r['prospeccao']} clientes novos visitados.")

    # vendas
    if m.get("vendas") and r["status"]["vendas"][0] in ("alerta", "atencao") and seq.get("vendas", 0) >= 2:
        al.append({"peso": 100 + 10 * seq["vendas"], "titulo": f"{seq['vendas']} meses seguidos abaixo da meta de vendas",
                   "texto": f"Neste mês: {r['vendas']} de {m['vendas']}. Últimos 6 meses: {', '.join(map(str, r['serie_vendas']))}.",
                   "acao": "Revisar com o gestor as propostas abertas e fechar a agenda da semana com os clientes de recompra."})
    if m.get("vendas") and r["vendas"] >= m["vendas"]:
        ok.insert(0, f"Vendas: {r['vendas']} no mês, meta de {m['vendas']} batida ({brl(r['faturamento'])}).")
    elif m.get("vendas") and r["vendas"] > bench.get("vendas", 99):
        media_v = str(round(bench["vendas"], 1)).replace(".", ",")
        ok.append(f"Vendas acima da média da equipe ({r['vendas']} contra {media_v}).")
    if r.get("posicao") and r["posicao"] <= 3 and r.get("tamanho_equipe", 0) >= 4:
        ok.insert(0, f"{r['posicao']}º lugar na equipe {r['equipe']} neste mês.")

    al.sort(key=lambda x: -x["peso"])
    return {"alertas": al[:4], "pontos_fortes": ok[:3],
            "compromissos": [a["acao"] for a in al[:3]] or ["Manter o ritmo de visitas e prospecção do mês."]}


# ─────────────────────────── mercado (emplacamentos) ───────────────────────────
_RX_NAO_CLIENTE = r"MERCEDES.?BENZ|DAIMLER|SCANIA|VOLVO|VOLKSWAGEN|IVECO|\bDAF\b|DE ?NIGRIS|MAN LATIN"


def calcular_mercado(chave, per, df_emp, df_cart_v, univ, is_denigris, visitados_90d=frozenset(), cnpjs_todas_carteiras=frozenset(),
                     ini_per=None):
    """univ: emplacamentos da área do vendedor (já com carteira extra e sem conflito, como no Vendedor 360).
    df_cart_v: linhas da carteira do vendedor (com CNPJ_NORM)."""
    out = {}
    fim = per.end_time
    ini12 = fim - pd.DateOffset(months=12)
    dcol = "Data emplacamento"
    um = univ[(univ[dcol] >= (ini_per or per).start_time) & (univ[dcol] <= fim)]   # no período apurado
    u12 = univ[(univ[dcol] > ini12) & (univ[dcol] <= fim)]
    dn_m, dn_12 = is_denigris(um["Concessionário"]), is_denigris(u12["Concessionário"])
    out["area_mes"], out["dn_mes"] = len(um), int(dn_m.sum())
    out["share_mes"] = out["dn_mes"] / out["area_mes"] if out["area_mes"] else None
    out["area_12m"], out["dn_12m"] = len(u12), int(dn_12.sum())
    out["share_12m"] = out["dn_12m"] / out["area_12m"] if out["area_12m"] else None
    out["concorrentes_mes"] = um[~dn_m]["Concessionário"].astype(str).str.title().str[:30].value_counts().head(3).to_dict()
    out["concorrentes_12m"] = u12[~dn_12]["Concessionário"].astype(str).str.title().str[:30].value_counts().head(3).to_dict()
    out["base_ate"] = df_emp[dcol].max()

    cart = set(df_cart_v["CNPJ_NORM"].dropna().astype(str)) if df_cart_v is not None and len(df_cart_v) else set()
    vis = set(visitados_90d)
    nomes_cart = {}
    if df_cart_v is not None and len(df_cart_v) and "Nome" in df_cart_v.columns:
        nomes_cart = dict(zip(df_cart_v["CNPJ_NORM"].astype(str), "N:" + df_cart_v["Nome"].map(norm_empresa)))
    e12 = df_emp[(df_emp[dcol] > ini12) & (df_emp[dcol] <= fim) & df_emp["CNPJ_NORM"].isin(cart)].copy()
    e12["_dn"] = is_denigris(e12["Concessionário"])
    conc = e12[~e12["_dn"] & ~e12["NOMEPROPRIETARIO"].astype(str).str.upper().str.contains(_RX_NAO_CLIENTE, regex=True, na=False)]
    g = conc.groupby("CNPJ_NORM").agg(nome=("NOMEPROPRIETARIO", "last"), veic=("Chassi", "count"),
                                      conc=("Concessionário", lambda x: x.mode().iat[0] if len(x.mode()) else ""),
                                      modelo=("Modelo", "last"), ult=(dcol, "max")).sort_values("veic", ascending=False)
    out["cart_conc_n"], out["cart_conc_veic"] = len(g), int(g["veic"].sum()) if len(g) else 0
    out["perdidos"] = [{"nome": str(x.nome), "conc": str(x.conc).title()[:26], "veic": int(x.veic), "modelo": str(x.modelo)[:22],
                        "ult": x.ult, "visitado": (i in vis) or (nomes_cart.get(i) in vis)} for i, x in g.head(10).iterrows()]

    compradores = set(e12["CNPJ_NORM"])
    parada = cart - compradores
    out["carteira_tam"], out["parada_n"] = len(cart), len(parada)
    sem_visita = {c for c in parada if c not in vis and nomes_cart.get(c) not in vis}
    out["parada_sem_visita"] = len(sem_visita)
    hist = df_emp[df_emp["CNPJ_NORM"].isin(sem_visita)].groupby("CNPJ_NORM").agg(
        nome=("NOMEPROPRIETARIO", "last"), total=("Chassi", "count"), ult=(dcol, "max"), cidade=("NO_CIDADE", "last"))
    hist = hist.sort_values("total", ascending=False)
    out["reativar"] = [{"nome": str(x.nome), "total": int(x.total), "ult": x.ult, "cidade": str(x.cidade).title()} for _, x in hist.head(8).iterrows()]

    todos_cart = set(cnpjs_todas_carteiras)
    fora = u12[~u12["CNPJ_NORM"].isin(cart | todos_cart) & ~dn_12
               & ~u12["NOMEPROPRIETARIO"].astype(str).str.upper().str.contains(_RX_NAO_CLIENTE, regex=True, na=False)]
    gf = fora.groupby("CNPJ_NORM").agg(nome=("NOMEPROPRIETARIO", "last"), veic=("Chassi", "count"),
                                       conc=("Concessionário", lambda x: x.mode().iat[0] if len(x.mode()) else ""),
                                       cidade=("NO_CIDADE", "last")).sort_values("veic", ascending=False)
    out["conquistar_n"] = len(gf)
    out["conquistar"] = [{"nome": str(x.nome), "veic": int(x.veic), "conc": str(x.conc).title()[:26], "cidade": str(x.cidade).title()} for _, x in gf.head(8).iterrows()]
    return out


def calcular_com_historico(per, vendedores_cfg, cfg, vendas, consorcio, checkins, leads,
                           carteiras=None, hoje=None, acessos=None, n=12, equipes_sem_vendas=(), ini_per=None):
    """Mês analisado + n-1 anteriores (sem mercado) → sinais de recorrência. Diagnóstico fica para depois
    do mercado ser anexado (chame diagnosticar)."""
    series = [calcular(per - i, vendedores_cfg, cfg, vendas, consorcio, checkins, leads, carteiras=carteiras,
                       hoje=hoje, acessos=acessos if i == 0 else None, com_diagnostico=False,
                       equipes_sem_vendas=equipes_sem_vendas)
              for i in range(n - 1, -1, -1)]
    def _ini(df, col="data"):
        return df[col].min() if df is not None and len(df) and col in df else None
    ck_ini = _ini(checkins)
    cs_ini = pd.Timestamp(year=consorcio["mes"].min().year, month=1, day=1) if consorcio is not None and len(consorcio) else None
    ini_f = {"vendas": _ini(vendas), "visitas": ck_ini, "checkin": ck_ini, "consorcio": cs_ini,
             "prospeccao": (ck_ini + pd.DateOffset(months=1)) if ck_ini is not None else None}
    ini_v = {}
    for df in (vendas, checkins):
        if df is not None and len(df) and "vendedor" in df:
            for k, d in df.dropna(subset=["vendedor"]).groupby("vendedor")["data"].min().items():
                ini_v[k] = min(ini_v.get(k, d), d)
    for k, v in vendedores_cfg.items():          # início informado no cadastro manda
        iv = inicio_de(v)
        if iv is not None:
            ini_v[k] = iv.start_time
    rec = recorrencia(series, ini_f, ini_v)
    atual = series[-1]
    if ini_per is not None and ini_per != per:      # período de 2+ meses ou acumulado do ano
        atual = calcular(per, vendedores_cfg, cfg, vendas, consorcio, checkins, leads, carteiras=carteiras, hoje=hoje,
                         acessos=acessos, com_diagnostico=False, equipes_sem_vendas=equipes_sem_vendas, ini_per=ini_per)
    for k, r in atual.items():
        r["recorrencia"] = rec[k]
        r["historico"] = [{"mes": str(s_[k]["periodo"]), "nota": s_[k]["nota"], "vendas": s_[k]["vendas"],
                           "visitas": s_[k]["visitas"], "consorcio": s_[k]["consorcio"], "prospeccao": s_[k]["prospeccao"],
                           "checkin_sem_cnpj": s_[k]["checkin_sem_cnpj"], "leads_parados": s_[k]["leads_parados_15d"]}
                          for s_ in series[-6:] if k in s_]
    return atual
