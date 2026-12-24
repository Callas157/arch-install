# Relógio Moderno

`relogio-moderno.plasmoid` é a cópia integral do anexo fornecido pelo usuário em
2026-11-17, sem instalação ou execução no computador de desenvolvimento.

- Nome recebido: `com.github.maylton.relogiomoderno.plasmoid`.
- SHA-256: `f08d4fe3a045c7bc10825e6abc6f4dbc5bec92c016dde03f2a00d7b6885f3ff2`.
- Identificador interno: `com.github.prayag2.modernclock`.
- Versão declarada: `1.0.0`; Plasma mínimo: `6.0`.
- Autor e licença declarados nos metadados: Prayag Jain, GPLv3.
- Projeto de origem declarado: https://github.com/prayag2/kde_modernclock.

O auxiliar valida e extrai o pacote na pasta do identificador interno. Reconhece
instalações existentes pelo metadata.json mesmo que a pasta tenha outro nome e
preserva seus arquivos. Não baixa código do projeto de origem durante a instalação.

# Relógio Japonês

`relogio-japones.plasmoid` reúne o widget criado pelo usuário no script
`relogio-japones.sh`, recebido em 2026-12-24, e a fonte que ele usa.

- Identificador interno: `local.callas.relogionoite`, o mesmo do script, para
  reconhecer quem já instalou o widget.
- Diferença em relação ao script: tamanho preferido menor no `main.qml`, porque o
  Plasma não deixa um widget ficar menor que esse valor.
- Fonte: Electroharmonix 4.001, de Ray Larabie (Typodermic), publicada em 2024
  sob CC0 (domínio público), conforme os metadados do próprio arquivo.
