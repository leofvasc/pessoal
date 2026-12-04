# Orientações sobre as etiquetas

As etiquetas previstas são do tipo NTAG213, com 144 bytes de memória de usuário. O link do Tomo tem a forma `https://NOME.pages.dev/e/XXXXXXXXXX`. Com um nome de projeto de até 40 caracteres, a gravação ocupa no máximo cerca de 71 bytes, menos da metade da memória.

O token de 10 caracteres é gerado por gerador criptograficamente seguro, com 57 símbolos possíveis por posição (letras e números, sem os que se confundem, como 0, O, 1, l e I). Não é sequencial: ninguém consegue chegar à ficha de outro livro trocando caracteres do endereço.

O alcance da leitura depende do tamanho da antena da etiqueta e do celular e não pode ser ajustado por software. Etiquetas menores reduzem a leitura de lombadas vizinhas.

Recomendações antes de etiquetar o acervo:

1. Teste poucas unidades em livros reais, inclusive nos de lombada mais fina, com um Android e com um iPhone.
2. Alterne a altura de colagem entre livros vizinhos.
3. Em livros raros ou de valor, não cole a etiqueta no papel do livro; use um marcador ou ex-libris solto, ou a sobrecapa.
4. Confira a autenticidade do chip com o aplicativo NXP TagInfo.
5. Depois de gravar, torne a etiqueta somente leitura. A operação é permanente e impede que terceiros a regravem com outro link.

Quando uma etiqueta se perder ou estragar, desative-a na ficha do exemplar e grave outra. O histórico é mantido e o link antigo passa a exibir "Etiqueta desativada".
