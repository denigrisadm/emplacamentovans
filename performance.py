"""Aba 🏁 Performance — o mesmo código roda no app de Caminhão e no app de Vans (ctx["equipe"]).

Chamado por super_app_v2.py:  performance.render(ctx)  e  performance.admin_fotos(ctx)
ctx traz os dados do app de Caminhões (emplacamentos, área, carteira, usuários, acessos) e funções auxiliares.
A base de Vans é lida do repositório do app de Vans (GH_REPO_VANS, padrão denigrisadm/emplacamentovans).

Rotina mensal:
  • Vendas e leads: Google Sheets ao vivo (ou upload).
  • Consórcio e check-ins: upload na aba 📥 Fontes.
  • No 1º dia útil do mês, quem da gestão abrir a aba gera o FECHAMENTO do mês anterior (preliminar se faltar
    fonte; vira final sozinho quando as fontes ficam completas). O fechamento congela os números do mês.
  • ✉️ Envio: cada vendedor tem um rascunho do Outlook (.eml) com PDF, e-mail, gestor em cópia e texto prontos.
"""
import io, os, json, base64, hashlib, zipfile, datetime as _dt, urllib.request, urllib.parse
from email.message import EmailMessage
import numpy as np
import pandas as pd
import streamlit as st
import perf_engine as pe
import perf_pdf

PERF_DIR = os.path.join("data", "performance")
FONTES = {"vendas": "vendas.bin", "leads": "leads.bin",
          "consorcio": "consorcio.xlsx", "checkins": "checkins.xlsx"}
DESC = {"vendas": "Vendas Caminhão · DASHBOARD › FATURAMENTO", "vendas_van": "Vendas Van · MAPA DE VANS (uma aba por mês)",
        "leads": "Leads do SDR · Controle de Indicações › BASE_LEADS",
        "consorcio": "Consórcio · Excel da Mercabenco", "checkins": "Visitas · Atividades Registradas (CIMBB)"}
FRASE_PADRAO = "“Os planos do diligente tendem à abundância.” — Provérbios 21:5"
def _agora():
    """Hora de Brasília (o servidor do Streamlit roda em UTC)."""
    from zoneinfo import ZoneInfo
    return _dt.datetime.now(ZoneInfo("America/Sao_Paulo")).replace(tzinfo=None)


EQUIPE_APP = "Caminhão"     # trocado por configurar(ctx): cada app cuida só da sua equipe
EQUIPES = [EQUIPE_APP]


def configurar(ctx):
    """Define a equipe deste app (Caminhão no app de emplacamentos; Van no app de Vans)."""
    global EQUIPE_APP, EQUIPES
    EQUIPE_APP = ctx.get("equipe") or "Caminhão"
    EQUIPES = [EQUIPE_APP]
    if EQUIPE_APP == "Van":
        DESC["vendas"] = "Vendas Van · MAPA DE VANS (uma aba por mês)"


# ═════════════════════════ armazenamento (local + GitHub) ═════════════════════════
def _secret(nome, padrao=""):
    try:
        return st.secrets.get(nome, padrao) or padrao
    except Exception:
        return padrao


def _gh():
    return _secret("GH_TOKEN"), _secret("GH_REPO"), _secret("GH_BRANCH", "principal")


def _gh_get(repo, branch, caminho, token=""):
    q = urllib.parse.quote(caminho)
    h = {"Accept": "application/vnd.github.raw", "User-Agent": "denigris-app"}
    if token:
        h["Authorization"] = f"token {token}"
    for url in (f"https://api.github.com/repos/{repo}/contents/{q}?ref={branch}",
                f"https://raw.githubusercontent.com/{repo}/{branch}/{q}"):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=90) as r:
                return r.read()
        except Exception:
            continue
    return None


def ler(rel):
    local = os.path.join(PERF_DIR, rel)
    if os.path.exists(local):
        with open(local, "rb") as f:
            return f.read()
    token, repo, branch = _gh()
    if not (token and repo):
        return None
    dados = _gh_get(repo, branch, f"data/performance/{rel}", token)
    if dados is not None:
        os.makedirs(os.path.dirname(local), exist_ok=True)
        with open(local, "wb") as f:
            f.write(dados)
    return dados


def gravar(ctx, rel, dados, msg=None):
    local = os.path.join(PERF_DIR, rel)
    os.makedirs(os.path.dirname(local), exist_ok=True)
    with open(local + ".tmp", "wb") as f:
        f.write(dados)
    os.replace(local + ".tmp", local)
    token, repo, branch = _gh()
    if not (token and repo):
        return False, "GitHub não configurado (GH_TOKEN/GH_REPO): salvo só até o app reiniciar."
    return ctx["gh_put_grande"](repo, token, branch, f"data/performance/{rel}", dados, msg or f"performance: {rel}")


def _json(rel, padrao):
    b = ler(rel)
    try:
        return json.loads(b.decode("utf-8")) if b else padrao
    except Exception:
        return padrao


# ═════════════════════════ base de Vans (outro app) ═════════════════════════
@st.cache_resource(ttl=3600, show_spinner="Carregando a base do app de Vans…")
def base_vans():
    repo = _secret("GH_REPO_VANS", "denigrisadm/emplacamentovans")
    repo = repo if "/" in repo else f"denigrisadm/{repo}"
    branch = _secret("GH_BRANCH_VANS", "main")
    token = _secret("GH_TOKEN_VANS") or _secret("GH_TOKEN")
    out = {"erro": "", "emp": None, "cart": None, "users": {}, "ultimo": {}, "ativos": []}
    try:
        b = _gh_get(repo, branch, "data/EMPLACAMENTOS_VANS.parquet", token)
        if b:
            emp = pd.read_parquet(io.BytesIO(b))
            emp["CNPJ_NORM"] = emp["CPFCNPJPROPRIETARIO"].astype(str).str.replace(r"\D", "", regex=True)
            sem = emp["CNPJ_NORM"].str.len() < 11
            emp.loc[sem, "CNPJ_NORM"] = "PF-" + emp.loc[sem, "Chassi"].astype(str)
            d = pd.to_datetime(emp["Data emplacamento"], dayfirst=True, errors="coerce")
            if d.isna().mean() > 0.5:
                d = pd.to_datetime(emp["Data emplacamento"], errors="coerce")
            emp["Data emplacamento"] = d
            out["emp"] = emp.dropna(subset=["Data emplacamento"]).drop_duplicates("Chassi", keep="last").reset_index(drop=True)
        else:
            out["erro"] += "Sem EMPLACAMENTOS_VANS.parquet. "
        b = _gh_get(repo, branch, "data/CARTEIRA_VANS.xlsx", token)
        if b:
            cart = pd.read_excel(io.BytesIO(b))
            cart.columns = [str(c).strip() for c in cart.columns]
            cart["CNPJ_NORM"] = cart["CPF/CNPJ"].astype(str).str.replace(r"\D", "", regex=True)
            cart["_V"] = cart["VENDEDOR"].map(pe.norm)
            out["cart"] = cart
        b = _gh_get(repo, branch, "data/users.json", token)
        if b:
            out["users"] = json.loads(b.decode("utf-8"))
        b = _gh_get(repo, "registro-acessos", "data/acessos.json", token)
        if b:
            out["ultimo"] = json.loads(b.decode("utf-8")).get("ultimo", {})
        # mesma distribuição dos não cadastrados que o app de Vans usa (hash do CNPJ entre os vendedores ativos)
        import unicodedata, re as _re
        def _ns(s):
            s = unicodedata.normalize("NFKD", str(s).upper().strip())
            return _re.sub(r"\s+", " ", "".join(c for c in s if not unicodedata.combining(c)))
        out["ativos"] = sorted({_ns(u.get("consultor_key") or u.get("nome", "")) for u in out["users"].values()
                                if u.get("perfil") == "vendedor"} - {""})
        if out["emp"] is not None and out["cart"] is not None and out["ativos"]:
            at, emp = out["ativos"], out["emp"]
            fora = ~emp["CNPJ_NORM"].isin(set(out["cart"]["CNPJ_NORM"]))
            emp["_DIST"] = ""
            emp.loc[fora, "_DIST"] = emp.loc[fora, "CNPJ_NORM"].map(
                lambda c: pe.norm(at[int(hashlib.md5(str(c).encode()).hexdigest(), 16) % len(at)]))
    except Exception as e:
        out["erro"] += f"Falha ao ler o app de Vans: {e}"
    return out


# ═════════════════════════ configuração ═════════════════════════
def carregar_cfg(ctx):
    if "perf_cfg" in st.session_state:
        return st.session_state.perf_cfg
    cfg = _json("config.json", {})
    base = json.loads(json.dumps(pe.DEFAULT_CFG))
    for k, v in base.items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            for kk, vv in v.items():
                cfg[k].setdefault(kk, vv)
        cfg.setdefault(k, v)
    cfg.setdefault("frase", FRASE_PADRAO)
    # Migração: metas antigas (6 vendas / 3 prospecção) → acordo atual 3 vendas, 48 check-ins, 1 cota, prospecção informativa
    me = cfg.get("metas_equipe", {}).get(EQUIPE_APP)
    if me in ({"vendas": 6, "visitas": 48, "consorcio": 1, "prospeccao": 3}, {"vendas": 3, "visitas": 48, "consorcio": 1, "prospeccao": 3}):
        cfg["metas_equipe"][EQUIPE_APP] = dict(pe.DEFAULT_CFG["metas_equipe"][EQUIPE_APP])
    if cfg.get("metas_padrao") == {"vendas": 3, "visitas": 48, "consorcio": 1, "prospeccao": 3}:
        cfg["metas_padrao"] = dict(pe.DEFAULT_CFG["metas_padrao"])
    vend = cfg["vendedores"]
    for nome_exib, chave in ctx["lista_vendedores"]():
        chave = pe.norm(chave)
        if chave and chave not in vend:
            vend[chave] = {"nome": nome_exib, "equipe": EQUIPE_APP, "email": "", "ativo": True, "metas": {},
                           "aliases": pe.aliases_padrao(chave)}
    for chave, v in vend.items():     # início no time e vendedor interno confirmados pelo gestor (só preenche se vazio)
        if chave in pe.SEED_INICIO and not v.get("inicio") and not v.get("_inicio_editado"):
            v["inicio"] = pe.SEED_INICIO[chave]
        if chave in pe.SEED_INTERNOS and "interno" not in v:
            v["interno"] = True
    for chave, v in vend.items():     # completa apelidos conhecidos (grafias das planilhas) sem apagar os do gestor
        extra = [x for x in pe.aliases_padrao(chave, v.get("nome", "")) if x not in (v.get("aliases") or [])]
        if extra:
            v["aliases"] = list(v.get("aliases") or []) + extra
    for u in []:                      # vendedores de Van ficam no app de Vans
        if u.get("perfil") != "vendedor":
            continue
        chave = pe.norm(u.get("consultor_key") or u.get("nome", ""))
        if chave and chave not in vend:
            vend[chave] = {"nome": str(u.get("nome", chave)).title(), "equipe": "Van", "email": "", "ativo": True,
                           "metas": {}, "aliases": pe.aliases_padrao(chave)}
    st.session_state.perf_cfg = cfg
    return cfg


def salvar_cfg(ctx, cfg):
    st.session_state.perf_cfg = cfg
    st.session_state.pop("_perf_calc", None)
    return gravar(ctx, "config.json", json.dumps(cfg, ensure_ascii=False, indent=2, default=str).encode("utf-8"), "performance: configuração")


def carregar_fotos():
    if "perf_fotos" not in st.session_state:
        st.session_state.perf_fotos = _json("fotos.json", {})
    return st.session_state.perf_fotos


def _abrir_img(arquivo):
    from PIL import Image, ImageOps
    if hasattr(arquivo, "seek"):
        arquivo.seek(0)
    return ImageOps.exif_transpose(Image.open(arquivo)).convert("RGB")


def preparar_foto(arquivo, zoom=1.0, dx=0, dy=None):
    """Recorte quadrado: zoom 1–3 (aproxima), dx/dy de -100 a 100 (move o enquadramento).
    dy=None usa o padrão: retrato vertical sobe para o rosto."""
    im = _abrir_img(arquivo)
    w, h = im.size
    lado = min(w, h) / max(1.0, float(zoom))
    if dy is None:
        dy = -45 if h > w * 1.15 else 0
    cx = w / 2 + (dx / 100) * (w - lado) / 2
    cy = h / 2 + (dy / 100) * (h - lado) / 2
    x0 = int(max(0, min(w - lado, cx - lado / 2)))
    y0 = int(max(0, min(h - lado, cy - lado / 2)))
    im = im.crop((x0, y0, x0 + int(lado), y0 + int(lado))).resize((360, 360))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=88)
    return base64.b64encode(b.getvalue()).decode()


def _previa_circular(b64, tam=150):
    from PIL import Image, ImageDraw
    im = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB").resize((tam, tam))
    masc = Image.new("L", (tam, tam), 0)
    ImageDraw.Draw(masc).ellipse((0, 0, tam, tam), fill=255)
    out = Image.new("RGBA", (tam, tam), (255, 255, 255, 0))
    out.paste(im, (0, 0), masc)
    b = io.BytesIO()
    out.save(b, "PNG")
    return b.getvalue()


def editor_foto(ctx, chave, nome, prefixo):
    """Envio da foto com enquadramento: zoom e posição, com prévia redonda igual ao PDF."""
    arq = st.file_uploader(f"Foto de {nome} (JPG/PNG)", type=["jpg", "jpeg", "png"], key=f"{prefixo}_up_{chave}")
    if arq is None:
        return
    im = _abrir_img(arq)
    retrato = im.size[1] > im.size[0] * 1.15
    c1, c2 = st.columns([2, 1])
    with c1:
        zoom = st.slider("Aproximar", 1.0, 3.0, 1.6 if retrato else 1.0, 0.05, key=f"{prefixo}_z_{chave}")
        dx = st.slider("Mover para os lados (esquerda ↔ direita)", -100, 100, 0, 5, key=f"{prefixo}_x_{chave}")
        dy = st.slider("Mover para cima ou para baixo (cima ↕ baixo)", -100, 100, -45 if retrato else 0, 5, key=f"{prefixo}_y_{chave}")
    b64 = preparar_foto(arq, zoom, dx, dy)
    with c2:
        st.image(_previa_circular(b64), caption="Como vai sair no PDF", width=150)
    if st.button("💾 Salvar foto", key=f"{prefixo}_salvar_{chave}", type="primary"):
        fotos = carregar_fotos()
        fotos[chave] = b64
        ok, err = gravar(ctx, "fotos.json", json.dumps(fotos).encode("utf-8"), "performance: foto")
        st.success("Foto salva.") if ok else st.warning(err)


def salvar_foto(ctx, chave, arquivo):
    fotos = carregar_fotos()
    fotos[chave] = preparar_foto(arquivo)
    return gravar(ctx, "fotos.json", json.dumps(fotos).encode("utf-8"), "performance: foto")


# ═════════════════════════ fontes ═════════════════════════
def _tem_google():
    try:
        return "gcp_service_account" in st.secrets
    except Exception:
        return False


@st.cache_data(ttl=900, show_spinner="Lendo Google Sheets…")
def _google_df(sheet_id, aba):
    import gspread
    gc = gspread.service_account_from_dict(dict(st.secrets["gcp_service_account"]))
    vals = gc.open_by_key(sheet_id).worksheet(aba).get_all_values()
    larg = max((len(l) for l in vals), default=0)
    return pd.DataFrame([l + [None] * (larg - len(l)) for l in vals])


@st.cache_data(show_spinner=False)
def _parse(tipo, dados_hash, _dados, nome=""):
    if tipo in ("vendas", "vendas_van"):
        return pe.ler_vendas(_dados)
    if tipo == "leads":
        return pe.ler_leads(_dados)
    if tipo == "consorcio":
        return pe.ler_consorcio(_dados, nome_arquivo=nome)
    if tipo == "checkins":
        return pe.ler_checkins(_dados)


def obter_fontes(cfg):
    meta = _json("fontes_meta.json", {})
    out = {}
    for tipo, arq in FONTES.items():
        df, origem, erro = None, "", ""
        g = cfg.get("fontes_google", {}).get(tipo)
        if g and g.get("id") and _tem_google() and not (tipo == "vendas" and EQUIPE_APP != "Caminhão"):
            try:
                raw = _google_df(g["id"], g["aba"])
                df = _parse(tipo, f"g{len(raw)}{hashlib.md5(raw.tail(80).to_csv().encode()).hexdigest()}", raw)
                origem = f"Google Sheets ao vivo · aba {g['aba']}"
            except Exception as e:
                erro = f"Google Sheets falhou: {e}"
        if df is None:
            b = ler(arq)
            if b:
                try:
                    m = meta.get(tipo, {})
                    df = _parse(tipo, hashlib.md5(b).hexdigest(), b, m.get("nome", ""))
                    origem = f"Arquivo · {m.get('nome', '')} · enviado {m.get('quando', '')}"
                except Exception as e:
                    erro = (erro + " | " if erro else "") + f"Arquivo inválido: {e}"
        out[tipo] = (df, origem, erro)
    return out, meta


def prontidao(per, fontes, meta):
    """O que falta para fechar o mês `per`? → lista (fonte, ok, detalhe)."""
    fim = per.end_time.normalize()
    ult_util = pd.Timestamp(np.busday_offset(fim.date(), 0, roll="backward"))
    itens = []

    def maxd(t):
        df = fontes[t][0]
        return df["data"].max() if df is not None and len(df) else None
    d = maxd("vendas")
    itens.append((f"Vendas {EQUIPE_APP}", d is not None and d >= fim - pd.Timedelta(days=6),
                  f"última venda em {d:%d/%m}" if d is not None else "sem dados"))
    d = maxd("checkins")
    itens.append(("Check-ins", d is not None and d >= ult_util,
                  f"visitas até {d:%d/%m}" if d is not None else "sem arquivo"))
    q = meta.get("consorcio", {}).get("quando", "")
    qd = pd.to_datetime(q, dayfirst=True, errors="coerce") if q else pd.NaT
    itens.append(("Consórcio", pd.notna(qd) and qd > fim, f"arquivo enviado em {q}" if q else "sem arquivo"))
    d = maxd("leads")
    itens.append(("Leads do SDR", d is not None and d >= fim - pd.Timedelta(days=10),
                  f"último lead em {d:%d/%m}" if d is not None else "sem dados"))
    return itens


# ═════════════════════════ cálculo ═════════════════════════
def _set_cart(g):
    s_ = set(g["CNPJ_NORM"].dropna().astype(str))
    if "Nome" in g.columns:
        s_ |= set("N:" + g["Nome"].map(pe.norm_empresa))
    return s_


def _carteiras(ctx):
    out = {}
    df_cart = ctx["df_cart"]
    if df_cart is not None:
        for k, g in df_cart.assign(_v=df_cart["VENDEDOR"].map(pe.norm)).groupby("_v"):
            out[k] = _set_cart(g)
    return out


def _acessos(ctx):
    """{chave_vendedor: [datas de acesso]} dos dois apps."""
    out = {}
    ult = ctx.get("acessos_ultimo") or {}
    for login, u in (ctx.get("users") or {}).items():
        if u.get("perfil") == "vendedor":
            k = pe.norm(u.get("consultor_key") or u.get("nome", ""))
            out.setdefault(k, []).extend([x for x in (ult.get(login), u.get("ultimo_acesso")) if x])
    return out


def _chave_app(ctx, chave):
    """Chave do cadastro (sem pontuação) → nome exato usado na Área/Carteira do app (ex.: 'SIMONE A. TAUBER LIVIDATTI')."""
    mapa = st.session_state.get("_perf_chaves_app")
    if mapa is None:
        mapa = {pe.norm(k): k for _, k in ctx["lista_vendedores"]()}
        st.session_state["_perf_chaves_app"] = mapa
    return mapa.get(chave, chave)


def _mercado_caminhao(ctx, chave, per, visitados, ini_per=None):
    df_emp, df_area, df_cart = ctx["df_emp"], ctx["df_area"], ctx["df_cart"]
    if df_emp is None or df_area is None:
        return None
    chave = _chave_app(ctx, chave)
    munic, cep_r = ctx["get_munic_area"](chave, df_area)
    area = ctx["emp_da_area"](df_emp, munic, cep_r, consultor=chave)
    if df_cart is not None:
        vend = ctx["norm_str_series"](df_cart["VENDEDOR"])
        cart_v = df_cart[vend == chave]
        meus = set(cart_v["CNPJ_NORM"].dropna())
        extra = df_emp[df_emp["CNPJ_NORM"].isin(meus) & ~df_emp.index.isin(area.index)]
        conflito = set(df_cart[vend != chave]["CNPJ_NORM"].dropna()) - meus
        univ = pd.concat([area, extra])
        univ = univ[~univ["CNPJ_NORM"].isin(conflito)]
        todos = set(df_cart["CNPJ_NORM"].dropna())
    else:
        cart_v, univ, todos = pd.DataFrame(columns=["CNPJ_NORM", "Nome"]), area, set()
    return pe.calcular_mercado(chave, per, df_emp, cart_v, univ, ctx["is_denigris"], visitados, todos, ini_per)


def _mercado_van(ctx, chave, per, visitados, ini_per=None):
    bv = base_vans()
    emp, cart = bv["emp"], bv["cart"]
    if emp is None or cart is None:
        return None
    cart_v = cart[cart["_V"] == chave]
    meus = set(cart_v["CNPJ_NORM"])
    univ = emp[emp["CNPJ_NORM"].isin(meus) | (emp.get("_DIST", "") == chave)]
    return pe.calcular_mercado(chave, per, emp, cart_v, univ, ctx["is_denigris"], visitados, set(cart["CNPJ_NORM"]), ini_per)


def calcular_tudo(ctx, cfg, per, ini_per=None):
    ini_per = ini_per or per
    fontes, meta = obter_fontes(cfg)
    sig = hashlib.md5(json.dumps([str(per), str(ini_per), {t: (len(f[0]) if f[0] is not None else 0, f[1]) for t, f in fontes.items()},
                                  cfg["vendedores"], cfg["metas_equipe"], cfg["pesos"], _agora().date()],
                                 default=str, sort_keys=True).encode()).hexdigest()
    cache = st.session_state.setdefault("_perf_calc", {})
    if sig in cache:
        return cache[sig], fontes, meta
    vend_cfg = {k: v for k, v in cfg["vendedores"].items() if v.get("equipe", EQUIPE_APP) == EQUIPE_APP}
    R = pe.ResolvedorNomes(vend_cfg)
    vendas = fontes["vendas"][0]
    vendas = pe.aplicar_resolvedor(vendas, "vendedor_bruto", R, "codigo")
    cons = pe.aplicar_resolvedor(fontes["consorcio"][0], "vendedor_bruto", R)
    ck = pe.aplicar_resolvedor(fontes["checkins"][0], "vendedor_bruto", R)
    ck = pe.marcar_loja(ck, cfg.get("enderecos_excluidos") or pe.DEFAULT_CFG["enderecos_excluidos"])
    ld = pe.aplicar_resolvedor(fontes["leads"][0], "consultor_bruto", R)
    sem_vendas = ()
    res = pe.calcular_com_historico(per, vend_cfg, cfg, vendas, cons, ck, ld, carteiras=_carteiras(ctx),
                                    acessos=_acessos(ctx), equipes_sem_vendas=sem_vendas, ini_per=ini_per)
    erros = []
    for chave, r in res.items():
        try:
            r["mercado"] = (ctx.get("mercado") or _mercado_caminhao)(ctx, chave, per, frozenset(r["visitados_90d"]), ini_per)
        except Exception as e:
            r["mercado"] = None
            erros.append(f"Mercado {r['nome']}: {e}")
    for r in res.values():
        r["diagnostico"] = pe.diagnosticar(r, res)
    out = {"res": res, "erros": erros, "sem_vendas": sem_vendas, "sem_vinculo": {
        "Vendas": pe.nomes_sem_vinculo(vendas, "vendedor_bruto"), "Consórcio": pe.nomes_sem_vinculo(cons, "vendedor_bruto"),
        "Check-in": pe.nomes_sem_vinculo(ck, "vendedor_bruto"), "Leads": pe.nomes_sem_vinculo(ld, "consultor_bruto")}}
    cache.clear()
    cache[sig] = out
    return out, fontes, meta


# ═════════════════════════ fechamento do mês (números congelados) ═════════════════════════
def _enc(o):
    if isinstance(o, pd.Period):
        return {"__p": str(o)}
    if isinstance(o, (pd.Timestamp, _dt.datetime, _dt.date)):
        return None if pd.isna(o) else {"__t": pd.Timestamp(o).isoformat()}
    if isinstance(o, (set, frozenset)):
        return []
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        return None if np.isnan(o) else float(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return str(o)


def _dec(d):
    if len(d) == 1 and "__p" in d:
        return pd.Period(d["__p"], freq="M")
    if len(d) == 1 and "__t" in d:
        return pd.Timestamp(d["__t"])
    return d


def _limpo(r):
    """Remove o que não serializa bem (sets, tuplas como chave) e converte tuplas em listas."""
    out = {k: v for k, v in r.items() if k != "visitados_90d"}
    out["status"] = {k: list(v) for k, v in r["status"].items()}
    out["quadrante"] = list(r["quadrante"])
    return out


VERSAO_CALC = 4   # suba quando uma correção mudar números já fechados (4 = início no time, interno, Suzan Ponce)


def _snap_antigo(snap):
    return snap is not None and (snap.get("versao", 0) < VERSAO_CALC or any("mensal" not in r for r in snap.get("res", {}).values()))


def salvar_fechamento(ctx, per, calc, status, faltando):
    snap = {"mes": str(per), "status": status, "faltando": faltando, "versao": VERSAO_CALC,
            "gerado_em": _agora().strftime("%d/%m/%Y %H:%M"),
            "res": {k: _limpo(r) for k, r in calc["res"].items()}}
    b = json.dumps(snap, default=_enc, ensure_ascii=False).encode("utf-8")
    st.session_state.setdefault("_perf_snaps", {}).pop(str(per), None)
    return gravar(ctx, f"fechamentos/{per}.json", b, f"performance: fechamento {per} ({status})")


def ler_fechamento(per):
    cache = st.session_state.setdefault("_perf_snaps", {})
    if str(per) in cache:
        return cache[str(per)]
    b = ler(f"fechamentos/{per}.json")
    snap = None
    if b:
        try:
            snap = json.loads(b.decode("utf-8"), object_hook=_dec)
            for r in snap["res"].values():
                r["status"] = {k: tuple(v) for k, v in r["status"].items()}
                r["quadrante"] = tuple(r["quadrante"])
        except Exception:
            snap = None
    cache[str(per)] = snap
    return snap


def primeiro_dia_util(per):
    return pd.Timestamp(np.busday_offset(per.start_time.date(), 0, roll="forward"))


def fechamento_automatico(ctx, cfg):
    """Quando a gestão abre a aba a partir do 1º dia útil, fecha o mês anterior (e atualiza o preliminar)."""
    hoje = pd.Timestamp(_agora().date())
    per = pd.Period(hoje, freq="M") - 1
    if hoje < primeiro_dia_util(per + 1):
        return None
    snap = ler_fechamento(per)
    formato_antigo = _snap_antigo(snap)
    if snap is not None and snap.get("status") == "final" and not formato_antigo:
        return {"per": per, "status": "final", "novo": False}
    calc, fontes, meta = calcular_tudo(ctx, cfg, per)
    faltando = [f"{n} ({d})" for n, ok, d in prontidao(per, fontes, meta) if not ok]
    status = "final" if not faltando else "preliminar"
    if snap is None or formato_antigo or status == "final" or snap.get("faltando") != faltando:
        ok, err = salvar_fechamento(ctx, per, calc, status, faltando)
        return {"per": per, "status": status, "faltando": faltando, "novo": True, "erro": "" if ok else err}
    return {"per": per, "status": snap.get("status"), "faltando": faltando, "novo": False}


# ═════════════════════════ e-mail (rascunho do Outlook) ═════════════════════════
def _nome_arq(r, ext):
    per, ini = r["periodo"], r.get("periodo_ini") or r["periodo"]
    rot = f"{per.year}-{per.month:02d}" if ini == per else f"{ini.year}-{ini.month:02d} a {per.year}-{per.month:02d}"
    return f"Performance {rot} {pe.norm(r['nome']).title()}.{ext}"


def gestor_da_equipe(cfg, equipe):
    return (cfg.get("equipes") or {}).get(equipe) or {}


def _assunto(r, cfg):
    return cfg["email"].get("assunto", "Sua Performance — {mes}").format(mes=perf_pdf.rotulo_periodo(r), nome=r["nome"])


def email_html(r, cfg):
    per = r["periodo"]
    primeiro = r["nome"].split()[0].title()
    itens = "".join(f"<li style='margin:0 0 6px 0'>{c.strip(' -•')}</li>" for c in plano_de(cfg, r).splitlines() if c.strip(" -•"))
    sin = (r.get("recorrencia") or {}).get("sinais", [])[:3]
    bloco_sin = ""
    if sin:
        bloco_sin = ("<p style='font-size:14px;margin:18px 0 6px 0'><b>O que está se repetindo e precisa de atenção:</b></p>"
                     "<ul style='font-size:14px;padding-left:20px;color:#c4161c'>"
                     + "".join(f"<li style='margin:0 0 4px 0'>{s['texto']}</li>" for s in sin) + "</ul>")
    pos = f" · {r['posicao']}º de {r['tamanho_equipe']} na equipe {r['equipe']}" if r.get("posicao") else ""
    m = r["metas"]
    return f"""<div style="font-family:-apple-system,'Segoe UI',Helvetica,Arial,sans-serif;color:#1d1d1f;max-width:580px">
<p style="font-size:15px">Olá, {primeiro}, tudo bem?</p>
<p style="font-size:15px">Segue a sua performance de <b>{perf_pdf.rotulo_periodo(r)}</b>.</p>
<div style="background:#1d1d1f;color:#ffffff;border-radius:16px;padding:18px 22px;margin:16px 0">
<div style="font-size:11px;letter-spacing:1px;color:#a1a1a6">METAS ATINGIDAS NO PERÍODO</div>
<div style="font-size:42px;font-weight:700;line-height:1.1">{r['nota']}%</div>
<div style="font-size:13px;color:#c7c7cc">Faturamento gerado: {pe.brl(r['faturamento'])}{pos}</div></div>
<table style="font-size:14px;border-collapse:collapse;width:100%">
<tr style="color:#86868b;font-size:12px"><td style="padding:4px 0">Meta x Realizado</td><td align="right">Meta</td><td align="right">Realizado</td></tr>
<tr><td style="padding:4px 0;border-top:1px solid #e5e5ea">Vendas (veículos)</td><td align="right" style="border-top:1px solid #e5e5ea">{m.get('vendas') or '—'}</td><td align="right" style="border-top:1px solid #e5e5ea"><b>{r['vendas']}</b></td></tr>
<tr><td style="padding:4px 0;border-top:1px solid #e5e5ea">Visitas presenciais (check-in)</td><td align="right" style="border-top:1px solid #e5e5ea">{m.get('visitas') or '—'}</td><td align="right" style="border-top:1px solid #e5e5ea"><b>{r['visitas']}</b></td></tr>
<tr><td style="padding:4px 0;border-top:1px solid #e5e5ea">Consórcio (cotas)</td><td align="right" style="border-top:1px solid #e5e5ea">{m.get('consorcio') or '—'}</td><td align="right" style="border-top:1px solid #e5e5ea"><b>{r['consorcio']}</b></td></tr>
<tr><td style="padding:4px 0;border-top:1px solid #e5e5ea">Prospecção (clientes novos)</td><td align="right" style="border-top:1px solid #e5e5ea">{m.get('prospeccao') or '—'}</td><td align="right" style="border-top:1px solid #e5e5ea"><b>{r['prospeccao']}</b></td></tr>
</table>
{bloco_sin}
<p style="font-size:14px;margin:18px 0 6px 0"><b>Plano de ação:</b></p>
<ol style="font-size:14px;padding-left:20px">{itens}</ol>
<p style="font-size:14px">No PDF em anexo estão os detalhes e a lista de clientes para atacar (recuperar, reativar e conquistar).</p>
<p style="font-size:14px">Conte comigo no que precisar.</p>
<p style="font-size:13px;color:#86868b;margin-top:22px">{cfg.get('frase', '')}</p></div>"""


def montar_eml(r, cfg, pdf_bytes):
    """Rascunho .eml: abre no Outlook já com destinatário, gestor em cópia, assunto, texto e PDF anexado."""
    per = r["periodo"]
    g = gestor_da_equipe(cfg, r["equipe"])
    msg = EmailMessage()
    msg["Subject"] = _assunto(r, cfg)
    msg["To"] = r.get("email") or ""
    cc = [g.get("gestor_email", "")] + [x.strip() for x in str(cfg["email"].get("cc", "")).replace(";", ",").split(",")]
    cc = [x for x in dict.fromkeys(cc) if x]
    if cc:
        msg["Cc"] = ", ".join(cc)
    msg["X-Unsent"] = "1"          # Outlook abre como rascunho, pronto para enviar
    msg.set_content(f"Olá, {r['nome'].split()[0].title()}. Segue sua performance de {perf_pdf.rotulo_periodo(r)}: "
                    f"{r['nota']}% das metas atingidas. Detalhes no PDF em anexo.")
    msg.add_alternative(email_html(r, cfg), subtype="html")
    msg.add_attachment(pdf_bytes, maintype="application", subtype="pdf", filename=_nome_arq(r, "pdf"))
    return msg.as_bytes()


def link_outlook_web(r, cfg):
    per = r["periodo"]
    g = gestor_da_equipe(cfg, r["equipe"])
    q = {"to": r.get("email") or "", "cc": g.get("gestor_email", ""), "subject": _assunto(r, cfg),
         "body": f"Olá, {r['nome'].split()[0].title()}, tudo bem?\n\nSegue a sua performance de {perf_pdf.rotulo_periodo(r)} "
                 f"({r['nota']}% das metas atingidas). Os detalhes e a lista de clientes para atacar estão no PDF em anexo.\n\nConte comigo no que precisar."}
    return "https://outlook.office.com/mail/deeplink/compose?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote)


# ═════════════════════════ UI ═════════════════════════
_COR = {"ok": "#248a3d", "atencao": "#b25000", "alerta": "#d70015", "info": "#86868b"}
_IC = {"ok": "🟢", "atencao": "🟠", "alerta": "🔴", "info": "⚪"}


def _kpi_html(rotulo, real, meta, status, sub=""):
    frac = min(real / meta, 1) * 100 if meta else 0
    return (f'<div class="kpi-card"><div class="kpi-label">{rotulo}</div>'
            f'<div class="kpi-value">{pe.fmt_int(real)}<span style="font-size:15px;color:#86868b;font-weight:500"> / {meta or "—"}</span></div>'
            f'<div style="height:5px;background:#e5e5ea;border-radius:3px;margin:10px 0 8px 0"><div style="width:{frac:.0f}%;height:5px;background:#1d1d1f;border-radius:3px"></div></div>'
            f'<div class="kpi-sub"><span style="color:{_COR.get(status[0])}">●</span> {status[1]}{" · " + sub if sub else ""}</div></div>')


def _preview(r):
    sin = (r.get("recorrencia") or {}).get("sinais", [])
    if sin:
        st.markdown('<div style="background:#fff2f1;border-radius:16px;padding:14px 18px;margin-bottom:12px">'
                    '<div style="font-size:11px;font-weight:700;letter-spacing:1px;color:#c4161c;margin-bottom:6px">SINAIS DE ALERTA · O QUE SE REPETE MÊS A MÊS</div>'
                    + "".join(f'<div style="font-size:14px;font-weight:600;margin:3px 0">{"🔴" if s["grave"] else "🟠"} {s["texto"]}</div>' for s in sin)
                    + "</div>", unsafe_allow_html=True)
    c1, c2 = st.columns([1, 2.2])
    with c1:
        st.markdown(f"""<div style="background:#1d1d1f;border-radius:20px;padding:22px;color:#fff">
<div style="font-size:11px;letter-spacing:1px;color:#a1a1a6">METAS ATINGIDAS{' (PROJEÇÃO)' if r['ritmo'] < 1 else ''}</div>
<div style="font-size:64px;font-weight:700;line-height:1">{r['nota']}%</div>
<div style="font-size:13px;color:#c7c7cc;margin-top:6px">{perf_pdf.rotulo_periodo(r)} · faturamento {pe.brl(r['faturamento'])}</div>
</div>""", unsafe_allow_html=True)
    with c2:
        m = r["metas"]
        a, b = st.columns(2)
        a.markdown(_kpi_html("Vendas", r["vendas"], m.get("vendas"), r["status"]["vendas"], pe.brl(r["faturamento"]) if r["faturamento"] else ""), unsafe_allow_html=True)
        b.markdown(_kpi_html("Visitas", r["visitas"], m.get("visitas"), r["status"]["visitas"],
                             f"{r['clientes_visitados']} clientes"),
                   unsafe_allow_html=True)
        a.markdown(_kpi_html("Consórcio", r["consorcio"], m.get("consorcio"), r["status"]["consorcio"]), unsafe_allow_html=True)
        b.markdown(_kpi_html("Prospecção", r["prospeccao"], m.get("prospeccao"), r["status"]["prospeccao"], "clientes novos"), unsafe_allow_html=True)
    st.markdown('<div class="sec-title">O que está travando</div>', unsafe_allow_html=True)
    for i, al in enumerate(r["diagnostico"]["alertas"], 1):
        st.markdown(f"""<div class="kpi-card" style="margin-bottom:10px"><div style="font-weight:700;font-size:15px">{i:02d} · {al['titulo']}</div>
<div style="font-size:13px;color:#424245;margin:4px 0 6px 0">{al['texto']}</div><div style="font-size:13px"><b>Ação:</b> {al['acao']}</div></div>""",
                    unsafe_allow_html=True)
    mk = r.get("mercado")
    if mk:
        s12 = f"{mk['share_12m']:.1%}" if mk["share_12m"] is not None else "—"
        st.caption(f"Mercado (informativo): {mk['area_mes']} emplacados na área no mês · participação 12 meses {s12} · "
                   f"{mk['cart_conc_n']} clientes da carteira compraram na concorrência · {mk['parada_sem_visita']} parados sem visita")


def _filtra(res, equipe):
    return [r for r in sorted(res.values(), key=lambda x: (EQUIPES.index(x["equipe"]) if x["equipe"] in EQUIPES else 9, x.get("posicao", 99)))
            if equipe == "Todas" or r["equipe"] == equipe]


def _tabela_equipe(rs):
    linhas = []
    for r in rs:
        mk = r.get("mercado") or {}
        ic = lambda k: _IC[r["status"][k][0]]
        sin = (r.get("recorrencia") or {}).get("sinais", [])
        d = r.get("dias_sem_acesso")
        linhas.append({"#": r.get("posicao"), "Vendedor": r["nome"], "% Metas": r["nota"], "Faturamento": pe.brl(r["faturamento"]),
                       "Vendas": f"{ic('vendas')} {r['vendas']}/{r['metas'].get('vendas') or '—'}",
                       "Visitas": f"{ic('visitas')} {r['visitas']}/{r['metas'].get('visitas') or '—'}",
                       "Prospecção": f"{ic('prospeccao')} {r['prospeccao']}/{r['metas'].get('prospeccao') or '—'}",
                       "Consórcio": f"{ic('consorcio')} {r['consorcio']}/{r['metas'].get('consorcio') or '—'}",
                       "Leads +15d": r["leads_parados_15d"],
                       "Dias sem app": "—" if d is None else ("sem acesso" if d >= 999 else str(d)),
                       "Share 12m": f"{mk['share_12m']:.1%}" if mk.get("share_12m") is not None else "—",
                       "Sinais": " · ".join(("🔴 " if s["grave"] else "🟠 ") + s["texto"].split(" (desde")[0] for s in sin[:3])})
    return pd.DataFrame(linhas)


# ── Dashboard do gestor: quem é melhor em cada indicador + Top 3 ─────────────────────
def _indicadores_dash(r):
    mk = r.get("mercado") or {}
    lv = sum(m.get("leads_vendidos", 0) for m in (r.get("mensal") or []))
    return {
        "vendas": r["vendas"], "faturamento": r["faturamento"], "visitas": r["visitas"], "consorcio": r["consorcio"],
        "prospeccao": r["prospeccao"], "leads_vendidos": lv,
        "share": mk.get("share_12m") if mk.get("share_12m") is not None else None,
    }


_DASH = [  # chave, título, ícone, formatação, chave da meta
    ("vendas", "Vendas", "🚚", lambda v: f"{int(v)} veíc.", "vendas"),
    ("faturamento", "Faturamento", "💰", lambda v: pe.brl(v), None),
    ("visitas", "Check-ins", "📍", lambda v: f"{int(v)} visitas", "visitas"),
    ("consorcio", "Consórcio", "🤝", lambda v: f"{int(v)} cota{'s' if v != 1 else ''}", "consorcio"),
    ("prospeccao", "Prospecção", "🧭", lambda v: f"{int(v)} novos", None),
    ("leads_vendidos", "Leads convertidos", "🎯", lambda v: f"{int(v)} venda{'s' if v != 1 else ''}", None),
    ("share", "Participação no mercado", "📊", lambda v: f"{v:.1%}".replace(".", ","), None),
]


def _avatar(fotos, r, tam):
    import html as _h
    b64 = fotos.get(r["chave"])
    if b64:
        return (f"<img src='data:image/jpeg;base64,{b64}' style='width:{tam}px;height:{tam}px;border-radius:50%;"
                f"object-fit:cover;display:block;margin:0 auto'/>")
    ini = "".join(w[0] for w in r["nome"].split()[:2]).upper()
    return (f"<div style='width:{tam}px;height:{tam}px;border-radius:50%;background:#1d1d1f;color:#fff;display:flex;"
            f"align-items:center;justify-content:center;font-weight:700;font-size:{int(tam * .36)}px;margin:0 auto'>{_h.escape(ini)}</div>")


def _dashboard(rs, fotos, n_meses=1):
    import html as _h
    if not rs:
        return
    vals = {r["chave"]: _indicadores_dash(r) for r in rs}
    lider_em = {r["chave"]: [] for r in rs}
    cards = []
    for k, tit, ic, fmt, kmeta in _DASH:
        ok = [r for r in rs if vals[r["chave"]][k] is not None]
        ordem = sorted(ok, key=lambda r: (vals[r["chave"]][k], r["faturamento"]), reverse=True)
        top = [r for r in ordem if vals[r["chave"]][k] > 0][:3]
        mx = vals[top[0]["chave"]][k] if top else 0
        if top:
            lider_em[top[0]["chave"]].append(tit)
        linhas = ""
        for i, r in enumerate(top):
            v = vals[r["chave"]][k]
            meta = r["metas"].get(kmeta) if kmeta else None
            sub = f" · {v / meta:.0%} da meta" if meta else ""
            linhas += (f"<div style='display:flex;align-items:center;gap:8px;margin-top:{10 if i == 0 else 7}px'>"
                       f"<span style='width:16px;color:#86868b;font-size:12px;font-weight:600'>{i + 1}º</span>"
                       f"<div style='flex:1;min-width:0'><div style='display:flex;justify-content:space-between;gap:6px;font-size:13px'>"
                       f"<span style='font-weight:{700 if i == 0 else 500};white-space:nowrap;overflow:hidden;text-overflow:ellipsis'>{_h.escape(r['nome'])}</span>"
                       f"<span style='color:#1d1d1f;font-weight:600;white-space:nowrap'>{fmt(v)}</span></div>"
                       f"<div style='height:5px;background:#ececf0;border-radius:3px;margin-top:4px'>"
                       f"<div style='height:5px;width:{100 * v / mx if mx else 0:.0f}%;background:{'#1d1d1f' if i == 0 else '#a1a1a6'};border-radius:3px'></div></div>"
                       f"<div style='font-size:11px;color:#86868b;margin-top:2px'>{sub[3:] if sub else ''}</div></div></div>")
        if not top:
            linhas = "<div style='margin-top:12px;color:#86868b;font-size:13px'>Ninguém pontuou no período.</div>"
        lider = top[0] if top else None
        cab = (f"<div style='display:flex;align-items:center;gap:10px'>{_avatar(fotos, lider, 40) if lider else ''}"
               f"<div><div style='font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:#86868b;font-weight:600'>{ic} {tit}</div>"
               f"<div style='font-size:15px;font-weight:700'>{_h.escape(lider['nome']) if lider else '—'}</div></div></div>")
        cards.append(f"<div style='background:#fff;border:1px solid #e5e5ea;border-radius:16px;padding:16px 16px 12px'>{cab}{linhas}</div>")

    st.markdown('<div class="sec-title">🏆 Quem está melhor em cada indicador</div>', unsafe_allow_html=True)
    st.markdown("<div style='display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:14px'>"
                + "".join(cards) + "</div>", unsafe_allow_html=True)

    # Top 3 geral: % das metas atingidas; desempate por faturamento
    top3 = sorted(rs, key=lambda r: (r["nota"], r["faturamento"], r["vendas"]), reverse=True)[:3]
    alturas, medalhas = {0: 150, 1: 115, 2: 95}, {0: "🥇", 1: "🥈", 2: "🥉"}
    ordem_visual = [1, 0, 2] if len(top3) == 3 else list(range(len(top3)))
    cols_html = ""
    for i in ordem_visual:
        r = top3[i]
        lid = lider_em[r["chave"]]
        cols_html += (
            f"<div style='flex:1;max-width:260px;display:flex;flex-direction:column;justify-content:flex-end;text-align:center'>"
            f"{_avatar(fotos, r, 86 if i == 0 else 68)}"
            f"<div style='font-size:{18 if i == 0 else 15}px;font-weight:700;margin-top:8px'>{_h.escape(r['nome'])}</div>"
            f"<div style='font-size:12px;color:#86868b;margin:2px 6px 8px'>{r['vendas']} veíc. · {pe.brl(r['faturamento'])}"
            f"{'<br>Líder em: ' + _h.escape(', '.join(lid)) if lid else ''}</div>"
            f"<div style='height:{alturas[i]}px;background:{'#1d1d1f' if i == 0 else '#3a3a3c' if i == 1 else '#636366'};border-radius:14px 14px 0 0;"
            f"color:#fff;display:flex;flex-direction:column;align-items:center;justify-content:center'>"
            f"<div style='font-size:28px'>{medalhas[i]}</div><div style='font-size:24px;font-weight:800'>{r['nota']}%</div>"
            f"<div style='font-size:11px;color:#c7c7cc;letter-spacing:.05em'>DAS METAS</div></div></div>")
    st.markdown('<div class="sec-title">🥇 Top 3 do período</div>', unsafe_allow_html=True)
    st.markdown(f"<div style='display:flex;gap:14px;align-items:flex-end;justify-content:center;padding:8px 0 4px;"
                f"border-bottom:2px solid #1d1d1f'>{cols_html}</div>"
                "<div style='font-size:12px;color:#86868b;margin-top:6px;text-align:center'>Critério: nota geral de metas (vendas, check-ins e consórcio, com os pesos do cadastro); "
                "empate decidido pelo faturamento.</div>", unsafe_allow_html=True)
    st.markdown('<div class="sec-title">📋 Equipe completa</div>', unsafe_allow_html=True)


def _mes_label(p):
    return f"{pe.MESES[p.month]} {p.year}"


def chave_plano(r):
    return f"{r['chave']}|{r.get('periodo_ini') or r['periodo']}|{r['periodo']}"


def plano_de(cfg, r):
    """Plano editado pelo gestor (se houver) ou a sugestão automática."""
    salvo = (cfg.get("planos") or {}).get(chave_plano(r))
    return salvo if salvo is not None else perf_pdf.plano_padrao(r)


def _pdf(r, fotos, cfg):
    return perf_pdf.gerar_pdf_vendedor(r, fotos, cfg.get("frase", ""), st.session_state.get("_perf_data_apur", ""),
                                       plano=plano_de(cfg, r))


def render(ctx):
    configurar(ctx)
    st.markdown(f"""<div class="page-header"><h1>🏁 Performance</h1>
    <p>Equipe {EQUIPE_APP} · meta x realizado, sinais de alerta, PDF e e-mail de cada vendedor</p></div>""", unsafe_allow_html=True)
    cfg = carregar_cfg(ctx)
    fotos = carregar_fotos()
    gestor = ctx["perfil"] in ("gestor", "gerente")

    fech = None
    if gestor:
        try:
            fech = fechamento_automatico(ctx, cfg)
        except Exception as e:
            st.caption(f"⚠️ Fechamento automático não rodou: {e}")

    hoje = pd.Period(_agora().date(), freq="M")
    opcoes = [hoje - i for i in range(0, 18)]
    padrao = hoje - 1 if _agora().date().day <= 20 else hoje
    c1, c2, c3, c4 = st.columns([0.9, 1.3, 1.5, 2.3])
    anos = list(range(hoje.year, 2023, -1))
    ano = c1.selectbox("Ano", anos, index=anos.index(padrao.year), key="perf_ano")
    meses = list(range(1, (hoje.month if ano == hoje.year else 12) + 1))
    mes_pad = padrao.month if ano == padrao.year else meses[-1]
    mes = c2.selectbox("Mês", meses, index=meses.index(mes_pad) if mes_pad in meses else len(meses) - 1,
                       format_func=lambda m: pe.MESES[m], key=f"perf_mes_{ano}")
    per = pd.Period(year=ano, month=mes, freq="M")
    modo = c3.selectbox("Período", ["Só o mês", "Últimos 2 meses", "Acumulado do ano"], key="perf_modo",
                        help="Só o mês = o mês escolhido · Últimos 2 meses = o mês escolhido e o anterior · Acumulado = de janeiro até o mês escolhido")
    ini_per = per if modo == "Só o mês" else (per - 1 if modo == "Últimos 2 meses" else pd.Period(year=per.year, month=1, freq="M"))
    equipe = EQUIPE_APP

    snap = ler_fechamento(per) if ini_per == per else None
    if _snap_antigo(snap):
        snap = None          # fechamento salvo no formato antigo: mostra ao vivo
    if snap is not None and not st.session_state.get(f"perf_live_{per}"):
        res = snap["res"]
        calc_info, fontes, meta = {"erros": [], "sem_vinculo": {}, "sem_vendas": ()}, None, None
        data_apuracao = str(snap.get("gerado_em", ""))[:10]
        c4.markdown(f"<div style='padding-top:30px;font-size:13px'>{'✅' if snap['status'] == 'final' else '⏳'} "
                    f"<b>Fechamento {snap['status']}</b> · apurado em {data_apuracao}</div>", unsafe_allow_html=True)
    else:
        with st.spinner("Cruzando vendas, consórcio, visitas, leads e emplacamentos…"):
            calc_info, fontes, meta = calcular_tudo(ctx, cfg, per, ini_per)
        res = calc_info["res"]
        data_apuracao = _agora().date().strftime("%d/%m/%Y")
        c4.markdown(f"<div style='padding-top:30px;font-size:13px;color:#86868b'>Apurado agora ({data_apuracao})"
                    f"{' · período em andamento' if per == hoje else ''}</div>", unsafe_allow_html=True)
    st.session_state["_perf_data_apur"] = data_apuracao

    if not gestor:
        r = res.get(pe.norm(ctx["cons_key"]))
        if not r:
            st.info("Seu cadastro ainda não está na Performance. Fale com a gestão.")
            return
        _preview(r)
        st.download_button("📄 Baixar meu PDF", _pdf(r, fotos, cfg), file_name=_nome_arq(r, "pdf"), mime="application/pdf", use_container_width=True)
        return

    if fech and fech.get("novo"):
        st.success(f"Fechamento de {_mes_label(fech['per'])} gerado automaticamente ({fech['status']})."
                   + (f" Falta: {', '.join(fech['faltando'])}." if fech.get("faltando") else ""))
    if calc_info["erros"]:
        st.caption("⚠️ " + " · ".join(calc_info["erros"][:3]))

    aba_p, aba_h, aba_e, aba_c, aba_f = st.tabs(["📊 Painel", "📈 Mês a mês", "✉️ Envio", "👥 Cadastro e metas", "📥 Fontes e fechamento"])
    rs = _filtra(res, equipe)

    with aba_p:
        if not rs:
            st.info("Nenhum vendedor nesta equipe.")
        else:
            _dashboard(rs, fotos)
            st.dataframe(_tabela_equipe(rs), hide_index=True, use_container_width=True,
                         column_config={"% Metas": st.column_config.ProgressColumn("% Metas", min_value=0, max_value=100, format="%d%%")})
            eqs = [equipe] if equipe != "Todas" else EQUIPES
            bc = st.columns(len(eqs) + 1)
            for i, eq in enumerate(eqs):
                bc[i].download_button(f"📄 Ranking {eq} (PDF)", perf_pdf.gerar_pdf_equipe(res, eq, fotos, data_apuracao),
                                      file_name=f"Performance {ini_per} a {per} Equipe {eq}.pdf" if ini_per != per else f"Performance {per} Equipe {eq}.pdf", mime="application/pdf", use_container_width=True)
            if bc[-1].button("🗂️ Preparar todos os PDFs (ZIP)", use_container_width=True):
                z = io.BytesIO()
                with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
                    for r in rs:
                        zf.writestr(_nome_arq(r, "pdf"), _pdf(r, fotos, cfg))
                st.session_state["perf_zip"] = (f"{ini_per}{per}", equipe, z.getvalue())
            zp = st.session_state.get("perf_zip")
            if zp and zp[:2] == (f"{ini_per}{per}", equipe):
                bc[-1].download_button("⬇️ Baixar ZIP", zp[2], file_name=f"Performance {per} {equipe}.zip", mime="application/zip", use_container_width=True)
            st.markdown('<div class="sec-title">Vendedor</div>', unsafe_allow_html=True)
            nomes = {r["nome"]: r["chave"] for r in rs}
            sel = st.selectbox("Vendedor", list(nomes), key="perf_vsel", label_visibility="collapsed")
            r = res[nomes[sel]]
            _preview(r)
            st.markdown('<div class="sec-title">📝 Plano de ação</div>', unsafe_allow_html=True)
            kp = chave_plano(r)
            salvo = (cfg.get("planos") or {}).get(kp)
            st.caption("Sugestão gerada pelos números. Edite com as suas palavras — uma ação por linha — e salve antes de gerar o PDF."
                       + ("  ✅ Plano salvo para este período." if salvo is not None else ""))
            txt = st.text_area("Plano de ação", plano_de(cfg, r), height=170, key=f"plano_{kp}", label_visibility="collapsed")
            pa, pb = st.columns(2)
            if pa.button("💾 Salvar plano de ação", key=f"plano_salvar_{kp}", type="primary", use_container_width=True):
                cfg.setdefault("planos", {})[kp] = txt
                ok, err = salvar_cfg(ctx, cfg)
                st.success("Plano salvo. Ele vai no PDF e no e-mail.") if ok else st.warning(err)
            if salvo is not None and pb.button("↩️ Voltar para a sugestão automática", key=f"plano_reset_{kp}", use_container_width=True):
                cfg["planos"].pop(kp, None)
                st.session_state.pop(f"plano_{kp}", None)
                salvar_cfg(ctx, cfg)
                st.rerun()
            r_pdf = perf_pdf.gerar_pdf_vendedor(r, fotos, cfg.get("frase", ""), st.session_state.get("_perf_data_apur", ""), plano=txt)
            st.download_button(f"📄 Baixar PDF de {r['nome'].split()[0].title()}", r_pdf,
                               file_name=_nome_arq(r, "pdf"), mime="application/pdf", use_container_width=True)

    with aba_h:
        st.caption("% das metas atingidas nos últimos 6 meses e há quantos meses seguidos cada indicador está abaixo da meta (🔴 3 ou mais · 🟠 2).")
        linhas, linhas_s = [], []
        fmt = lambda n: "" if n < 2 else (f"🔴 {n}" if n >= 3 else f"🟠 {n}")
        for r in rs:
            l = {"Vendedor": r["nome"]}
            for h in r.get("historico", []):
                p_ = pd.Period(h["mes"], freq="M")
                l[f"{pe.MESES_CURTO[p_.month]}/{str(p_.year)[2:]}"] = h["nota"]
            linhas.append(l)
            seq = (r.get("recorrencia") or {}).get("seq", {})
            d = r.get("dias_sem_acesso")
            linhas_s.append({"Vendedor": r["nome"], "Vendas": fmt(seq.get("vendas", 0)), "Visitas": fmt(seq.get("visitas", 0)),
                             "Consórcio": fmt(seq.get("consorcio", 0)), "Prospecção": fmt(seq.get("prospeccao", 0)),
                             "Dias sem app": "" if d is None or d < 30 else ("sem acesso" if d >= 999 else str(d))})
        st.markdown("**% das metas atingidas, mês a mês**")
        st.dataframe(pd.DataFrame(linhas), hide_index=True, use_container_width=True)
        st.markdown("**Meses seguidos abaixo da meta**")
        st.dataframe(pd.DataFrame(linhas_s), hide_index=True, use_container_width=True)
        fechs = []
        for p_ in opcoes[1:13]:
            s_ = ler_fechamento(p_)
            if s_:
                fechs.append(f"{'✅' if s_['status'] == 'final' else '⏳'} {_mes_label(p_)} ({s_['status']}, {s_.get('gerado_em', '')})")
        if fechs:
            st.caption("Fechamentos salvos: " + " · ".join(fechs))

    with aba_e:
        st.markdown("Cada botão gera um **rascunho do Outlook**: e-mail do vendedor, gestor da equipe em cópia, assunto, texto e PDF já anexado. "
                    "Abra o arquivo baixado, confira e clique em **Enviar**.")
        sem_email = [r["nome"] for r in rs if not r.get("email")]
        if sem_email:
            st.warning("Sem e-mail no cadastro: " + ", ".join(sem_email) + ". Preencha em 👥 Cadastro e metas ou em Admin › Usuários.")
        for eq in ([equipe] if equipe != "Todas" else EQUIPES):
            g = gestor_da_equipe(cfg, eq)
            if not g.get("gestor_email"):
                st.caption(f"Equipe {eq}: cadastre o e-mail de {g.get('gestor_nome') or 'gestor'} em 👥 Cadastro e metas para ir em cópia.")
        if st.button("📦 Preparar rascunhos de todos (ZIP)", use_container_width=True):
            z = io.BytesIO()
            with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
                for r in rs:
                    zf.writestr(_nome_arq(r, "eml"), montar_eml(r, cfg, _pdf(r, fotos, cfg)))
            st.session_state["perf_eml_zip"] = (f"{ini_per}{per}", equipe, z.getvalue())
        ez = st.session_state.get("perf_eml_zip")
        if ez and ez[:2] == (f"{ini_per}{per}", equipe):
            st.download_button("⬇️ Baixar ZIP de rascunhos", ez[2], file_name=f"Rascunhos Performance {per} {equipe}.zip",
                               mime="application/zip", use_container_width=True)
        for r in rs:
            g = gestor_da_equipe(cfg, r["equipe"])
            a, b, c = st.columns([3, 1.3, 1.3])
            a.markdown(f"**{r['nome']}** · {r['nota']}% das metas  \n"
                       f"<span style='color:#86868b;font-size:13px'>Para: {r.get('email') or '— sem e-mail —'} · Cc: {g.get('gestor_email') or g.get('gestor_nome') or '—'}</span>",
                       unsafe_allow_html=True)
            chave_b = f"perf_emlb_{r['chave']}"
            if b.button("📧 Rascunho Outlook", key=f"perf_eml_{r['chave']}", use_container_width=True):
                st.session_state[chave_b] = (f"{ini_per}{per}", montar_eml(r, cfg, _pdf(r, fotos, cfg)))
            pronto = st.session_state.get(chave_b)
            if pronto and pronto[0] == f"{ini_per}{per}":
                b.download_button("⬇️ Abrir no Outlook", pronto[1], file_name=_nome_arq(r, "eml"), mime="message/rfc822",
                                  key=f"perf_emld_{r['chave']}", use_container_width=True)
            c.link_button("🌐 Outlook Web", link_outlook_web(r, cfg), use_container_width=True,
                          help="Abre o Outlook no navegador com destinatário, cópia, assunto e texto. O PDF precisa ser anexado à mão.")
        with st.expander("👀 Prévia do texto do e-mail"):
            if rs:
                st.markdown(email_html(rs[0], cfg), unsafe_allow_html=True)
        ce1, ce2 = st.columns(2)
        cc = ce1.text_input("Cópia adicional em todos (opcional)", cfg["email"].get("cc", ""))
        assunto = ce2.text_input("Assunto", cfg["email"].get("assunto", ""), help="{mes} e {nome} são trocados automaticamente")
        if (cc, assunto) != (cfg["email"].get("cc", ""), cfg["email"].get("assunto", "")) and st.button("Salvar cópia e assunto"):
            cfg["email"].update({"cc": cc, "assunto": assunto})
            ok, err = salvar_cfg(ctx, cfg)
            st.success("Salvo.") if ok else st.warning(err)

    with aba_c:
        st.markdown("**Gestores (vão em cópia) e metas de cada equipe**")
        eqs_cfg = []
        for eq in EQUIPES:
            g, mt = gestor_da_equipe(cfg, eq), cfg["metas_equipe"].get(eq, cfg["metas_padrao"])
            eqs_cfg.append({"Equipe": eq, "Gestor": g.get("gestor_nome", ""), "E-mail do gestor": g.get("gestor_email", ""),
                            "Vendas": mt["vendas"], "Visitas": mt["visitas"], "Consórcio": mt["consorcio"], "Prospecção": mt["prospeccao"]})
        ed_eq = st.data_editor(pd.DataFrame(eqs_cfg), hide_index=True, use_container_width=True, disabled=["Equipe"], key="perf_eqcfg")
        st.markdown("**Vendedores** — meta em branco usa a da equipe. Apelidos ligam as grafias das planilhas ao vendedor.")
        linhas = []
        for k, v in sorted(cfg["vendedores"].items(), key=lambda x: x[1].get("nome", x[0])):
            if v.get("equipe", EQUIPE_APP) != EQUIPE_APP:
                continue
            mt = v.get("metas") or {}
            linhas.append({"chave": k, "Nome": v.get("nome", k), "Equipe": v.get("equipe", EQUIPE_APP), "E-mail": v.get("email", ""),
                           "Ativo": v.get("ativo", True), "Interno": bool(v.get("interno")), "Início (AAAA-MM)": v.get("inicio") or "",
                           "Meta vendas": mt.get("vendas"), "Meta visitas": mt.get("visitas"),
                           "Meta consórcio": mt.get("consorcio"), "Meta prospecção": mt.get("prospeccao"),
                           "Apelidos": ", ".join(v.get("aliases", [])), "Foto": "✅" if fotos.get(k) else ""})
        ed = st.data_editor(pd.DataFrame(linhas), hide_index=True, use_container_width=True, num_rows="dynamic", key="perf_cad",
                            disabled=["Foto"], column_config={
                                "chave": st.column_config.TextColumn("Chave (nome nas planilhas do app)"),
                                "Equipe": st.column_config.SelectboxColumn(options=[EQUIPE_APP, "Seminovos", "Outra"]),
                                "Interno": st.column_config.CheckboxColumn(help="Vendedor interno: sem meta de check-in e sem leads do SDR"),
                                "Início (AAAA-MM)": st.column_config.TextColumn(help="Mês em que entrou no time; antes disso não há cobrança de meta"),
                                **{c_: st.column_config.NumberColumn(min_value=0, step=1) for c_ in ["Meta vendas", "Meta visitas", "Meta consórcio", "Meta prospecção"]}})
        w1 = st.slider("Peso do esforço na nota (o resto é resultado)", 0, 100, int(cfg["pesos"]["esforco_na_nota"]), 5, key="perf_w")
        frase = st.text_input("Frase no rodapé do PDF e do e-mail", cfg.get("frase", FRASE_PADRAO), key="perf_frase")
        if st.button("💾 Salvar cadastro e metas", type="primary"):
            num = lambda x: None if x is None or (isinstance(x, float) and np.isnan(x)) or x == "" else int(x)
            for _, l in ed_eq.iterrows():
                cfg["equipes"][l["Equipe"]] = {"gestor_nome": l["Gestor"] or "", "gestor_email": (l["E-mail do gestor"] or "").strip()}
                cfg["metas_equipe"][l["Equipe"]] = {k_: num(l[c_]) or 0 for k_, c_ in
                                                    [("vendas", "Vendas"), ("visitas", "Visitas"), ("consorcio", "Consórcio"), ("prospeccao", "Prospecção")]}
            novos = {k: v for k, v in cfg["vendedores"].items() if v.get("equipe", EQUIPE_APP) != EQUIPE_APP}
            for _, l in ed.iterrows():
                k = pe.norm(l["chave"]) if str(l.get("chave") or "").strip() else ""
                if not k:
                    continue
                orig = cfg["vendedores"].get(k, {})
                novos[k] = {**orig, "nome": l["Nome"] or k.title(), "equipe": l["Equipe"] or EQUIPE_APP, "email": (l["E-mail"] or "").strip(),
                            "ativo": bool(l["Ativo"]), "interno": bool(l.get("Interno")),
                            "inicio": (str(l.get("Início (AAAA-MM)") or "").strip()[:7] or None), "_inicio_editado": True,
                            "aliases": [a.strip().upper() for a in str(l["Apelidos"] or "").split(",") if a.strip()],
                            "metas": {"vendas": num(l["Meta vendas"]), "visitas": num(l["Meta visitas"]),
                                      "consorcio": num(l["Meta consórcio"]), "prospeccao": num(l["Meta prospecção"])}}
            cfg["vendedores"], cfg["frase"] = novos, frase
            cfg["pesos"]["esforco_na_nota"] = w1
            ok, err = salvar_cfg(ctx, cfg)
            st.success("Cadastro salvo.") if ok else st.warning(err)
            st.rerun()

        st.markdown("**Foto do vendedor** (também dá em Admin › Usuários)")
        f1, f2 = st.columns([1, 2])
        quem = f1.selectbox("Vendedor", sorted([k for k, v in cfg["vendedores"].items() if v.get("equipe", EQUIPE_APP) == EQUIPE_APP],
                                               key=lambda k: cfg["vendedores"][k].get("nome", k)),
                            format_func=lambda k: cfg["vendedores"][k].get("nome", k), key="perf_foto_v")
        if fotos.get(quem):
            f2.image(_previa_circular(fotos[quem], 90), caption="Foto atual")
        editor_foto(ctx, quem, cfg["vendedores"][quem].get("nome", quem), "perf_foto")

        sv = calc_info.get("sem_vinculo") or {}
        tot = sum(len(s_) for s_ in sv.values())
        if tot:
            with st.expander(f"🔗 Nomes nas planilhas sem vendedor vinculado ({tot})"):
                st.caption("Se algum for vendedor do cadastro, coloque o nome em 'Apelidos' dele. Os demais (gerentes, seminovos, ex-funcionários) podem ficar.")
                for fonte, s_ in sv.items():
                    if len(s_):
                        st.markdown(f"**{fonte}:** " + ", ".join(f"{n} ({q_})" for n, q_ in s_.head(25).items()))

    with aba_f:
        if fontes is None:
            fontes, meta = obter_fontes(cfg)
        ant = hoje - 1
        st.markdown(f'<div class="sec-title">Fechamento de {_mes_label(ant)}</div>', unsafe_allow_html=True)
        for n, ok, d in prontidao(ant, fontes, meta):
            st.markdown(f"{'✅' if ok else '⏳'} **{n}** — {d}")
        s_ant = ler_fechamento(ant)
        st.caption(f"A partir do 1º dia útil ({primeiro_dia_util(hoje):%d/%m}), o fechamento é gerado sozinho quando alguém da gestão abre esta aba. "
                   "Se faltar fonte, sai como preliminar e vira final quando a última fonte chegar. "
                   + (f"Situação atual: {s_ant['status']} (gerado {s_ant.get('gerado_em', '')})." if s_ant else "Ainda não gerado."))
        b1, b2 = st.columns(2)
        if b1.button(f"🔁 Refazer o fechamento de {_mes_label(per)} agora", use_container_width=True):
            calc, fontes, meta = calcular_tudo(ctx, cfg, per)
            falt = [f"{n} ({d})" for n, ok, d in prontidao(per, fontes, meta) if not ok]
            ok, err = salvar_fechamento(ctx, per, calc, "final" if not falt else "preliminar", falt)
            st.session_state.pop(f"perf_live_{per}", None)
            st.success("Fechamento salvo.") if ok else st.warning(err)
            st.rerun()
        if snap is not None and b2.button("👁️ Ver números ao vivo deste mês", use_container_width=True):
            st.session_state[f"perf_live_{per}"] = True
            st.rerun()

        st.markdown('<div class="sec-title">Fontes</div>', unsafe_allow_html=True)
        for tipo, (df, origem, erro) in fontes.items():
            ok = df is not None
            st.markdown(f"{'🟢' if ok else '⚪'} **{DESC[tipo]}** — " + (f"{len(df):,} linhas · {origem}".replace(",", ".") if ok else "sem dados")
                        + (f"  \n⚠️ {erro}" if erro else ""))
        if ctx.get("df_emp") is not None:
            st.markdown(f"🟢 **Emplacamentos {EQUIPE_APP}** — {len(ctx['df_emp']):,} registros, até {ctx['df_emp']['Data emplacamento'].max():%d/%m/%Y}".replace(",", "."))

        st.markdown('<div class="sec-title">Enviar arquivos do mês</div>', unsafe_allow_html=True)
        st.caption("Todo mês: consórcio e check-ins (arquivos acumulados, substituem os anteriores). No consórcio, o ano vem do nome do arquivo, porque o cabeçalho da Mercabenco vem com 2025.")
        u1, u2 = st.columns(2)
        up = {"consorcio": u1.file_uploader("Consórcio (Mercabenco)", type=["xlsx"], key="perf_up_cons"),
              "checkins": u2.file_uploader("Check-ins (Atividades Registradas)", type=["xlsx"], key="perf_up_ck")}
        with st.expander("Vendas e leads de caminhão por arquivo (enquanto o Google Sheets não estiver conectado)"):
            v1, v2 = st.columns(2)
            up["vendas"] = v1.file_uploader("DASHBOARD (xlsx)", type=["xlsx", "csv"], key="perf_up_v")
            up["leads"] = v2.file_uploader("Controle de Indicações (xlsx)", type=["xlsx", "csv"], key="perf_up_l")
        for tipo, arq in up.items():
            if arq is None:
                continue
            dados = arq.getvalue()
            try:
                prev = _parse(tipo, hashlib.md5(dados).hexdigest(), dados, arq.name)
                st.success(f"{arq.name}: {len(prev):,} linhas lidas.".replace(",", "."))
                if st.button(f"Confirmar {DESC[tipo].split(' · ')[0]}", key=f"perf_ok_{tipo}"):
                    ok, err = gravar(ctx, FONTES[tipo], dados)
                    meta = _json("fontes_meta.json", {})
                    meta[tipo] = {"nome": arq.name, "quando": _agora().strftime("%d/%m/%Y %H:%M"), "por": st.session_state.get("user", "")}
                    gravar(ctx, "fontes_meta.json", json.dumps(meta, ensure_ascii=False).encode("utf-8"))
                    st.session_state.pop("_perf_calc", None)
                    st.success("Salvo. Se completou as fontes do mês, o fechamento vira final sozinho.") if ok else st.warning(err)
                    st.rerun()
            except Exception as e:
                st.error(f"{arq.name}: não consegui ler ({e}).")

        st.markdown('<div class="sec-title">Google Sheets ao vivo</div>', unsafe_allow_html=True)
        if _tem_google():
            em = dict(st.secrets["gcp_service_account"]).get("client_email", "")
            st.success(f"Conectado com {em}. Compartilhe as planilhas com esse e-mail (Leitor).")
            if st.button("🔄 Recarregar planilhas agora"):
                _google_df.clear()
                st.session_state.pop("_perf_calc", None)
                st.rerun()
        else:
            st.info("Para vendas e leads atualizarem sozinhos: crie uma conta de serviço no Google Cloud, compartilhe as duas planilhas com o "
                    "e-mail dela (Leitor) e cole o JSON nos Secrets do Streamlit como `[gcp_service_account]`. Até lá, use o upload acima.")


# ═════════════════════════ Admin › Usuários: foto e e-mail ═════════════════════════
def admin_fotos(ctx):
    configurar(ctx)
    """Bloco da aba Admin › Usuários (app de Caminhões): foto e e-mail de cada vendedor."""
    cfg = carregar_cfg(ctx)
    fotos = carregar_fotos()
    vend = sorted([(login, u) for login, u in (ctx.get("users") or {}).items() if u.get("perfil") == "vendedor"],
                  key=lambda x: str(x[1].get("nome", x[0])).upper())
    st.markdown('<div class="sec-title">📸 Foto e e-mail dos vendedores</div>', unsafe_allow_html=True)
    st.caption("Usados no PDF e no e-mail da Performance. Depois de escolher a foto, ajuste o zoom e a posição até o rosto ficar centralizado na prévia.")
    if not vend:
        st.info("Nenhum usuário com perfil vendedor.")
        return
    cols = st.columns(6)
    for i, (login, u) in enumerate(vend):
        k = pe.norm(u.get("consultor_key") or login)
        with cols[i % 6]:
            if fotos.get(k):
                st.image(base64.b64decode(fotos[k]), width=72)
            else:
                ini = "".join(w[0] for w in str(u.get("nome", login)).split()[:2]).upper()
                st.markdown(f"<div style='width:72px;height:72px;border-radius:36px;background:#1d1d1f;color:#fff;display:flex;"
                            f"align-items:center;justify-content:center;font-weight:700;font-size:22px'>{ini}</div>", unsafe_allow_html=True)
            em = cfg["vendedores"].get(k, {}).get("email", "")
            st.caption(f"{str(u.get('nome', login)).title()}" + ("" if em else " · sem e-mail"))
    a, b = st.columns([1.3, 2])
    login_sel = a.selectbox("Vendedor", [l for l, _ in vend], format_func=lambda l: str(ctx["users"][l].get("nome", l)).title(), key="adm_foto_login")
    k = pe.norm(ctx["users"][login_sel].get("consultor_key") or login_sel)
    nome_sel = str(ctx["users"][login_sel].get("nome", login_sel)).title()
    email_atual = cfg["vendedores"].get(k, {}).get("email", "")
    email = b.text_input("E-mail do vendedor", email_atual, key=f"adm_email_{k}")
    editor_foto(ctx, k, nome_sel, "adm_foto")
    if email.strip() != email_atual and st.button("💾 Salvar e-mail", key="adm_email_salvar"):
        msgs = []
        if True:
            cfg["vendedores"].setdefault(k, {"nome": ctx["users"][login_sel].get("nome", k), "equipe": EQUIPE_APP, "metas": {},
                                             "aliases": pe.aliases_padrao(k), "ativo": True})["email"] = email.strip()
            ok, err = salvar_cfg(ctx, cfg)
            msgs.append("e-mail salvo" if ok else f"e-mail: {err}")
        st.success(" · ".join(msgs) or "Nada para salvar.")
