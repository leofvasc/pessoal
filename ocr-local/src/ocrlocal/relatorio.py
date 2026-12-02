"""Relatório por folha em HTML (item 14). Não contém texto do documento: só números de folha, situação,
nota e o tipo do problema. Os valores dos números a conferir ficam apenas no manifesto (.ocr.json)."""

from __future__ import annotations

import html

SITUACAO = {
    "texto": "texto próprio (sem OCR)",
    "digitalizada": "digitalizada",
    "mista": "texto e imagem",
    "ilegivel": "texto embaralhado, lido pela imagem",
    "ocr_ruim": "OCR anterior ruim, refeito",
    "vazia": "em branco",
}
ALERTA = {
    "baixa_confianca": "leitura de baixa confiança",
    "trechos_ilegiveis": "trechos não lidos (manuscrito, assinatura, carimbo ou cópia ruim)",
    "numeros_a_conferir": "número que não fecha o dígito verificador",
    "girada": "folha endireitada",
    "sem_resultado": "nada reconhecido",
    "falha": "falha no reconhecimento",
}


def _faixas(nums: list[int]) -> str:
    if not nums:
        return "nenhuma"
    nums = sorted(nums)
    partes, ini, ant = [], nums[0], nums[0]
    for n in nums[1:] + [None]:
        if n is not None and n == ant + 1:
            ant = n
            continue
        partes.append(str(ini) if ini == ant else f"{ini}–{ant}")
        if n is not None:
            ini = ant = n
    return ", ".join(partes)


def gerar_relatorio(m: dict) -> str:
    r = m["resumo"]
    e = html.escape
    linhas = []
    for f in m["folhas"]:
        if not f.get("alertas") and f["situacao"] in ("texto", "vazia"):
            continue
        alertas = "; ".join(ALERTA.get(a, a) for a in f.get("alertas", [])) or "—"
        tipos = ", ".join(sorted({n["tipo"] for n in f.get("numeros_a_conferir", [])}))
        if tipos:
            alertas += f" ({e(tipos)})"
        nota = f.get("nota")
        linhas.append(f"<tr class='{'atencao' if f.get('alertas') and f.get('alertas') != ['girada'] else ''}'>"
                      f"<td>{f['folha']}</td><td>{e(SITUACAO.get(f['situacao'], f['situacao']))}</td>"
                      f"<td>{'' if nota is None else nota}</td><td>{alertas}</td></tr>")
    conferir = sorted(set(r["duvidosas"]) | set(r["com_trechos_ilegiveis"]) | set(r["com_numeros_a_conferir"])
                      | set(r["sem_resultado"]) | set(r["falhas"]))
    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Relatório de OCR</title>
<style>
:root{{--fundo:#fff;--texto:#1a1a1a;--borda:#c8c8c8;--alerta:#fff4d6;--forte:#7a4a00}}
@media (prefers-color-scheme:dark){{:root{{--fundo:#16181b;--texto:#eceff3;--borda:#444;--alerta:#3a2f12;--forte:#ffd58a}}}}
body{{font-family:"Segoe UI",system-ui,sans-serif;background:var(--fundo);color:var(--texto);max-width:60rem;margin:0 auto;padding:1.5rem 1rem;line-height:1.5}}
table{{border-collapse:collapse;width:100%}}th,td{{border:1px solid var(--borda);padding:.35rem .5rem;text-align:left;vertical-align:top}}
tr.atencao td{{background:var(--alerta)}} .destaque{{color:var(--forte);font-weight:600}}
</style></head><body>
<h1>Relatório de OCR</h1>
<p>Arquivo original: <b>{e(m['original']['arquivo'])}</b> ({m['original']['folhas']} folhas).<br>
Arquivo com o texto reconhecido: <b>{e(m['resultado']['arquivo'])}</b>.<br>
Gerado por {e(m['programa']['nome'])} {e(m['programa']['versao'])} em {e(m['criado_em'].replace('T', ' '))},
modelo {e(m['programa']['modelo'])}, neste computador e sem internet.</p>
<h2>Resumo</h2>
<p>Folhas que receberam OCR: {r['folhas_com_ocr']}. Folhas com texto próprio, mantidas como estavam:
{r['folhas_com_texto_proprio']}. Folhas em branco: {_faixas(r['folhas_vazias'])}.
Nota média do reconhecimento: {r['nota_media'] if r['nota_media'] is not None else '—'} (de 0 a 100).</p>
<p class="destaque">Folhas a conferir antes de pseudonimizar: {_faixas(conferir)}.</p>
<p>Um nome ou número mal lido não é encontrado pelo Pseudonimizador e fica sem troca. Nas folhas acima,
compare o texto reconhecido com a imagem, sobretudo nomes, CPF, números de processo e de contrato.</p>
<h2>Folhas com OCR ou com alerta</h2>
<table><thead><tr><th scope="col">Folha</th><th scope="col">Situação</th><th scope="col">Nota</th>
<th scope="col">Alertas</th></tr></thead><tbody>
{''.join(linhas) or '<tr><td colspan="4">Nenhuma folha precisou de OCR.</td></tr>'}
</tbody></table>
<p>Os valores dos números a conferir e a posição de cada palavra estão no arquivo
<b>{e(m['resultado']['arquivo'].rsplit('.', 1)[0])}.ocr.json</b>, guardado na mesma pasta.</p>
</body></html>
"""
