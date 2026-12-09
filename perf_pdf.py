"""PDF da Performance — estilo Apple: preto, branco, muito espaço, cor só no semáforo."""
import io, os, math, base64, datetime as _dt
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.utils import simpleSplit, ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor, white
import perf_engine as pe


def _hoje():
    from zoneinfo import ZoneInfo
    return _dt.datetime.now(ZoneInfo("America/Sao_Paulo")).date()

_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
_F = {"R": "Inter-Regular", "M": "Inter-Medium", "S": "Inter-SemiBold", "B": "Inter-Bold",
      "D": "InterDisplay-Bold", "DS": "InterDisplay-SemiBold"}
for _k, _n in _F.items():
    try:
        pdfmetrics.registerFont(TTFont(_n, os.path.join(_DIR, _n + ".ttf")))
    except Exception:
        _F[_k] = {"R": "Helvetica", "M": "Helvetica", "S": "Helvetica-Bold"}.get(_k, "Helvetica-Bold")

INK, INK2, MUTED = HexColor("#1d1d1f"), HexColor("#424245"), HexColor("#86868b")
LINE, SOFT, CARD = HexColor("#e5e5ea"), HexColor("#f5f5f7"), HexColor("#fbfbfd")
VERDE, AMBAR, VERM = HexColor("#30d158"), HexColor("#ff9f0a"), HexColor("#ff453a")
COR_STATUS = {"ok": VERDE, "atencao": AMBAR, "alerta": VERM, "info": MUTED}

W, H = A4
M = 40  # margem


class _P:
    def __init__(self, c):
        self.c = c

    def t(self, x, y, s, f="R", size=10, cor=INK, align="l", tracking=0):
        c = self.c
        c.setFillColor(cor)
        c.setFont(_F[f], size)
        s = str(s)
        if tracking:
            to = c.beginText()
            to.setFont(_F[f], size)
            to.setCharSpace(tracking)
            wdt = pdfmetrics.stringWidth(s, _F[f], size) + tracking * (len(s) - 1)
            xx = x - wdt if align == "r" else (x - wdt / 2 if align == "c" else x)
            to.setTextOrigin(xx, y)
            to.textOut(s)
            to.setCharSpace(0)
            c.drawText(to)
            return
        {"l": c.drawString, "r": c.drawRightString, "c": c.drawCentredString}[align](x, y, s)

    def par(self, x, y, s, largura, f="R", size=10, cor=INK2, lead=None, max_linhas=None):
        lead = lead or size * 1.42
        linhas = simpleSplit(str(s), _F[f], size, largura)
        if max_linhas and len(linhas) > max_linhas:
            linhas = linhas[:max_linhas]
            linhas[-1] = linhas[-1].rstrip(" .,;") + "…"
        for i, l in enumerate(linhas):
            self.t(x, y - i * lead, l, f, size, cor)
        return y - len(linhas) * lead

    def box(self, x, y, w, h, r=12, fill=SOFT, stroke=None):
        c = self.c
        c.setFillColor(fill)
        if stroke:
            c.setStrokeColor(stroke)
            c.setLineWidth(0.6)
        c.roundRect(x, y, w, h, r, fill=1, stroke=1 if stroke else 0)

    def barra(self, x, y, w, frac, h=5, cor=INK, fundo=LINE):
        self.box(x, y, w, h, h / 2, fundo)
        if frac and frac > 0:
            self.box(x, y, max(h, w * min(frac, 1)), h, h / 2, cor)

    def dot(self, x, y, cor, r=3.2):
        self.c.setFillColor(cor)
        self.c.circle(x, y, r, fill=1, stroke=0)

    def linha(self, x1, y, x2, cor=LINE, w=0.6):
        self.c.setStrokeColor(cor)
        self.c.setLineWidth(w)
        self.c.line(x1, y, x2, y)


def _foto(p, x, y, d, foto_b64, nome):
    c = p.c
    if foto_b64:
        try:
            img = ImageReader(io.BytesIO(base64.b64decode(foto_b64)))
            c.saveState()
            path = c.beginPath()
            path.circle(x + d / 2, y + d / 2, d / 2)
            c.clipPath(path, stroke=0, fill=0)
            iw, ih = img.getSize()
            s = max(d / iw, d / ih)
            c.drawImage(img, x + (d - iw * s) / 2, y + (d - ih * s) / 2, iw * s, ih * s, mask="auto")
            c.restoreState()
            return
        except Exception:
            pass
    c.setFillColor(INK)
    c.circle(x + d / 2, y + d / 2, d / 2, fill=1, stroke=0)
    ini = "".join(w[0] for w in str(nome).split()[:2]).upper()
    p.t(x + d / 2, y + d / 2 - d * 0.14, ini, "D", d * 0.38, white, "c")


def _cabecalho(p, r, pagina, total, titulo):
    per = r["periodo"]
    p.t(M, H - M + 4, "DE NIGRIS  ·  PERFORMANCE COMERCIAL", "S", 7, MUTED, tracking=1.2)
    p.t(W - M, H - M + 4, f"{pe.MESES[per.month].upper()} {per.year}  ·  EQUIPE {r['equipe'].upper()}", "S", 7, MUTED, "r", tracking=1.2)
    if titulo:
        p.t(M, H - M - 26, titulo, "D", 20, INK)
    p.linha(M, 28, W - M)
    p.t(M, 17, f"Gerado em {_hoje():%d/%m/%Y}  ·  Fontes: Faturamento, Mercabenco, CIMBB, SDR e Emplacamentos", "R", 6.3, MUTED)
    p.t(W - M, 17, f"{pagina}/{total}", "R", 6.3, MUTED, "r")


def _mini_barras(p, x, y, w, h, serie, rotulos, titulo, meta=None):
    p.t(x, y + h + 13, titulo.upper(), "S", 6.5, MUTED, tracking=0.8)
    mx = max(max(serie or [0]), meta or 0, 1)
    n = len(serie)
    gap = 6
    bw = (w - gap * (n - 1)) / n
    if meta:
        ym = y + h * meta / mx
        p.c.setDash(2, 2)
        p.linha(x, ym, x + w, MUTED, 0.5)
        p.c.setDash()
        p.t(x, ym + 2.5, f"meta {meta}", "R", 5.5, MUTED)
    for i, v in enumerate(serie):
        bx = x + i * (bw + gap)
        bh = max(1.5, h * v / mx)
        p.box(bx, y, bw, bh, 2.5, INK if i == n - 1 else HexColor("#c7c7cc"))
        p.t(bx + bw / 2, y + bh + 2.5, str(v), "S" if i == n - 1 else "R", 6.5, INK if i == n - 1 else MUTED, "c")
        p.t(bx + bw / 2, y - 9, rotulos[i], "R", 6, MUTED, "c")


def _kpi(p, x, y, w, h, rotulo, real, meta, status, sub=""):
    p.box(x, y, w, h, 12, SOFT)
    p.t(x + 12, y + h - 17, rotulo.upper(), "S", 6.3, MUTED, tracking=0.7)
    p.t(x + 12, y + h - 47, pe.fmt_int(real), "D", 26, INK)
    vw = pdfmetrics.stringWidth(pe.fmt_int(real), _F["D"], 26)
    p.t(x + 15 + vw, y + h - 47, f"/ {meta}" if meta else "/ —", "M", 10, MUTED)
    p.barra(x + 12, y + 30, w - 24, (real / meta) if meta else 0, h=4)
    p.dot(x + 15, y + 17, COR_STATUS.get(status[0], MUTED), 2.8)
    p.t(x + 22, y + 14.5, status[1], "S", 7, INK)
    if sub:
        p.t(x + 12, y + 4.5, sub, "R", 6.3, MUTED)


def _sinais(p, y, r):
    sin = (r.get("recorrencia") or {}).get("sinais", [])[:4]
    if not sin:
        p.box(M, y - 26, W - 2 * M, 26, 10, HexColor("#eefaf1"))
        p.dot(M + 14, y - 13, VERDE, 3)
        p.t(M + 24, y - 16, "Nenhum indicador abaixo da meta há 2 meses ou mais. Continue assim.", "S", 8.5, HexColor("#14532d"))
        return y - 36
    h = 26 + len(sin) * 14
    p.box(M, y - h, W - 2 * M, h, 12, HexColor("#fff2f1"))
    p.t(M + 14, y - 16, "SINAIS DE ALERTA  ·  O QUE SE REPETE MÊS A MÊS", "B", 6.8, HexColor("#c4161c"), tracking=0.9)
    for i, s_ in enumerate(sin):
        yy = y - 31 - i * 14
        p.dot(M + 17, yy + 3, VERM if s_["grave"] else AMBAR, 3)
        p.t(M + 27, yy, s_["texto"], "S", 8.6, INK)
        if s_["grave"]:
            p.t(W - M - 14, yy, "GRAVE", "B", 6.3, HexColor("#c4161c"), "r", tracking=0.8)
    return y - h - 10


def _alertas_compactos(p, y, d, limite_y, max_n=3):
    for i, a in enumerate(d["alertas"][:max_n]):
        lt = simpleSplit(a["texto"], _F["R"], 8.3, W - 2 * M - 52)[:3]
        la = simpleSplit("Ação: " + a["acao"], _F["M"], 8.3, W - 2 * M - 52)[:2]
        h = 26 + 11 * len(lt) + 11 * len(la)
        if y - h < limite_y:
            break
        p.box(M, y - h, W - 2 * M, h, 12, SOFT)
        p.t(M + 13, y - 20, f"{i + 1:02d}", "D", 13, HexColor("#c7c7cc"))
        p.t(M + 40, y - 18, a["titulo"], "B", 10, INK)
        yy = y - 31
        for l_ in lt:
            p.t(M + 40, yy, l_, "R", 8.3, INK2)
            yy -= 11
        for j, l_ in enumerate(la):
            if j == 0 and l_.startswith("Ação: "):
                p.t(M + 40, yy, "Ação:", "B", 8.3, INK)
                p.t(M + 40 + pdfmetrics.stringWidth("Ação: ", _F["B"], 8.3), yy, l_[6:], "M", 8.3, INK)
            else:
                p.t(M + 40, yy, l_, "M", 8.3, INK)
            yy -= 11
        y -= h + 7
    return y


def rotulo_periodo(r):
    ini, fim = r.get("periodo_ini") or r["periodo"], r["periodo"]
    if ini == fim:
        return f"{pe.MESES[fim.month]}/{fim.year}"
    txt = f"{pe.MESES[ini.month]} a {pe.MESES[fim.month]}/{fim.year}"
    if ini.month == 1 and r.get("n_meses", 1) > 2:
        txt += " (acumulado do ano)"
    return txt


_COLS = {"ind": 54, "meta": 288, "real": 386, "bar": 398, "pct": 442, "sit": 478}   # posições x (A4 = 595 pt)


def _linha_meta(p, y, rot, meta, real, fmt_real, status=None, destaque=False, sub=""):
    """Uma linha da tabela Meta x Realizado (fonte grande)."""
    c = _COLS
    p.t(c["ind"], y, rot, "S", 11.5, INK)
    if sub:
        p.t(c["ind"], y - 12, sub, "R", 7.8, MUTED)
    p.t(c["meta"], y, pe.fmt_int(meta) if meta else ("" if fmt_real.startswith("R$") else "—"), "M", 12, MUTED, "r")
    p.t(c["real"], y, fmt_real, "B", 13, VERM if destaque else INK, "r")
    if meta:
        frac = real / meta
        cor = COR_STATUS.get(status[0], INK) if status else INK
        p.barra(c["bar"], y + 2, 38, frac, h=6, cor=cor)
        p.t(c["pct"], y, f"{frac:.0%}", "B", 10.5, INK)
    if status:
        p.dot(c["sit"] + 3, y + 4, COR_STATUS.get(status[0], MUTED), 3.5)
        p.t(c["sit"] + 10, y, status[1], "M", 8, INK2)


def _pagina1(p, r, fotos, data_apuracao=""):
    per = r["periodo"]
    p.t(M, H - M + 4, "DE NIGRIS  ·  RELATÓRIO DE PERFORMANCE", "S", 7.5, MUTED, tracking=1.2)
    p.t(W - M, H - M + 4, f"EQUIPE {r['equipe'].upper()}", "S", 7.5, MUTED, "r", tracking=1.2)
    top = H - M - 8
    _foto(p, M, top - 62, 62, fotos.get(r["chave"]), r["nome"])
    p.t(M + 78, top - 26, r["nome"], "D", 23, INK)
    p.t(M + 78, top - 46, f"Equipe {r['equipe']}" + (f"  ·  {r['posicao']}º de {r['tamanho_equipe']} na equipe" if r.get("posicao") else ""),
        "M", 10.5, MUTED)

    # período e data de apuração
    y = top - 80
    p.box(M, y - 40, W - 2 * M, 40, 10, SOFT)
    p.t(M + 14, y - 15, "PERÍODO APURADO", "S", 6.8, MUTED, tracking=0.8)
    p.t(M + 14, y - 31, rotulo_periodo(r), "B", 12.5, INK)
    p.t(W - M - 14, y - 15, "DATA DA APURAÇÃO", "S", 6.8, MUTED, "r", tracking=0.8)
    p.t(W - M - 14, y - 31, data_apuracao or f"{_hoje():%d/%m/%Y}", "B", 12.5, INK, "r")
    if r["ritmo"] < 1:
        p.t(W / 2, y - 31, "período ainda em andamento", "M", 8.5, AMBAR, "c")
    y -= 52

    # resultado geral
    p.box(M, y - 64, W - 2 * M, 64, 14, INK)
    p.t(M + 18, y - 22, "METAS ATINGIDAS NO PERÍODO (GERAL)", "S", 7, HexColor("#a1a1a6"), tracking=1)
    p.t(M + 16, y - 54, f"{r['nota']}%", "D", 32, white)
    frase_geral = ("Muito bom: metas praticamente cumpridas." if r["nota"] >= 90 else
                   "Bom caminho, mas ainda há metas a completar." if r["nota"] >= 70 else
                   "Atenção: várias metas abaixo do combinado." if r["nota"] >= 40 else
                   "Alerta: o período ficou bem abaixo das metas.")
    p.t(M + 130, y - 36, frase_geral, "S", 11.5, white)
    p.t(M + 130, y - 52, "Média do quanto você cumpriu de cada meta abaixo (vendas, visitas, consórcio e prospecção).", "R", 8, HexColor("#c7c7cc"))
    y -= 82

    # Meta x Realizado
    p.t(M, y, "Meta x Realizado", "DS", 15, INK)
    y -= 22
    hdr = [("INDICADOR", _COLS["ind"], "l"), ("META", _COLS["meta"], "r"), ("REALIZADO", _COLS["real"], "r"),
           ("% DA META", _COLS["bar"], "l"), ("SITUAÇÃO", _COLS["sit"], "l")]
    for t_, x_, al in hdr:
        p.t(x_, y, t_, "S", 6.8, MUTED, al, tracking=0.6)
    y -= 8
    p.linha(M, y, W - M, INK, 0.8)
    mt = r["metas"]
    linhas = [
        ("Vendas (veículos)", mt.get("vendas"), r["vendas"], pe.fmt_int(r["vendas"]), r["status"]["vendas"], False, ""),
        ("Faturamento gerado", None, 0, pe.brl(r["faturamento"]) if r["faturamento"] else "R$ 0", None, False, "valor de venda dos veículos"),
        ("Visitas presenciais (check-in)", mt.get("visitas"), r["visitas"], pe.fmt_int(r["visitas"]), r["status"]["visitas"], False,
         f"{r['clientes_visitados']} clientes diferentes"),
        ("Consórcio (cotas)", mt.get("consorcio"), r["consorcio"], pe.fmt_int(r["consorcio"]), r["status"]["consorcio"], False,
         pe.brl(r["consorcio_valor"]) if r["consorcio_valor"] else ""),
        ("Prospecção (clientes novos)", mt.get("prospeccao"), r["prospeccao"], pe.fmt_int(r["prospeccao"]), r["status"]["prospeccao"], False,
         "primeira visita a cliente fora da carteira"),
        ("Leads do SDR recebidos", None, 0, pe.fmt_int(r["leads_mes"]), None, False,
         f"{r['leads_vendidos_ano']} de {r['leads_ano']} viraram venda no ano" if r["leads_ano"] else ""),
        ("Leads sem retorno há +15 dias", None, 0, pe.fmt_int(r["leads_parados_15d"]), None, r["leads_parados_15d"] > 0, "meta: 100% atendidos"),
        ("Check-ins sem CNPJ", None, 0, f"{r['checkin_sem_cnpj']:.0%}", None, r["checkin_sem_cnpj"] >= 0.3, "o certo é 0%: selecionar o cliente"),
    ]
    for rot, meta, real, fr, stt, dest, sub in linhas:
        y -= 32
        if rot.startswith("Vendas") and r.get("sem_fonte_vendas"):
            fr, stt = "—", ("info", "Sem fonte de vendas")
        _linha_meta(p, y, rot, meta, real, fr, stt, dest, sub)
        p.linha(M, y - 19, W - M, HexColor("#ececf0"))
    y -= 40

    # atenção (sinais recorrentes)
    sin = (r.get("recorrencia") or {}).get("sinais", [])[:3]
    if sin:
        h = 26 + len(sin) * 16
        p.box(M, y - h, W - 2 * M, h, 12, HexColor("#fff2f1"))
        p.t(M + 14, y - 17, "ATENÇÃO: ISSO VEM SE REPETINDO", "B", 7.5, HexColor("#c4161c"), tracking=0.9)
        for i, s_ in enumerate(sin):
            yy = y - 34 - i * 16
            p.dot(M + 18, yy + 3.5, VERM if s_["grave"] else AMBAR, 3.5)
            p.t(M + 29, yy, s_["texto"], "S", 10, INK)
    else:
        p.box(M, y - 30, W - 2 * M, 30, 10, HexColor("#eefaf1"))
        p.dot(M + 16, y - 15, VERDE, 3.5)
        p.t(M + 27, y - 18.5, "Nenhuma meta abaixo do combinado por 2 meses seguidos. Continue assim!", "S", 10, HexColor("#14532d"))
    p.linha(M, 28, W - M)
    p.t(M, 17, "Fontes: Faturamento / Mapa de Vans, Mercabenco, CIMBB (check-in), SDR e Emplacamentos", "R", 6.5, MUTED)
    p.t(W - M, 17, "1/2", "R", 6.5, MUTED, "r")


def _tabela(p, x, y, w, titulo, subt, cab, linhas, larg, vazio="Nada pendente aqui.", piso=60, max_linhas=6):
    cabe = int((y - 36 - piso) // 15)
    if cabe < 2 and linhas:
        return y
    linhas = linhas[:max(1, min(cabe, max_linhas))]
    p.t(x, y, titulo, "DS", 12.5, INK)
    if subt:
        p.t(x + w, y + 1, subt, "R", 7, MUTED, "r")
    y -= 15
    cx = x
    for c_, lw in zip(cab, larg):
        p.t(cx, y, c_.upper(), "S", 6, MUTED, tracking=0.5)
        cx += lw * w
    y -= 5
    p.linha(x, y, x + w)
    if not linhas:
        p.t(x, y - 13, vazio, "R", 8, MUTED)
        return y - 24
    for ln in linhas:
        y -= 15
        cx = x
        for j, (v, lw) in enumerate(zip(ln, larg)):
            s = str(v)
            fn = _F["M"] if j == 0 else _F["R"]
            maxw = lw * w - 6
            while pdfmetrics.stringWidth(s, fn, 8.8) > maxw and len(s) > 3:
                s = s[:-2]
            if s != str(v):
                s = s.rstrip() + "…"
            p.t(cx, y, s, "M" if j == 0 else "R", 8.8, INK if j == 0 else INK2)
            cx += lw * w
        p.linha(x, y - 4.5, x + w, HexColor("#f0f0f2"))
    return y - 22


def _pagina2(p, r, frase):
    p.t(M, H - M + 4, "DE NIGRIS", "S", 7.5, MUTED, tracking=1.2)
    p.t(W - M, H - M + 4, f"{r['nome'].upper()}  ·  {rotulo_periodo(r).upper()}", "S", 7.5, MUTED, "r", tracking=1.2)
    d = r["diagnostico"]
    y = H - M - 30
    p.t(M, y, "O que fazer agora", "D", 22, INK)
    y -= 12
    for i, a in enumerate(d["alertas"][:3]):
        tit = simpleSplit(a["titulo"], _F["B"], 11.5, W - 2 * M - 52)[:1]
        ac = simpleSplit(a["acao"], _F["M"], 10.5, W - 2 * M - 52)[:2]
        h = 22 + 15 + 14 * len(ac)
        y -= h + 8
        p.box(M, y, W - 2 * M, h, 12, SOFT)
        p.c.setFillColor(INK)
        p.c.circle(M + 21, y + h - 21, 11, fill=1, stroke=0)
        p.t(M + 21, y + h - 25, str(i + 1), "B", 11, white, "c")
        p.t(M + 42, y + h - 25, tit[0] if tit else "", "B", 11.5, INK)
        yy = y + h - 42
        for l_ in ac:
            p.t(M + 42, yy, l_, "M", 10.5, INK2)
            yy -= 14
    if not d["alertas"]:
        y -= 30
        p.t(M, y, "Nenhum ponto crítico. Mantenha o ritmo de visitas e prospecção.", "M", 12, INK)
    y -= 30
    mk = r.get("mercado") or {}
    fmt_d = lambda d_: d_.strftime("%m/%Y") if hasattr(d_, "strftime") else "—"
    piso = 64 if frase else 44
    if mk:
        y = _tabela(p, M, y, W - 2 * M, "Clientes da sua carteira que compraram na concorrência", f"{mk.get('cart_conc_n', 0)} clientes nos últimos 12 meses",
                    ["Cliente", "Comprou na", "Veículos", "Última compra"],
                    [[x["nome"].title(), x["conc"], x["veic"], fmt_d(x["ult"])] for x in mk.get("perdidos", [])],
                    [0.44, 0.31, 0.11, 0.14], piso=piso, max_linhas=6)
    y = _tabela(p, M, y, W - 2 * M, "Leads do SDR aguardando seu retorno", f"{r['leads_abertos']} em aberto",
                ["Cliente", "Empresa", "Telefone", "Dias"],
                [[l["cliente"] or "—", l["empresa"] or "—", l["telefone"] or "—", l["dias"]] for l in r["leads_abertos_lista"]],
                [0.28, 0.38, 0.22, 0.12], piso=piso, max_linhas=6)
    if mk and y > piso + 70:
        y -= 4
        p.box(M, y - 58, W - 2 * M, 58, 12, SOFT)
        p.t(M + 14, y - 16, "SUA ÁREA DE ATUAÇÃO (INFORMATIVO)", "S", 6.8, MUTED, tracking=0.8)
        cols = [("Emplacados no período", pe.fmt_int(mk["area_mes"])), ("Vendidos pela De Nigris", pe.fmt_int(mk["dn_mes"])),
                ("Nossa participação em 12 meses", f"{mk['share_12m']:.1%}".replace(".", ",") if mk["share_12m"] is not None else "—")]
        cw = (W - 2 * M - 28) / 3
        for i, (a_, b_) in enumerate(cols):
            p.t(M + 14 + i * cw, y - 32, a_, "R", 8, MUTED)
            p.t(M + 14 + i * cw, y - 50, b_, "D", 16, INK)
    if frase:
        p.par(M, 44, frase, W - 2 * M, "M", 8.5, MUTED, max_linhas=1)
    p.linha(M, 28, W - M)
    p.t(M, 17, "Fontes: Faturamento / Mapa de Vans, Mercabenco, CIMBB (check-in), SDR e Emplacamentos", "R", 6.5, MUTED)
    p.t(W - M, 17, "2/2", "R", 6.5, MUTED, "r")


def plano_padrao(r):
    """Texto inicial do Plano de Ação (o gestor edita antes de gerar o PDF)."""
    d = r.get("diagnostico") or {}
    itens = [a["acao"] for a in d.get("alertas", [])[:4]] or d.get("compromissos", [])
    return "\n".join(dict.fromkeys(itens))


def _status_mes(real, meta, em_andamento):
    if not meta:
        return ("info", "—")
    if real >= meta:
        return ("ok", "Meta atingida")
    if em_andamento:
        return ("atencao", "Em andamento")
    return ("alerta", "Abaixo da meta")


class _Fluxo:
    """Desenha de cima para baixo e abre página nova quando não cabe."""
    TOPO, BASE = H - M - 6, 48

    def __init__(self, c, r):
        self.c, self.r, self.p = c, r, _P(c)
        self.pag = 1
        self.y = self.TOPO
        self._moldura()

    def _moldura(self):
        p = self.p
        p.t(M, H - M + 4, "DE NIGRIS" if self.pag > 1 else "DE NIGRIS  ·  RELATÓRIO DE PERFORMANCE", "S", 7.5, MUTED, tracking=1.2)
        p.t(W - M, H - M + 4, f"{self.r['nome'].upper()}  ·  {rotulo_periodo(self.r).upper()}" if self.pag > 1
            else f"EQUIPE {self.r['equipe'].upper()}", "S", 7.5, MUTED, "r", tracking=1.2)
        p.linha(M, 30, W - M)
        p.t(M, 18, f"Fontes: {'Mapa de Vans' if self.r.get('equipe') == 'Van' else 'Faturamento'}, Mercabenco (consórcio), "
                   "CIMBB (check-in), SDR (leads) e Emplacamentos", "R", 6.5, MUTED)
        p.t(W - M, 18, f"Página {self.pag}", "R", 6.5, MUTED, "r")

    def precisa(self, h):
        if self.y - h < self.BASE:
            self.c.showPage()
            self.pag += 1
            self.y = self.TOPO
            self._moldura()

    def secao(self, titulo, sub="", h_conteudo=60, x0=None, w0=None, quebra=True):
        x0, w0 = (M if x0 is None else x0), (W - 2 * M if w0 is None else w0)
        if quebra:
            self.precisa(30 + min(h_conteudo, 17 * 5))     # título + pelo menos 3 linhas; o resto pode continuar
        p, y = self.p, self.y
        p.box(x0, y - 16, 4, 16, 1.5, INK)
        p.t(x0 + 12, y - 12.5, titulo.upper(), "B", 11.5, INK, tracking=0.6)
        if sub:
            p.t(x0 + w0, y - 11.5, sub, "R", 8, MUTED, "r")
        p.linha(x0, y - 23, x0 + w0, INK, 0.9)
        self.y = y - 28

    def tabela(self, cols, linhas, total=None, rh=16.5, x0=None, w0=None, fs=9.5):
        """cols: [(rótulo, fração_da_largura, alinhamento)]; célula pode ser (texto, status) para colorir."""
        p = self.p
        X0 = M if x0 is None else x0
        w = W - 2 * M if w0 is None else w0
        PAD = 8 if w > 300 else 5
        xs, x = [], X0
        for _, fr, _al in cols:
            xs.append(x)
            x += fr * w
        def cel(i, y, v, f="R", size=9.5, cor=INK2):
            rot, fr, al = cols[i]
            if isinstance(v, tuple):
                kind, txt = v
                if kind in COR_STATUS and txt != "—":
                    p.dot(xs[i] + PAD, y + 3.2, COR_STATUS[kind], 3.2)
                    p.t(xs[i] + PAD + 7, y, txt, "S", min(9, size), INK)
                else:
                    p.t(xs[i] + PAD, y, txt, "R", min(9, size), MUTED)
                return
            pad = PAD
            v = str(v)
            fn_ = _F[f]
            while pdfmetrics.stringWidth(v, fn_, size) > fr * w - 2 * pad and len(v) > 4:
                v = v[:-2].rstrip() + "…" if not v.endswith("…") else v[:-3].rstrip() + "…"
            if al == "r":
                p.t(xs[i] + fr * w - pad, y, str(v), f, size, cor, "r")
            elif al == "c":
                p.t(xs[i] + fr * w / 2, y, str(v), f, size, cor, "c")
            else:
                p.t(xs[i] + pad, y, str(v), f, size, cor)
        def cabecalho(y):
            p.box(X0, y - rh + 4, w, rh, 4, SOFT)
            for i, (rot, fr, al) in enumerate(cols):
                if al == "r":
                    p.t(xs[i] + fr * w - PAD, y - rh + rh * .55, rot.upper(), "S", 6.8, MUTED, "r", tracking=0.5)
                elif al == "c":
                    p.t(xs[i] + fr * w / 2, y - rh + rh * .55, rot.upper(), "S", 6.8, MUTED, "c", tracking=0.5)
                else:
                    p.t(xs[i] + PAD, y - rh + rh * .55, rot.upper(), "S", 6.8, MUTED, tracking=0.5)
            return y - rh
        self.precisa(rh * min(len(linhas) + 2, 5) + 6)
        y = cabecalho(self.y)
        for ln in linhas:
            if y - rh < self.BASE + (rh + 4 if total else 0):
                self.y = y
                self.precisa(10000)            # força página nova
                y = cabecalho(self.y)
            y -= rh
            for i, v in enumerate(ln):
                cel(i, y + rh * .3, v, "M" if i == 0 else "R", fs, INK if i == 0 else INK2)
            p.linha(X0, y + 1, X0 + w, HexColor("#ececf0"))
        if total:
            y -= rh + 2
            p.box(X0, y - 2, w, rh, 4, HexColor("#ececf0"))
            for i, v in enumerate(total):
                cel(i, y + rh * .21, v, "B", fs, INK)
        self.y = y - (14 if rh > 14 else 11)

    def lado_a_lado(self, blocos, rh=13, fs=8.5, gap=18):
        """Seções com tabela lado a lado. blocos: [(titulo, sub, cols, linhas, total)]."""
        hs = [28 + rh * (len(b[3]) + 1) + (rh + 2 if b[4] else 0) + 11 for b in blocos]
        self.precisa(max(hs))
        wc = (W - 2 * M - gap * (len(blocos) - 1)) / len(blocos)
        y0, ymin = self.y, self.y
        for i, (tit, sub, cols, linhas, tot) in enumerate(blocos):
            x0 = M + i * (wc + gap)
            self.y = y0
            self.secao(tit, sub, x0=x0, w0=wc, quebra=False)
            self.tabela(cols, linhas, tot, rh=rh, x0=x0, w0=wc, fs=fs)
            ymin = min(ymin, self.y)
        self.y = ymin

    def texto(self, txt, f="R", size=9.5, cor=INK2, lead=None, recuo=0):
        lead = lead or size * 1.45
        linhas = simpleSplit(txt, _F[f], size, W - 2 * M - recuo)
        self.precisa(lead * len(linhas) + 4)
        for l_ in linhas:
            self.p.t(M + recuo, self.y - size, l_, f, size, cor)
            self.y -= lead
        self.y -= 4

    def espaco(self, h):
        self.y -= h


def _num(v):
    return pe.fmt_int(v)


def n_p_zero(um_mes, nivel):
    return (not um_mes) and nivel >= 3


def _mil(v):
    """Valor curto para colunas estreitas: R$ 998 mil / R$ 2,5 mi."""
    if not v:
        return "—"
    if v >= 1e6:
        return f"R$ {v / 1e6:.1f} mi".replace(".", ",")
    return f"R$ {v / 1e3:.0f} mil"


def gerar_pdf_vendedor(r, fotos=None, frase="", data_apuracao="", plano=None):
    """PDF do vendedor em no máximo 2 páginas: se não couber, compacta listas em níveis."""
    for nivel in range(4):
        pdf, pags = _pdf_vendedor(r, fotos or {}, frase, data_apuracao, plano, nivel)
        if pags <= 2:
            break
    return pdf


def _pdf_vendedor(r, fotos, frase, data_apuracao, plano, nivel):
    """PDF do vendedor: cada indicador em seção própria, mês a mês, área de atuação e Plano de Ação."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"Performance {rotulo_periodo(r)} — {r['nome']}")
    c.setAuthor("De Nigris · Gestão Comercial")
    fx = _Fluxo(c, r)
    p = fx.p
    mt = r["metas"]
    mensal = r.get("mensal") or []
    mes_txt = lambda m: f"{pe.MESES[m['mes'].month]}/{m['mes'].year}"
    um_mes = len(mensal) <= 1
    T = (lambda linha: None if um_mes else linha)      # um mês só: a linha TOTAL seria repetida

    # ── identidade (centralizada)
    y = fx.y
    d = 72
    _foto(p, W / 2 - d / 2, y - d, d, fotos.get(r["chave"]), r["nome"])
    p.t(W / 2, y - d - 26, r["nome"], "D", 22, INK, "c")
    p.t(W / 2, y - d - 42, f"Vendedor(a) · Equipe {r['equipe']}", "M", 10, MUTED, "c")
    y -= d + 58
    # período e data de apuração
    bw = 440
    p.box(W / 2 - bw / 2, y - 42, bw, 42, 10, SOFT)
    p.t(W / 2 - bw / 4, y - 15, "PERÍODO APURADO", "S", 6.8, MUTED, "c", tracking=0.8)
    p.t(W / 2 - bw / 4, y - 32, rotulo_periodo(r), "B", 11.5, INK, "c")
    p.t(W / 2 + bw / 4, y - 15, "DATA DA APURAÇÃO", "S", 6.8, MUTED, "c", tracking=0.8)
    p.t(W / 2 + bw / 4, y - 32, data_apuracao or f"{_hoje():%d/%m/%Y}", "B", 11.5, INK, "c")
    p.linha(W / 2, y - 34, W / 2, LINE)
    y -= 56
    # resumo geral (cartão preto com 3 números)
    ch = 70
    p.box(M, y - ch, W - 2 * M, ch, 14, INK)
    cw = (W - 2 * M) / 3
    resumo = [("METAS ATINGIDAS (GERAL)", f"{r['nota']}%"), ("VEÍCULOS VENDIDOS", _num(r["vendas"]) if not r.get("sem_fonte_vendas") else "—"),
              ("FATURAMENTO NO PERÍODO", pe.brl(r["faturamento"]))]
    for i, (a_, b_) in enumerate(resumo):
        cx = M + cw * i + cw / 2
        p.t(cx, y - 22, a_, "S", 6.8, HexColor("#a1a1a6"), "c", tracking=0.9)
        p.t(cx, y - 52, b_, "D", 22 if i < 2 else 17, white, "c")
        if i:
            p.c.setStrokeColor(HexColor("#3a3a3c"))
            p.c.line(M + cw * i, y - 14, M + cw * i, y - ch + 14)
    fx.y = y - ch - 22

    def pct(a_, b_):
        return f"{a_ / b_:.0%}" if b_ else "—"
    met = lambda m, k: m["metas"].get(k)
    tem_meta_p = bool(mt.get("prospeccao"))
    interno = bool(r.get("interno"))
    _n = [0]
    def N(t):
        _n[0] += 1
        return f"{_n[0]} · {t}"
    leads_sub = f"{r['leads_abertos']} em aberto hoje  ·  {r['leads_parados_15d']} sem retorno há +15 dias"

    if um_mes:
        # ── um mês: cada indicador em largura total
        linhas = [[mes_txt(m), _num(m["vendas"]), _num(met(m, "vendas")) if met(m, "vendas") else "—",
                   pe.brl(m["faturamento"], 2), _status_mes(m["vendas"], met(m, "vendas"), m["em_andamento"])] for m in mensal]
        fx.secao(N("Vendas"), "veículos vendidos", 17 * (len(linhas) + 2))
        fx.tabela([("Mês", .26, "l"), ("Realizado", .14, "c"), ("Meta", .12, "c"), ("Faturamento", .24, "r"), ("Status", .24, "l")], linhas)
        linhas = [[mes_txt(m), _num(m["visitas"]), _num(met(m, "visitas")) if met(m, "visitas") else "—",
                   pct(m["visitas"], met(m, "visitas")), _status_mes(m["visitas"], met(m, "visitas"), m["em_andamento"])] for m in mensal]
        if not interno:
            fx.secao(N("Visitas / Check-ins"), "visitas presenciais registradas no CIMBB", 17 * (len(linhas) + 2))
            fx.tabela([("Mês", .26, "l"), ("Realizado", .14, "c"), ("Meta", .12, "c"), ("% da meta", .24, "r"), ("Status", .24, "l")], linhas)
        if r.get("checkins_loja") and not interno:
            fx.texto(f"{r['checkins_loja']} check-in(s) feitos na própria loja (Av. Dr. Rudge Ramos) não foram contados.", "R", 8, MUTED)
        linhas = [[mes_txt(m), _num(m["consorcio"]), _num(met(m, "consorcio")) if met(m, "consorcio") else "—",
                   pe.brl(m["consorcio_valor"], 2) if m["consorcio_valor"] else "—",
                   _status_mes(m["consorcio"], met(m, "consorcio"), m["em_andamento"])] for m in mensal]
        fx.secao(N("Consórcio"), "cotas vendidas (Mercabenco)", 17 * (len(linhas) + 2))
        fx.tabela([("Mês", .26, "l"), ("Cotas", .14, "c"), ("Meta", .12, "c"), ("Valor", .24, "r"), ("Status", .24, "l")], linhas)
        if tem_meta_p:
            linhas = [[mes_txt(m), _num(m["prospeccao"]), _num(met(m, "prospeccao")),
                       _status_mes(m["prospeccao"], met(m, "prospeccao"), m["em_andamento"])] for m in mensal]
            cols = [("Mês", .26, "l"), ("Clientes novos", .26, "c"), ("Meta", .24, "c"), ("Status", .24, "l")]
        else:
            linhas = [[mes_txt(m), _num(m["prospeccao"])] for m in mensal]
            cols = [("Mês", .26, "l"), ("Clientes novos visitados", .74, "c")]
        if not interno:
            fx.secao(N("Prospecção"), "1ª visita a clientes fora da carteira" + ("" if tem_meta_p else " · informativo"), 17 * (len(linhas) + 2))
            fx.tabela(cols, linhas)
            linhas = [[mes_txt(m), _num(m["leads"]), _num(m["leads_vendidos"])] for m in mensal]
            fx.secao(N("Leads do SDR"), leads_sub, 17 * (len(linhas) + 2))
            fx.tabela([("Mês", .26, "l"), ("Recebidos", .37, "c"), ("Viraram venda", .37, "c")], linhas)
        n_leads, rh_l, fs_l = [5, 4, 3, 0][nivel], 16.5, 9.5
    else:
        # ── vários meses: compacto (vendas em largura total, demais indicadores lado a lado)
        RH, FS = [13, 12.5, 12, 12][nivel], 8.5
        mc = lambda m: f"{pe.MESES[m['mes'].month][:3]}/{str(m['mes'].year)[2:]}"
        linhas = [[mes_txt(m), _num(m["vendas"]), _num(met(m, "vendas")) if met(m, "vendas") else "—",
                   pe.brl(m["faturamento"], 2), _status_mes(m["vendas"], met(m, "vendas"), m["em_andamento"])] for m in mensal]
        tot = ["TOTAL", _num(r["vendas"]), _num(mt["vendas"]) if mt.get("vendas") else "—", pe.brl(r["faturamento"], 2),
               _status_mes(r["vendas"], mt.get("vendas"), False)]
        fx.secao(N("Vendas"), "veículos vendidos", RH * (len(linhas) + 3))
        fx.tabela([("Mês", .26, "l"), ("Realizado", .14, "c"), ("Meta", .12, "c"), ("Faturamento", .24, "r"), ("Status", .24, "l")],
                  linhas, tot, rh=RH, fs=FS)
        ck = None if interno else (N("Check-ins"), "visitas no CIMBB",
              [("Mês", .19, "l"), ("Feitos", .15, "c"), ("Meta", .14, "c"), ("%", .14, "c"), ("Status", .38, "l")],
              [[mc(m), _num(m["visitas"]), _num(met(m, "visitas")) if met(m, "visitas") else "—", pct(m["visitas"], met(m, "visitas")),
                _status_mes(m["visitas"], met(m, "visitas"), m["em_andamento"])] for m in mensal],
              ["TOTAL", _num(r["visitas"]), _num(mt["visitas"]) if mt.get("visitas") else "—", pct(r["visitas"], mt.get("visitas")),
               _status_mes(r["visitas"], mt.get("visitas"), False)])
        cs = (N("Consórcio"), "cotas Mercabenco",
              [("Mês", .19, "l"), ("Cotas", .12, "c"), ("Meta", .11, "c"), ("Valor", .23, "r"), ("Status", .35, "l")],
              [[mc(m), _num(m["consorcio"]), _num(met(m, "consorcio")) if met(m, "consorcio") else "—",
                _mil(m["consorcio_valor"]),
                _status_mes(m["consorcio"], met(m, "consorcio"), m["em_andamento"])] for m in mensal],
              ["TOTAL", _num(r["consorcio"]), _num(mt["consorcio"]) if mt.get("consorcio") else "—",
               _mil(r["consorcio_valor"]), _status_mes(r["consorcio"], mt.get("consorcio"), False)])
        fx.lado_a_lado([cs] if interno else [ck, cs], rh=RH, fs=FS)
        if r.get("checkins_loja") and not interno:
            fx.texto(f"{r['checkins_loja']} check-in(s) feitos na própria loja (Av. Dr. Rudge Ramos) não foram contados.", "R", 7.5, MUTED)
        if not interno:
            if tem_meta_p:
                pr = (N("Prospecção"), "fora da carteira",
                      [("Mês", .28, "l"), ("Novos", .2, "c"), ("Meta", .16, "c"), ("Status", .36, "l")],
                      [[mc(m), _num(m["prospeccao"]), _num(met(m, "prospeccao")), _status_mes(m["prospeccao"], met(m, "prospeccao"), m["em_andamento"])] for m in mensal],
                      ["TOTAL", _num(r["prospeccao"]), _num(mt["prospeccao"]), _status_mes(r["prospeccao"], mt.get("prospeccao"), False)])
            else:
                pr = (N("Prospecção"), "informativo",
                      [("Mês", .4, "l"), ("Clientes novos visitados", .6, "c")],
                      [[mc(m), _num(m["prospeccao"])] for m in mensal], ["TOTAL", _num(r["prospeccao"])])
            ld = (N("Leads do SDR"), f"{r['leads_abertos']} em aberto",
                  [("Mês", .3, "l"), ("Recebidos", .35, "c"), ("Viraram venda", .35, "c")],
                  [[mc(m), _num(m["leads"]), _num(m["leads_vendidos"])] for m in mensal],
                  ["TOTAL", _num(sum(m["leads"] for m in mensal)), _num(sum(m["leads_vendidos"] for m in mensal))])
            fx.lado_a_lado([pr, ld], rh=RH, fs=FS)
        n_leads, rh_l, fs_l = [3, 2, 0, 0][nivel], RH, FS
    if interno:
        fx.texto("Vendedor(a) interno(a): cobrado(a) por vendas e consórcio. Check-in e leads do SDR não se aplicam.", "R", 8, MUTED)
    elif r["leads_abertos_lista"] and not n_leads:
        l0 = r["leads_abertos_lista"][0]
        fx.texto(f"{r['leads_parados_15d']} leads sem retorno há +15 dias. O mais antigo: {l0['cliente'] or l0['empresa'] or '—'}"
                 f" ({l0['dias']} dias). Lista completa no app.", "S", 8.5, INK)
    elif r["leads_abertos_lista"]:
        fx.precisa(rh_l * (n_leads + 1) + 34)
        fx.texto(f"Leads aguardando seu retorno ({r['leads_parados_15d']} sem retorno há +15 dias) — mais antigos primeiro:", "S", 8.5 if not um_mes else 9, INK)
        fx.tabela([("Cliente", .28, "l"), ("Empresa", .36, "l"), ("Telefone", .22, "l"), ("Dias", .14, "c")],
                  [[l["cliente"] or "—", (l["empresa"] or "—")[:34], l["telefone"] or "—", l["dias"]] for l in r["leads_abertos_lista"][:n_leads]],
                  rh=rh_l, fs=fs_l)

    # ── 6. SUA ÁREA DE ATUAÇÃO
    mk = r.get("mercado") or {}
    if mk:
        # Período curto sofre com o atraso do emplacamento (vende hoje, emplaca semanas depois): usa 12 meses.
        longo = r.get("n_meses", 1) >= 3
        tot_a, dn_a = (mk["area_mes"], mk["dn_mes"]) if longo else (mk["area_12m"], mk["dn_12m"])
        janela = "no período" if longo else "nos últimos 12 meses"
        fora = tot_a - dn_a
        base = mk.get("base_ate")
        dist = mk.get("tipo") == "distribuido"
        fx.secao(N("Seu mercado distribuído" if dist else "Sua área de atuação"),
                 ("emplacamentos dos clientes distribuídos a você" if dist else "emplacamentos na sua região") + (f" · base até {base:%d/%m/%Y}" if hasattr(base, "strftime") else ""), 150)
        bh = 74 if um_mes else 66
        fx.precisa(bh + 10)
        y = fx.y
        p.box(M, y - bh, W - 2 * M, bh, 12, HexColor("#fff2f1"))
        p.t(W / 2, y - (24 if um_mes else 21), f"{_num(fora)} de {_num(tot_a)} veículos emplacados {'nos seus clientes' if dist else 'na sua área'} {janela}", "B", 13, INK, "c")
        p.t(W / 2, y - (42 if um_mes else 38), "foram comprados em OUTRAS concessionárias. O cliente está comprando — e não é com a gente.", "S", 10, HexColor("#c4161c"), "c")
        p.t(W / 2, y - (60 if um_mes else 54), f"Com a De Nigris: {_num(dn_a)} ({(dn_a / tot_a if tot_a else 0):.1%})".replace(".", ",")
            + "  ·  As vendas mais recentes podem ainda não ter emplacado.", "M", 8.5, INK2, "c")
        fx.y = y - bh - 12
        conc = mk.get("concorrentes_mes") if longo else mk.get("concorrentes_12m")
        if conc:
            fx.texto(f"Quem mais vendeu {'nos seus clientes' if dist else 'na sua área'} {janela}: " + ", ".join(f"{k} ({v})" for k, v in conc.items()), "R", 8.5, INK2)
        if mk.get("perdidos") and not n_p_zero(um_mes, nivel):
            n_p = ([6, 5, 4, 3] if um_mes else [4, 3, 2, 0])[nivel]
            fx.precisa((16.5 if um_mes else 13) * (n_p + 1) + 34)
            fx.texto(f"Clientes da SUA carteira que compraram na concorrência (últimos 12 meses): {mk['cart_conc_n']} clientes, {mk['cart_conc_veic']} veículos.", "S", 9, INK)
            fmt_d = lambda d_: d_.strftime("%m/%Y") if hasattr(d_, "strftime") else "—"
            fx.tabela([("Cliente", .44, "l"), ("Comprou na", .32, "l"), ("Veículos", .11, "c"), ("Última", .13, "c")],
                      [[x["nome"].title()[:44], x["conc"], x["veic"], fmt_d(x["ult"])] for x in mk["perdidos"][:n_p]],
                      rh=16.5 if um_mes else 13, fs=9.5 if um_mes else 8.5)

    # ── atenção (o que se repete)
    sin = (r.get("recorrencia") or {}).get("sinais", [])[:4]
    if sin:
        fx.secao("Atenção · isso vem se repetindo", "", 20 + 16 * len(sin))
        for s_ in sin:
            lh = 16 if um_mes else 14
            fx.precisa(lh)
            p.dot(M + 8, fx.y - 6.5, VERM if s_["grave"] else AMBAR, 3.5)
            p.t(M + 18, fx.y - 10, s_["texto"], "S", 9.5 if um_mes else 9, INK)
            fx.y -= lh
        fx.espaco(10 if um_mes else 6)

    # ── PLANO DE AÇÃO
    itens = [l_.strip(" -•\t") for l_ in (plano if plano is not None else plano_padrao(r)).splitlines() if l_.strip(" -•\t")]
    fx.secao("Plano de ação", "combinado com o gestor", 40 + 26 * max(1, len(itens)))
    if not itens:
        fx.texto("Sem ações registradas para este período.", "R", 10, MUTED)
    fsz, ld_ = (10.5, 14) if um_mes and nivel < 2 else (9.5, 12.5)
    for i, it in enumerate(itens, 1):
        linhas_ = simpleSplit(it, _F["M"], fsz, W - 2 * M - 46)
        h = (14 if fsz > 10 else 10) + ld_ * len(linhas_)
        fx.precisa(h + 6)
        y = fx.y
        p.box(M, y - h, W - 2 * M, h, 9, CARD, LINE)
        p.c.setFillColor(INK)
        p.c.circle(M + 17, y - h / 2, 8.5, fill=1, stroke=0)
        p.t(M + 17, y - h / 2 - 3.2, str(i), "B", 9, white, "c")
        yy = y - (16.5 if fsz > 10 else 14.5)
        for l_ in linhas_:
            p.t(M + 34, yy, l_, "M", fsz, INK)
            yy -= ld_
        fx.y = y - h - (6 if fsz > 10 else 4)
    if frase:
        fx.espaco(4)
        fx.texto(frase, "M", 8.5, MUTED)
    c.showPage()
    c.save()
    return buf.getvalue(), fx.pag


def _sinais_curto(r):
    sin = (r.get("recorrencia") or {}).get("sinais", [])
    g = sum(1 for s_ in sin if s_["grave"])
    return f"{len(sin)} ({g} graves)" if sin else "—"


def _mi(v):
    return f"R$ {v / 1e6:.1f} mi".replace(".", ",") if v >= 1e6 else pe.brl(v)


def gerar_pdf_equipe(res, equipe, fotos=None, data_apuracao=""):
    rs = sorted([r for r in res.values() if r["equipe"] == equipe], key=lambda r: r.get("posicao", 99))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(H, W))  # paisagem
    p = _P(c)
    WW, HH = H, W
    if not rs:
        c.save()
        return buf.getvalue()
    per = rs[0]["periodo"]
    p.t(M, HH - M + 4, "DE NIGRIS  ·  PERFORMANCE COMERCIAL", "S", 7.5, MUTED, tracking=1.2)
    p.t(WW - M, HH - M + 4, f"PERÍODO: {rotulo_periodo(rs[0]).upper()}  ·  APURADO EM {data_apuracao or _hoje().strftime('%d/%m/%Y')}",
        "S", 7.5, MUTED, "r", tracking=1.2)
    p.t(M, HH - M - 30, f"Equipe {equipe}", "D", 26, INK)
    tot_v = sum(r["vendas"] for r in rs)
    tot_m = sum(r["metas"].get("vendas") or 0 for r in rs)
    tot_vis = sum(r["visitas"] for r in rs)
    tot_lp = sum(r["leads_parados_15d"] for r in rs)
    resumo = [("Vendas", f"{tot_v} / {tot_m}" if tot_m else str(tot_v)), ("Faturamento", _mi(sum(r['faturamento'] for r in rs))),
              ("Visitas", pe.fmt_int(tot_vis)), ("Consórcio", str(sum(r["consorcio"] for r in rs))),
              ("Leads parados +15d", str(tot_lp)), ("Metas atingidas (média)", f"{sum(r['nota'] for r in rs) / len(rs):.0f}%")]
    bw = (WW - 2 * M - 5 * 10) / 6
    for i, (a, b) in enumerate(resumo):
        x = M + i * (bw + 10)
        p.box(x, HH - M - 112, bw, 62, 12, SOFT)
        p.t(x + 12, HH - M - 68, a.upper(), "S", 6.5, MUTED, tracking=0.6)
        p.t(x + 12, HH - M - 96, b, "D", 17, INK)
    cols = [("#", 0.03), ("Vendedor", 0.23), ("% Metas", 0.05), ("Esforço", 0.06), ("Resultado", 0.07), ("Vendas", 0.07),
            ("Visitas", 0.075), ("Prospecção", 0.075), ("Consórcio", 0.075), ("Leads +15d", 0.07), ("Share 12m", 0.065), ("Sinais", 0.12)]
    tw = WW - 2 * M
    y = HH - M - 140
    x = M
    for nm, lw in cols:
        p.t(x, y, nm.upper(), "S", 6.5, MUTED, tracking=0.6)
        x += lw * tw
    y -= 7
    p.linha(M, y, WW - M)
    for r in rs:
        y -= 26
        if y < 50:
            break
        mk = r.get("mercado") or {}
        x = M
        vals = [str(r.get("posicao", "")), r["nome"], str(r["nota"]), str(r["esforco"]), str(r["resultado"]),
                (f"{r['vendas']}/{r['metas'].get('vendas') or '—'}", r["status"]["vendas"][0]),
                (f"{r['visitas']}/{r['metas'].get('visitas') or '—'}", r["status"]["visitas"][0]),
                (f"{r['prospeccao']}/{r['metas'].get('prospeccao') or '—'}", r["status"]["prospeccao"][0]),
                (f"{r['consorcio']}/{r['metas'].get('consorcio') or '—'}", r["status"]["consorcio"][0]),
                str(r["leads_parados_15d"]),
                f"{mk['share_12m']:.1%}".replace(".", ",") if mk.get("share_12m") is not None else "—",
                _sinais_curto(r)]
        for j, ((nm, lw), v) in enumerate(zip(cols, vals)):
            if isinstance(v, tuple):
                p.dot(x + 3, y + 3, COR_STATUS.get(v[1], MUTED), 2.8)
                p.t(x + 11, y, v[0], "M", 9, INK)
            elif j == 1:
                _foto(p, x, y - 6, 18, (fotos or {}).get(r["chave"]), r["nome"])
                nm_ = v if pdfmetrics.stringWidth(v, _F["S"], 9) < lw * tw - 30 else v[: int((lw * tw - 30) / 5)] + "…"
                p.t(x + 24, y, nm_, "S", 9, INK)
            elif j == 2:
                p.t(x, y, v, "B", 10, INK)
            elif j == 11:
                p.t(x, y, v, "R", 7.5, INK2)
            else:
                p.t(x, y, v, "R", 9, INK2)
            x += lw * tw
        p.linha(M, y - 9, WW - M, HexColor("#f0f0f2"))
    p.t(M, 22, "% Metas = média do quanto cada um cumpriu das metas de vendas, visitas, consórcio e prospecção. Sinais = metas abaixo do combinado 2+ meses seguidos (graves: 3+).",
        "R", 7, MUTED)
    c.showPage()
    c.save()
    return buf.getvalue()
