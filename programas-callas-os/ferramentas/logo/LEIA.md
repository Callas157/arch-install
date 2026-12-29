# Logo do dragão em C

O desenho é código: `d.js` tem os vértices e `l.js` ilumina e fotografa com three.js.

1. Copie esta pasta para fora do repositório e rode `npm install` nela.
2. Extraia do `programas-callas-os/temas/sddm/montserrat.ttc` as fontes Medium (`m1.ttf`)
   e SemiBold Italic (`m2.ttf`).
3. Crie `tool/` com `camadas.html`, as duas fontes e um link `raw` para `../raw`.
4. Sirva a pasta: `python -m http.server 8124`.
5. `node r.js letra_corpo,letra_luz,letra_seg0,letra_seg1,letra_seg2,letra_seg3,letra_seg4,letra_seg5,letra_seg6,letra_seg7,letra_seg8,letra_seg9,letra_seg10`
6. `node camadas.js cam` e depois `gerar-plymouth.py cam`, no repositório.

`letra` é a logo escolhida. As outras formas em `l.js` são estudos que ficaram de fora.
