# Callas Periféricos — desenho aprovado em 2026-12-24

Um aplicativo no lugar do Callas Baterias e do Solaar, para fone Logitech G733, mouse Attack Shark X6,
teclado FreeWolf F75 e controle do Xbox. Funciona no Callas OS, Arch, CachyOS, Fedora e Bazzite.

## O que ele faz

- Um ícone na bandeja, iniciado com a sessão, sem janela nem pop-up. Aos 10%, uma notificação do
  sistema com som, uma vez por descarga; os dois podem ser desligados em Geral.
- O ícone da bandeja é branco e chapado, uma bateria com botões de controle (`icones/bandeja.svg`). O colorido fica no
  menu e na janela.
- No KDE, o ícone fica à esquerda do de internet. O Plasma ordena por categoria e nome, sem arrastar, e o Qt só publica como
  "Aplicativo"; por isso `item.py` publica o ícone como "Hardware". Fora do KDE, ou se o D-Bus falhar, vale o ícone do Qt.
- Botão direito: uma linha curta por aparelho (`Logitech G733: 53%`). Clicar na linha abre a seção do aparelho.
- A lista da bandeja só tem o que está em uso: 1 minuto sem sinal e o aparelho sai dela, voltando assim que responde. A
  última carga conhecida continua na janela, com o horário, mesmo depois de reiniciar o PC.
- Cabo USB do mouse e do teclado detectado sozinho. No fone, a recarga aparece se ele a informar.
- Fone: luzes, equalizador, retorno do microfone e desligamento automático.
- Mouse: botões, macros, DPI, sensor, luz e taxa de resposta.
- Controle: nível da bateria (o driver só informa quatro níveis) e brilho do botão Xbox.
- Teclado: bateria e cabo. Macros ficam para uma segunda etapa: o protocolo não é público.

## Regras

- O mouse é sempre lido antes de ser alterado; só os blocos mudados são gravados. Nunca se usa o relatório `0x10`,
  que põe o mouse em modo de gravação de firmware.
- Os X6 de identificação `0x10` informam 100% sempre que estão fora do cabo. Sem fio, a carga é estimada (`~80%`) pela
  última leitura no cabo e pelo tempo de uso; o ritmo é aprendido a cada recarga. Nada é enviado ao mouse para isso.
- Sem fio, o app segue o programa oficial do X6: só envia se houve um aviso de bateria nos últimos 6 s, espera a
  confirmação de cada bloco e para na primeira falha. Os ajustes vêm da cópia guardada na última leitura ou gravação;
  o rádio só é lido se ainda não há cópia ou quando a pessoa pede. No cabo, tudo é relido depois de gravar.
- A regra udev libera só a interface do fabricante de cada aparelho, nunca a de teclas.
- No Callas OS, o app substitui o Callas Baterias e o Solaar na instalação limpa e no Update (`baterias/INTEGRACAO.md`).
  Nas outras distribuições, eles só deixam de iniciar quando a pessoa pede, em Geral, e podem voltar pelo mesmo botão. O
  cartão só aparece quando um deles ainda abre com a sessão.

## Alternativas descartadas

- Adaptar o Callas Baterias: mantém os defeitos e não cobre fone nem controle.
- Interface por cima do Solaar: continua exigindo os dois programas.
