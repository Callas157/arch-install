# Ultron: plano para mexer nos aplicativos

Plano escrito por grok-4.7 em 2 de janeiro de 2027, a pedido do Callas. Não é uma versão publicada.

Não comece esta atualização sozinho. O Callas quer executar nas próximas semanas, uma fase de cada vez, quando ele pedir essa fase. Este arquivo é a instrução. O código em `programas-callas-os/ultron` é a verdade. Se este plano divergir do código, vale o código, e você corrige o plano.

Repositório: `https://github.com/Callas157/arch-install`, branch `main`. Pasta: `programas-callas-os/ultron`. Versão instalada conferida: `1.51.0` em `app/callas_ultron/__init__.py`. A cópia que roda fica em `Documentos/Ultron`. Fora dela só as chaves e o endereço da pasta, em `~/.config/callas-ultron`.

Leia `ORIGEM.md` antes de mexer. Não altere `app/openultron`. Não publique uma versão do Callas OS nem do Ultron sem o Callas pedir.

## O que ele pediu

O Ultron já faz o que foi pedido até a 1.51.0. O próximo nível é este:

- Mexer nos aplicativos do PC quando ele pedir, não só abrir a janela.
- Listar o que está instalado e o que ainda pode ser instalado.
- Saber como cada aplicativo está na tela e escolher o caminho que funciona naquele aplicativo.
- No Discord, achar a pessoa no privado, entrar na call, falar na call e mandar mensagem. Isso já anda. O que não anda é a resposta. Quando a outra pessoa escreve de volta, o Ultron chega na conversa, mas não lê o que ela escreveu e não responde no mesmo assunto e no mesmo jeito.
- No servidor, achar chat e call anda pela metade. Tem de ficar no mesmo nível do privado.
- Abrir o navegador no YouTube, achar a live de alguém no YouTube e a live de alguém na Twitch.
- Achar um jogo na Steam e um jogo na Epic.
- Criar tarefas básicas. Ele falou "é a improdício". Trate como os dois sentidos, porque a frase não ficou clara: um lembrete ou uma tarefa simples que ele pede, e também a tarefa de ir até o fim num aplicativo sem parar no meio.
- A IA deste computador tem de aparecer na lista **Usando**, junto com as da nuvem. Hoje só as da nuvem aparecem ali.

Responda a ele em português simples. Não passe comando de terminal para ele rodar. Você faz, confere e conta em poucas palavras.

## O que foi conferido neste PC

Conferido com o Ultron 1.51.0 aberto no código e com os programas rodando. Não foi um chute.

- Placa: NVIDIA GeForce RTX 3060, 12 GB. A IA local instalada é `Qwen3.5-9B-Q4_K_M.gguf` com `Qwen3.5-9B-mmproj-F16.gguf`, em `Documentos/Ultron/IA-local`. O `ORIGEM.md` ainda fala em Qwen3.5-4B. O arquivo está velho. Não volte o modelo para 4B.
- Navegador padrão: `brave-origin.desktop`.
- Discord oficial rodando como `discord-phoenix` (`/home/callas/.config/discord/phoenix-2.0.102204/bin/discord-phoenix`). Atalho: `/usr/bin/discord`.
- Steam rodando. Biblioteca local em `~/.local/share/Steam/steamapps/appmanifest_*.acf`.
- Epic Games Launcher rodando. O ajudante da Central é `callas-epic.py --servir`. Não há `legendary` no PATH.
- O barramento de acessibilidade (`at-spi`) estava no ar. Dos 16 programas visíveis nele, o Discord não estava. A Steam também não. A Epic apareceu como `EpicGamesLauncher` com zero filhos. Sem essa árvore, o Ultron não lê o texto de dentro desses programas.
- O menu **Usando** está em `janela.py`, `fill_minds`. O comentário do código diz que a IA daqui fica sempre ligada e não entra na escolha. A lista só põe `Automático` e as nuvens com chave (`ias.PROVIDERS`). Por isso ele não acha a local nas opções do topo. A página Inteligências e o comando de voz `usar local` já existem. O buraco é só esse menu.
- Registro de 31 de dezembro: a ferramenta `discord` abre a conversa e prepara o texto. O envio pede confirmação. Não há, no registro recente, uma leitura bem-sucedida do texto que a outra pessoa escreveu.

## O que já funciona, e não refaça

- Abrir programa pelo arquivo `.desktop` (`ferramentas.py`, `programs` e `open_program`).
- Janela: trazer, monitor, maximizar, fechar (`janelas.py`).
- Mouse e teclado pelo `/dev/uinput` (`controle.py`), no máximo 12 passos por pedido (`STEPS` em `ferramentas.py`). Enviar, comprar e apagar pedem um sim.
- YouTube: `play_youtube` baixa a página de busca, pega o primeiro `videoRenderer` e abre o Brave nesse vídeo. Se não achar, abre a busca.
- Twitch: só a frase no cérebro, `abrir_site` em `twitch.tv/nome-do-canal`. Não procura live pelo nome da pessoa.
- Discord: atalho de teclado e título da janela para ir ao privado, colar o texto e apertar Enter. Call pela ferramenta `discord`. Na call, `chamada.py` se apresenta como IA e não tem ferramenta. Não ligue ferramenta na call.
- Modo automático (`automatico.py`): só na conversa privada que está aberta, título `@Apelido - Discord`. O texto da resposta pede o mesmo nível, mas o redator não vê a tela, não tem ferramenta, corta em 400 caracteres e, em assunto sério, devolve `CHAMAR` e não responde.
- Depois de enviar no privado, `navegar.watch` olha 10 minutos e só avisa: "Fulano respondeu: texto. Quer que eu responda?" Não responde sozinho. Se a lista de mensagens vier vazia, o aviso não leva o texto.
- A leitura das mensagens (`acessivel.py`, `messages`) procura uma lista cujo nome começa com `mensagens em`. O autor tem de bater com o apelido do título da janela. Figurinha, imagem e áudio viram um aviso de que não deu para ver.
- Lembrete de horário já existe no cérebro (`cerebro.py`, palavra `remind`, e a linha do agendador). Não crie um segundo despertador.
- A IA local sai da placa com jogo pesado ou memória curta (`local.py`, `blocked`). O registro mostra isso com o jogo `hex`. Não mexa nessa regra.

## Por que a resposta do Discord falha

O envio não precisa ler a conversa. Colar e apertar Enter chega. A resposta precisa do texto da outra pessoa. Esse texto só entra por três portas, e as três estão fechadas ou pela metade.

1. A árvore de acessibilidade. O `discord-phoenix` não está no `at-spi`. `navegar.read` devolve vazio. `read_messages` responde "Não consegui ler as mensagens dessa conversa agora." O Ultron abre a conversa (por isso "ele vem") e não tem o que a pessoa escreveu.
2. O aviso de resposta. Mesmo com texto, `watch` só pergunta se pode responder. Não redige no assunto dela.
3. O redator automático. Só roda se ele pediu "automático", só no privado aberto, e descarta a mensagem se o nome do autor na árvore não for igual ao apelido da janela. Servidor fica de fora. Imagem fica de fora.

O servidor anda "mais ou menos" pelo mesmo motivo. Ir à call e ao chat depende da lista `servidores`, `chats` e `calls` em `acessivel.py`. Sem a árvore, o atalho de teclado do privado ainda funciona. A lista do servidor não.

Não resolva isso com token de usuário do Discord, nem com self-bot, nem lendo o banco do Discord por baixo. Isso pode derrubar a conta dele. Use o cliente oficial que já está instalado.

## Fase 1. Ler e responder no Discord

Faça esta fase primeiro. É a falha que ele descreveu.

1. Force a acessibilidade ao abrir o Discord. O ponto é o `Exec` do atalho e o `open_program` quando o nome é Discord. Comece com `--force-renderer-accessibility`. Reinicie o Discord. Liste de novo os programas no `at-spi`.
2. Se o Discord aparecer, despeje a árvore de verdade e grave um trecho sem nome de amigo e sem texto de conversa, só os papéis e os rótulos das listas. Ajuste `acessivel.py` aos nomes que o phoenix usa hoje. Não chute que ainda se chama `mensagens em`.
3. Se o phoenix não expuser mensagem nenhuma, não finja que o clique resolve. Segunda porta: o aviso do KDE em `org.freedesktop.Notifications`. Terceira: `ver_tela` só na janela do Discord, com a IA local. Diga no código qual porta leu o texto. Se as três falharem, diga a ele a frase curta e pare. Não invente a resposta.
4. Quando o texto existir, a resposta tem de citar o assunto da última mensagem dela, no jeito dela, não um resumo para o Callas. `read_messages` hoje manda "conte em poucas palavras" e só devolve 6 linhas. Passe as últimas mensagens com autor e hora, e peça a resposta à última.
5. Se ele disse "responde" ou "manda uma resposta", redija e mostre o texto antes de enviar, como o envio já faz. Se o automático estiver ligado, envie sozinho só no privado que ele nomeou, e avise o que saiu.
6. Compare o autor pelo apelido, pelo nome de usuário e pelo título da janela. Igualdade exata de uma string só é o que perde a mensagem hoje (`automatico.waiting` e `navegar.watch`).
7. Assunto sério (dinheiro, endereço, saúde, encontro, senha) continua sem resposta automática. Papo aleatório tem de ser respondido. O `CHAMAR` não pode engolir uma conversa normal.
8. Imagem e figurinha: se o texto vier vazio e a porta 3 vir a figura, descreva em uma frase e responda a isso. Se não vir, diga que era figura e pergunte.
9. Servidor: a mesma leitura, depois de abrir o chat certo. Automático em servidor só se ele der o servidor, o chat e até quando parar. Num servidor tem muita gente. Não responda todo mundo.
10. Responder à mensagem (o botão Responder do Discord) só se a árvore mostrar esse botão na mensagem certa. Se não mostrar, mande uma mensagem normal que deixe claro a qual frase está respondendo. Não diga que respondeu à mensagem se não conferiu.

Prova, antes de dizer que ficou pronto:

- Teste sem Discord aberto: uma lista falsa com a frase única "o pato de borracha azul" tem de aparecer na redação. Se a redação não contém essas palavras, o teste falha.
- Neste PC, com o Discord reiniciado: peça para alguém mandar uma frase sem sentido. O Ultron tem de repetir essa frase para o Callas antes de enviar a resposta. Se ele responder sem a frase, a fase não fechou.
- Privado e um chat de servidor. Call continua sem ferramenta.

## Fase 2. YouTube, Twitch, Steam e Epic

Não clique a loja inteira se existir endereço ou protocolo. A Steam e a Epic não entregam a tela ao `at-spi`.

YouTube, em `play_youtube` e `first_video`:

- "Abre o YouTube" abre `https://www.youtube.com` no Brave. Não transforme isso em busca.
- "Procura tal vídeo" continua na busca, mas não aceite só o primeiro `videoRenderer` se o pedido for live.
- "Live de fulano" procura live. O HTML de live usa outro bloco, não só `videoRenderer`. Abra o vídeo ao vivo. Se não houver live, diga isso e abra o canal, não um vídeo antigo calado.
- Confira o título que abriu. Se a página não deu o título, diga que abriu a busca, que é o que o código já faz quando falha. Não diga "tocando" sem o título.

Twitch:

- Nova ação, não um palpite de slug. Busca pelo nome que ele falou. Abre a live se estiver no ar. Se o canal existir e estiver offline, diga que está offline e abra o canal. Se houver mais de um canal parecido, pergunte qual. Não chute o login.
- Não peça para ele criar chave da Twitch se a página de busca pública resolver.

Steam:

- Jogo instalado: leia `name` e `appid` dos `appmanifest_*.acf` e abra com `steam steam://rungameid/APPID`. Não clique a biblioteca.
- Jogo da loja: `steam steam://openurl/https://store.steampowered.com/search/?term=` com o nome. Diga o nome que a loja mostrou. Instalar só depois de um sim.
- A Central já tem `callas-steam-libraries.py`. Leia antes de supor que a biblioteca está só em `~/.local/share/Steam`.

Epic:

- Leia `programas-callas-os/central/callas-epic.py` e o protocolo do launcher antes de clicar. O processo no `at-spi` não tem filhos, então o clique é o último recurso.
- Achar o jogo: abra a busca da loja pelo protocolo ou pelo endereço, se existir. Se não existir, `ver_tela` e um clique conferido. Instalar ou comprar pede sim.
- Não baixe outro launcher. O oficial já está instalado.

Prova: quatro pedidos falados, um de cada. YouTube live de um canal que está no ar, Twitch de um canal no ar, um jogo que já está na biblioteca da Steam, um nome na Epic. Cada um abre o lugar certo e a frase dita bate com o que abriu.

## Fase 3. Lista de programas e o jeito de mexer em qualquer um

Hoje `programs()` só vê o menu `.desktop`. Não lista pacote, Flatpak, nem o que dá para instalar. A IA pode chamar `investigar` com `pacman -Q` se pensar nisso. Não há ferramenta para isso.

Faça `listar_programas` com três ações:

- `instalados`: nome do menu, pacote do `pacman -Q` e Flatpak, sem despejar a lista inteira na voz. Pergunte o pedaço ("os de jogo", "o que tem discord no nome") e devolva os que batem.
- `da_central`: o catálogo que a Central já mostra em Programas. A fonte está em `programas-callas-os/central/callas-extras.py`. Não copie a lista para um segundo arquivo que envelhece.
- `buscar`: `pacman -Ss` e, se o `paru` existir, a busca do AUR. Diga de onde veio. Instalar pede sim e usa a Central quando o programa for dela. Não instale calado.

Para mexer dentro do programa, crie um registro curto, no código nosso, não no OpenUltron. Uma entrada por programa que ele citou: Discord, Brave, YouTube, Twitch, Steam, Epic. Cada entrada diz como abre, como busca, e se a árvore de acessibilidade funciona. O cérebro usa a entrada antes do mouse.

Ordem, sempre:

1. Protocolo ou endereço da entrada.
2. Árvore de acessibilidade, se a entrada disser que funciona.
3. `ver_tela` e mouse, um passo, olhar de novo, próximo passo. Se a IA local estiver fora da placa por causa de jogo, diga a frase de `blocked()` e não clique no escuro.
4. Pare aos 12 passos e pergunte, como já faz. Não suba esse número para "tentar mais". Se uma tarefa precisa de mais, quebre em pedidos.

A foto da tela continua só na IA local (`local.look`). A nuvem recebe o texto. Não mande a foto para a nuvem.

## Fase 4. IA local no menu Usando

Arquivo: `janela.py`, `fill_minds`. A página Inteligências não precisa de outro botão.

- Inclua "IA deste computador" quando `local.installed()` for verdade.
- Se `blocked()` não for vazio, o item mostra essa frase e não fica marcado como se estivesse respondendo.
- Escolher o item chama o mesmo caminho de `set_mind_mode('local')` que a voz `usar local` já usa.
- `Automático` continua o padrão. Nuvem continua na lista. Trocar para local não apaga as chaves.
- Com jogo pesado aberto, a frase tem de ser a do jogo, não "sem IA".

Prova: abra o menu **Usando** e veja a local. Escolha ela e faça uma pergunta curta com a placa livre. Abra um jogo pesado e veja o item explicar por que saiu. Os dois estados têm de aparecer sem reiniciar o Ultron.

## Fase 5. Tarefas básicas

Não faça um aplicativo de agenda.

- Lembrete com hora: use o agendador que já existe. Confira que "me lembra às 9 de tomar água" dispara uma frase falada. Se não disparar, conserte esse caminho. Não crie outro.
- Tarefa sem hora: uma lista em `Documentos/Ultron/Memoria/tarefas.json`. Criar, listar e marcar como feita, por voz. No máximo o que cabe numa frase. "Para de anotar" não apaga essa lista. Isso é outro interruptor, o das notas de gosto.
- Tarefa dentro de um programa ("abre a Steam e acha o jogo"): é a fase 3, do começo ao fim, sem perguntar no meio se ele já pediu o fim.

## Ordem e versão

Uma fase por vez. Não misture a fase 2 no commit da fase 1.

Quando ele pedir para publicar a fase:

1. Busque a `main`. Outra sessão pode ter publicado no meio.
2. Aumente `VERSION` em `app/callas_ultron/__init__.py`.
3. Rode os testes que você criou e os que já existem na pasta `ultron`.
4. Rode `python3 empacotar.py` na pasta `ultron`.
5. A versão do Callas OS, o `CHANGELOG.md` e o `Feita por:` seguem `programas-callas-os/instrucoes/versionamento.md`. A linha `Feita por:` leva quem fez a fase. Se mais de uma IA mexeu, as duas, você por último.
6. Commit na `main`, sem branch, sem pull request e sem push forçado. Mensagem no formato `Callas OS X.Y.Z: ...`.

Não empacote este plano. Ele não muda o programa.

## O que não quebrar

- Call do Discord sem ferramenta, e ele se apresenta como IA.
- Senha, código e cartão: a pessoa digita. O automático não manda link nem segredo.
- Enviar, comprar e apagar pedem sim, salvo o automático que ele ligou de propósito no privado.
- IA local sai da placa com jogo pesado ou memória curta.
- A marca da voz copiada fica. Não tire.
- Chaves só em `~/.config/callas-ultron/cloud-keys.env`. Não vão para o Git.
- Texto de conversa de amigo não vira nota em `notas.py`. O código já marca `discord` em `FAILED` por isso.
- Português falado, uma ou duas frases, quando fala com o Callas. A resposta no Discord segue o jeito da outra pessoa, não esse limite de voz.
- Não altere `app/openultron`.

## Sugestão

Não tente uma "inteligência geral" que clica qualquer programa no escuro. Neste PC os três programas que ele mais citou (Discord, Steam, Epic) não entregam o texto pela acessibilidade. O caminho que aguenta é protocolo primeiro, leitura da árvore depois que ela existir, visão por último.

A fase 1 sozinha já tira a reclamação do privado. As outras podem esperar a semana em que ele pedir. Se a fase 1 mostrar que o phoenix não solta o texto nem com a acessibilidade forçada, pare e conte isso antes de inventar clique em cima de chat. Clicar no lugar errado manda mensagem para a pessoa errada.
