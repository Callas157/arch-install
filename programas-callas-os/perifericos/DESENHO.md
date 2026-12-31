# Callas Periféricos — desenho aprovado em 2026-12-24

Um aplicativo no lugar do Callas Baterias e do Solaar, para fone Logitech G733, mouse Attack Shark X6,
teclado FreeWolf F75 e controle do Xbox. Funciona no Callas OS, Arch, CachyOS, Fedora e Bazzite.

## O que ele faz

- Um ícone na bandeja, iniciado com a sessão, sem janela nem pop-up. Aos 10%, uma notificação do
  sistema com som, uma vez por descarga; os dois podem ser desligados em Avisos e início.
- O ícone da bandeja é branco e chapado, uma bateria com botões de controle (`icones/bandeja.svg`). O colorido fica no
  menu e na janela.
- No KDE, o ícone fica à esquerda do de internet. O Plasma ordena por categoria e nome, sem arrastar, e o Qt só publica como
  "Aplicativo"; por isso `item.py` publica o ícone como "Hardware". Fora do KDE, ou se o D-Bus falhar, vale o ícone do Qt.
- Botão direito: uma linha curta por aparelho (`Logitech G733: 53%`). Clicar na linha abre a seção do aparelho.
- A lista da bandeja só tem o que está em uso: 1 minuto sem sinal e o aparelho sai dela, voltando assim que responde. A
  última carga conhecida continua na janela, com o horário, mesmo depois de reiniciar o PC.
- Cabo USB do mouse e do teclado detectado sozinho. No fone, a recarga aparece se ele a informar.
- Fone: luzes, equalizador, retorno do microfone e desligamento automático.
- Voz da bateria: quando o fone liga, o app fala "Bateria, 80 por cento" no próprio fone, mesmo que a saída padrão do PC seja outra.
  São 101 frases gravadas por modelo de voz (`sons/bateria/<modelo>/0.ogg` a `100.ogg`), conferidas por um reconhecedor de fala:
  masculina, a padrão, com a voz Faber do Piper (dados CC0), e feminina, no estilo de heroína de anime, com a voz
  brasileira Shaiane do ElevenLabs (escolhida pelo Callas; tom médio perto de 290 Hz). O plano gratuito só permite uso sem fins
  lucrativos e exige o crédito "elevenlabs.io": ele fica na tela da voz e no título de cada arquivo. Só um desligamento visto pelo app conta: abrir o app com o fone já ligado não fala nada.
- O volume da voz (10 a 100%) é só dela: vai como opção do tocador e não mexe no volume do fone nem no do sistema.
- O toque curto no botão de ligar também fala a carga. O G733 avisa sozinho pelo recurso `8010` (`02` e, 18 ms depois, `00`); o de
  mutar, o volume e o desligamento segurando o botão não geram esse aviso. Conferido no aparelho do Callas em 2026-12-28.
- Mouse: botões, macros, DPI, sensor, luz e taxa de resposta.
- Controle: nível da bateria (o driver só informa quatro níveis) e brilho do botão Xbox.
- Teclado: bateria, cabo e brilho do RGB. Macros ficam para uma segunda etapa: o protocolo não é público.
- Luz do teclado: comando `07` (efeito, brilho 0 a 4, velocidade 0 a 4, direção, cor 0 a 7). O brilho não tem comando próprio, e
  o F75 não informa a luz em uso (bytes 7 a 63 da resposta `0e` vêm zerados). Por isso a pessoa escolhe o efeito antes, e nada é
  enviado ao abrir a página nem ao ligar o teclado. Fontes: F75-Suite-Free-Wolf (mesmo F75, a partir do programa oficial),
  ajazz-linux (comando `07` conferido em outro modelo com o mesmo receptor) e evofox-ronin-linux.
- Tempo até o RGB apagar: 2, 5, 8, 10 ou 15 minutos. O teclado (comando `0c`) só conhece 2, 15, 30 e nunca. Em 5, 8 e 10 ele fica
  em 15 e o app apaga antes, com o brilho no nível zero, que no F75 desliga os LEDs, e devolve a mesma luz na primeira tecla. O uso
  é percebido pelo contador de pacotes USB do sistema, sem ler as teclas. Se o app fechar, a luz é devolvida antes.
- O brilho foi confirmado pelo Callas no F75 em 2026-12-25; o nível mais baixo apaga. A troca por Fn não é vista pelo app: ao
  reacender, volta a última luz escolhida nele. Falta confirmar no aparelho o comando `0c` e os tempos.

## Interface (2.0.0, redesenhada do zero a pedido do Callas em 2026-12-29)

- Combina com a Central: mesmas cores, janela sem moldura do sistema, barra de título própria e cantos redondos. Sem barra lateral.
- Tela inicial "Mesa", escolhida por ele entre três modelos: só os aparelhos conhecidos, desenhados e do maior tamanho que couber,
  com nome e carga. Clicar em um abre a página dele; Voltar, Esc ou o botão lateral do mouse voltam para a mesa.
- Página do aparelho: faixa com o desenho e a carga, uma fileira de quadros com as partes (no fone: Luzes, Equalizador, Microfone e
  Voz da bateria) e, embaixo, só a parte aberta. Avisos e início e Sobre ficam na barra de título.
- Com os quatro aparelhos, são três em cima e o controle embaixo também em tela cheia: em linha ele achou feio.
- Macros do mouse: primeiro o botão, pelo número no desenho, e a macro dele ao lado. Os números são os do programa original (conferidos
  em uma captura do programa do R1, da mesma fabricante, e no rust-shark): 1 esquerdo, 2 direito, 3 roda, 4 lateral da frente,
  5 lateral de trás, 6 e 7 atrás da roda. O Callas lembrava do 4 como o de trás, mas a macro que ele gravou no programa original
  estava na posição 6 da memória, a do lateral da frente.
- Repetição da macro, feita pelo próprio mouse (byte 3): `01` repete sem parar até o próximo clique, e é o que o Callas usa em jogos, no
  botão 5; `02`, enquanto o botão estiver apertado; `00`, de 1 a 255 vezes. "Criar clique automático" já monta o clique esquerdo com 10 ms.
- A lista mostra exatamente os passos que vão para o mouse: a pessoa junta "Apertar e soltar", "Só apertar" e "Só soltar" quantas
  vezes quiser, até 50. O clique automático são os 23 cliques que o programa original gravou no mouse do Callas. Macro curta de versões
  antigas, que ia repetida às escondidas, aparece agora com os passos que estão no mouse.
- O quadro Teste aqui conta os cliques que chegam e avisa se o botão ainda faz Voltar ou Avançar. Ele só escuta a janela.
- Na parte Macros, Aplicar no mouse fica ligado mesmo sem mudança, para gravar de novo se o mouse não ficou com a macro.
- "Só dá um clique" era a libinput, não o mouse: abaixo de 25 ms ela toma o clique por defeito do botão e entrega um só, segurado até a
  macro parar (`libinput-plugin-button-debounce.c`). O kernel recebia centenas. A Central grava `ModelBouncingKeys=1`, só para o X6,
  em `/etc/libinput/local-overrides.quirks`; vale a partir do próximo início da sessão, e `sessao.py` avisa enquanto isso não ocorreu.
  Medida feita no kernel ou no hidraw não mostra o que os programas recebem.
- Medido no X6 dele em 2026-12-29, sem fio, só escutando: o modo `01` repete e para, com volta curta ou longa. A cópia guardada e o
  mouse não tinham a mesma macro.
- Os desenhos são SVG feitos em `desenhos.py`, e a luz deles segue a última lida do aparelho ou escolhida no app (`luzes`, na
  configuração). Desligado, o desenho apaga. Nada é enviado ou lido a mais por causa do desenho.
- `janela.py` tem a janela e a mesa; `visual.py`, as cores e as peças; `paginas.py`, `pagina_mouse.py` e `pagina_teclado.py`, as páginas.
- `icones/callas-perifericos.svg` é o ícone da dock, do menu e da janela. `icones/bandeja.svg` foi aprovado por ele e não muda.
- No KDE, quem desenha a moldura do menu da bandeja é o Plasma: o app só escolhe textos e ícones (azul ligado, verde carregando,
  vermelho com pouca carga). Fora do KDE, o menu inteiro é do app.

## Regras

- O mouse é sempre lido antes de ser alterado; só os blocos mudados são gravados. Nunca se usa o relatório `0x10`,
  que põe o mouse em modo de gravação de firmware.
- Os X6 de identificação `0x10` informam 100% sempre que estão fora do cabo. Sem fio, a carga é estimada (`~80%`) pela
  última carga completa e pelo tempo de uso, 1% por hora (só um X6 que informe menos de 100% no cabo ensina outro ritmo). Nada é enviado ao mouse para isso.
  No cabo o 100% também não vale enquanto ele carrega: o do Callas disse `03 10 40 03 0a` por 51 minutos até virar `02` (cheia), em
  2026-12-29. Só o `02` marca 100%; carregando, a estimativa sobe 40% por hora, uma suposição, e para em 95%.
  Sem nenhuma leitura no cabo, o app mostra "—" e pede o cabo, nunca o 100%. Até a primeira recarga, a descarga vale 1% por hora de
  uso, uma suposição. O programa oficial só mostra o que o mouse informa, então também fica em 100% nesses X6.
- Gravação igual à do programa oficial, lida no `X6.exe` sem executá-lo: DPI, luz, taxa, botões e só então as macros; o bloco dos botões
  vai sempre que houver macro; um segundo depois de cada parte da macro, meio segundo depois de cada confirmação, sem o nome da macro.
- Sem fio, o app segue o programa oficial do X6: só envia se houve um aviso de bateria nos últimos 6 s, espera a
  confirmação de cada bloco e para na primeira falha. Os ajustes vêm da cópia guardada na última leitura ou gravação;
  o rádio só é lido se ainda não há cópia ou quando a pessoa pede. No cabo, tudo é relido depois de gravar.
- A regra udev libera só a interface do fabricante de cada aparelho, nunca a de teclas.
- No Callas OS, o app substitui o Callas Baterias e o Solaar na instalação limpa e no Update (`baterias/INTEGRACAO.md`).
  Nas outras distribuições, eles só deixam de iniciar quando a pessoa pede, em Avisos e início, e podem voltar pelo mesmo botão. O
  cartão só aparece quando um deles ainda abre com a sessão.

## Registro da bateria do mouse (2.6.0, pedido do Callas em 2026-12-30)

- `registro.py` grava `~/.local/state/callas-perifericos/mouse-registro.csv` (colunas `data;evento;conexao;bruto;app_mostra;uso_h;avisos`).
  Passa de 1 MB, vira `mouse-registro-anterior.csv` e recomeça.
- Eventos: `app aberto`, `app fechado`, `conexão` (cabo, sem fio ou nenhuma), `aviso` (bytes novos desde o último resumo),
  `resumo` a cada 10 minutos com o total de avisos e `sem sinal`. Buraco no horário é o PC desligado ou suspenso.
- Com **Perguntar ao mouse de hora em hora** ligado (vem desligado), o app lê o bloco da taxa com o mouse acordado, a mesma
  leitura de Ler do mouse, anota se houve resposta e, pela leitura normal, o que o mouse avisar em seguida. Nada é gravado no mouse. Não se sabe
  se isso faz ele informar outra carga; é o que o registro vai mostrar.

## Alternativas descartadas

- Adaptar o Callas Baterias: mantém os defeitos e não cobre fone nem controle.
- Interface por cima do Solaar: continua exigindo os dois programas.
