"""Gera o PDF de teste (dados fictícios; CPF, CNPJ e processo com dígito verificador válido).

Folhas: 1 digitalizada com carimbo vertical do e-SAJ e número de folha como texto próprio; 2 digitalizada de
lado com rodapé do PJe horizontal; 3 de cabeça para baixo; 4 mista (texto digitado + captura de tela);
5 formulário digitalizado; 6 digitalizada em branco com número de folha; 7 texto próprio; 8 folha com
/Rotate 90; 9 digitalizada com camada de OCR anterior invisível e ruim; 10 fonte sem mapa de caracteres (texto extraído embaralhado), com /Rotate 90.

Uso: python gerar_casos.py saida.pdf
"""
import pymupdf, sys
corpo = """PODER JUDICIÁRIO DO ESTADO DO ACRE
Processo nº 0701234-95.2025.8.01.0001
Autor: João da Silva Pereira, CPF 529.982.247-25, residente na Rua das Acácias, 145,
Bairro Bosque, Rio Branco/AC, CEP 69900-123, telefone (68) 99912-3456.
Réu: Maria Aparecida dos Santos Oliveira, RG 1234567 SSP/AC.
Trata-se de ação de indenização por danos morais ajuizada em 15 de março de 2025,
em que a parte autora alega ter sofrido prejuízo no valor de R$ 12.345,67, conforme
contrato nº 4455667788 firmado com a empresa Comércio Exemplo Ltda., CNPJ 11.222.333/0001-81.
O veículo placa NEH3153, chassi 9BWZZZ377VT004251, foi apreendido.
Cumpra-se. Intimem-se as partes por meio de seus advogados."""
form = [("Nome", "Francisca das Chagas Lima"), ("CPF", "111.444.777-35"), ("Data de nascimento", "02/04/1980"),
        ("Endereço", "Travessa Guaporé, 77"), ("Bairro", "Cadeia Velha"), ("Telefone", "(68) 3224-5566"),
        ("Estado civil", "casada"), ("Profissão", "professora")]
def imagem_texto(texto, larg=595, alt=842, fs=11, x=60, y=80, dpi=200, ruido=False):
    d = pymupdf.open(); p = d.new_page(width=larg, height=alt)
    p.insert_textbox(pymupdf.Rect(x, y, larg-40, alt-40), texto, fontsize=fs, fontname="tiro")
    return p.get_pixmap(dpi=dpi)
def imagem_form(dpi=200):
    d = pymupdf.open(); p = d.new_page()
    p.insert_text((60,70), "FICHA CADASTRAL DO CLIENTE", fontsize=14, fontname="hebo")
    y = 110
    for r,v in form:
        p.draw_rect(pymupdf.Rect(55, y-16, 540, y+8), color=(0,0,0), width=0.6)
        p.insert_text((60,y), r+":", fontsize=10, fontname="hebo")
        p.insert_text((250,y), v, fontsize=10, fontname="helv")
        y += 24
    return p.get_pixmap(dpi=dpi)
out = pymupdf.open()
# 1: digitalizada com carimbo vertical e-SAJ (texto próprio) e número de folha
pix = imagem_texto(corpo)
p = out.new_page(); p.insert_image(p.rect, pixmap=pix)
p.insert_text((585, 800), "Este documento é cópia do original, assinado digitalmente por FULANO DE TAL, protocolado em 01/12/2025 às 10:00, sob o número 0701234-95.2025.8.01.0001", fontsize=6, rotate=90)
p.insert_text((520, 30), "fls. 12", fontsize=9)
# 2: digitalizada de lado (conteúdo girado 90) com carimbo horizontal próprio
p = out.new_page(); p.insert_image(p.rect, pixmap=imagem_texto(corpo, larg=842, alt=595), rotate=90)
p.insert_text((30, 830), "Assinado eletronicamente por: FULANO DE TAL - 01/12/2025 10:00:00 - Num. 998877 - Pág. 2", fontsize=7)
# 3: de cabeça para baixo
p = out.new_page(); p.insert_image(p.rect, pixmap=pix, rotate=180)
# 4: mista: texto digitado + captura de tela de formulário
p = out.new_page(); p.insert_textbox(pymupdf.Rect(60,60,540,260), "Conforme se verifica na ficha cadastral abaixo, a requerente prestou as informações pessoais ao banco, que as utilizou indevidamente para contratar empréstimo consignado sem autorização, o que se demonstra pela captura de tela do sistema a seguir reproduzida.", fontsize=11)
p.insert_image(pymupdf.Rect(60, 280, 540, 600), pixmap=imagem_form())
p.insert_text((60, 650), "Diante do exposto, requer a procedência dos pedidos.", fontsize=11)
# 5: formulário digitalizado
p = out.new_page(); p.insert_image(p.rect, pixmap=imagem_form())
# 6: digitalizada em branco com número de folha
d = pymupdf.open(); q = d.new_page(); bl = q.get_pixmap(dpi=100)
p = out.new_page(); p.insert_image(p.rect, pixmap=bl); p.insert_text((520,30), "fls. 17", fontsize=9)
# 7: texto próprio normal
p = out.new_page(); p.insert_textbox(pymupdf.Rect(60,80,540,780), corpo, fontsize=11)
# 8: página com /Rotate 90 cujo conteúdo é imagem em pé no espaço não girado (visualmente de lado)
p = out.new_page(); p.insert_image(p.rect, pixmap=pix); p.set_rotation(90)
# 9: digitalizada com camada de OCR anterior ruim (texto invisível sem sentido)
p = out.new_page(); p.insert_image(p.rect, pixmap=pix)
lixo = "Xq3 Wv9 zz1 Kp0 Rr7 Jx2 " * 60
p.insert_textbox(pymupdf.Rect(60, 80, 540, 780), lixo, fontsize=11, render_mode=3)
# 10: fonte sem mapa de caracteres verdadeiro: o que se vê é o texto certo, mas o texto extraído sai
# embaralhado (um /ToUnicode trocado na fonte); folha com /Rotate 90 (vista de lado)
p = out.new_page()
p.insert_textbox(pymupdf.Rect(60, 80, 540, 780), corpo, fontsize=11, fontname="cour")
troca = {}
for c in range(32, 127):
    ch = chr(c)
    if ch.isalpha():
        troca[c] = "]" if ch in "el" else (chr((c - 97 + 5) % 26 + 97) if ch.islower() else chr((c - 65 + 5) % 26 + 65))
    else:
        troca[c] = ch
linhas = "".join(f"<{c:02X}> <{ord(u):04X}>\n" for c, u in troca.items())
cmap = ("/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /Embaralhado def "
        "1 begincodespacerange <00> <FF> endcodespacerange\n"
        f"{len(troca)} beginbfchar\n{linhas}endbfchar endcmap CMapName currentdict /CMap defineresource pop end end")
x = out.get_new_xref(); out.update_object(x, "<<>>"); out.update_stream(x, cmap.encode())
for f in p.get_fonts():
    out.xref_set_key(f[0], "ToUnicode", f"{x} 0 R")
p.set_rotation(90)
out.save(sys.argv[1])
print("ok", out.page_count)
