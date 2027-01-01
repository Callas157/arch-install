# Central IA (antigo Canto): guia para continuar o programa

Para o agente que cuida da Central Callas OS. Descreve a Central IA na versão **1.10.0**, publicada no **Callas OS 4.3.40**. O código no GitHub é a verdade: se este guia divergir dele, vale o código.

## O que é

Aplicativo de chat nativo para Linux com Claude, ChatGPT/Codex, Gemini, Grok e GitHub Copilot na mesma conversa, usando as chaves de API da pessoa e, no Copilot, a conta dela. Quando uma IA chega no limite, fica sem crédito ou sai do ar, a próxima continua de onde parou.

- Repositório: `https://github.com/Callas157/arch-install`, branch `main`
- Pasta: `programas-callas-os/canto`
- A Central instala, atualiza e remove em **Programas → Central IA**
- O nome mudou de Canto para Central IA a pedido do dono (1.2.0). Só mudou o que a pessoa vê. Pasta, executável `callas-canto`, identificador da janela, arquivo do menu, pasta de dados e ferramenta `atualizar_canto` **continuam com o nome antigo**: trocá-los perderia conversas, chaves, atualização e o atalho fixado.

### O que o dono pediu e continua valendo

- Nativo, todo em Rust. Não é web, não usa navegador nem servidor, e não deve parecer programa de Windows.
- Tema escuro (há um claro nos Ajustes), cantos arredondados, textos em português do Brasil.
- Chave de API fácil de colar, ver, copiar e trocar.
- Acesso total ao sistema e ao repositório, ditado e atualização própria **com qualquer IA**. Recurso novo tem de funcionar em todas, inclusive no Copilot, que tem caminho próprio.
- Parecer com o aplicativo do Claude no computador: ditado que escreve na hora, Fixados/Biblioteca/Projetos/Plugins na lateral, "X está trabalhando" com o tempo e o círculo do limite. Nada de linhas de comando soltas na conversa.
- **Toda atualização diz qual IA a fez** (pedido dele, 1.6.0), seja feita pela Central IA ou por fora. A linha `Feita por: <IA e modelo>` do CHANGELOG aparece no Histórico da Central; **Copiar** leva essa linha, o que mudou e o registro. Colado aqui, o campo já escolhe a mesma IA e modelo (`engine::update_author`, `same_ai`), com um clique para passar a outra. A escolha vale só para aquele pedido (`Draft.fix`). `tools::briefing` manda cada IA assinar com `engine::signature`.
- **Nada de atualização calada** (reclamação dele, 1.7.0). Toda versão entra em `novidades.json`, a mais nova primeiro, com `por` (qual IA fez) e `abrir` quando a novidade tem lugar na tela; o teste falha sem ela. A lista abre sozinha depois de atualizar e fica em Ajustes, Novidades; a Central usa o mesmo arquivo no Histórico. `update::watch` acompanha a versão no disco e a publicada, e o aviso fica no canto.
- **Fechar não perde o trabalho** (pedido dele, 1.7.0). `Chat.working` guarda a resposta em andamento a cada ação; `App::resume` continua dela ao abrir, no máximo três vezes seguidas sem avançar. Fechar ou reiniciar com IA trabalhando pergunta antes (`Dialog::Leave`). Com o computador desligado ela não trabalha: roda nele.
- Responder a ele em português simples e curto. **Não passar comandos de terminal para ele rodar**: o agente faz o trabalho.

## Antes de mexer

1. Buscar a `main` remota. Outras sessões publicam no mesmo repositório; em 2026-12-31 saíram três versões em poucos minutos.
2. Ler `programas-callas-os/AGENTS.md` e `programas-callas-os/instrucoes/versionamento.md`.
3. Não alterar o `README.md` da raiz sem pedido explícito, nem o `instalar-arch.sh` por causa da Central IA. Não criar pasta nova na raiz.
4. Publicar direto na `main`: sem branch, sem pull request e sem push forçado, salvo pedido dele.

## Arquivos

| Arquivo | O que faz |
| --- | --- |
| `src/main.rs` | Abre a janela; opções `--version` e `--sair`; reinício depois de atualizar |
| `src/providers.rs` | Formato das APIs com chave, leitura da resposta aos pedaços, ações pedidas pela IA, tradução dos erros, conferência da chave do GitHub |
| `src/copilot.rs` | GitHub Copilot: baixa o programa oficial, entra com a conta e conversa com ele |
| `src/engine.rs` | Laço da resposta: troca de IA, castigo depois do limite, resumo de conversa longa, ações e permissão |
| `src/tools.rs` | As ferramentas e as orientações que a IA recebe sobre o computador |
| `src/voice.rs` | Gravação do microfone, download do modelo e ditado com Whisper |
| `src/plugins.rs`, `plugins.json` | Plugins de cada IA e o catálogo |
| `src/update.rs` | Atualização do próprio aplicativo |
| `src/store.rs` | Conversas, projetos, ajustes e chaves em disco |
| `src/app.rs` | Estado e ações da janela |
| `src/view.rs`, `src/theme.rs`, `src/md.rs` | Telas, visual e ícones, Markdown |
| `tests/motor.rs` | Testes do motor, das ferramentas, da atualização e da voz |
| `tests/janela.rs` | Usa a janela como uma pessoa; fotos em `target/fotos` |
| `tests/comum/mod.rs` | Servidor falso que imita as APIs com chave, o GitHub e o download da voz |
| `tests/comum/copilot.py` | Programa do Copilot de mentira. `copilot-oficial.py` abre o de verdade com o servidor falso |
| `.cargo/config.toml` | Opções do Whisper para rodar em outros processadores. Não apagar |
| `empacotar.py` | Compila e gera `callas-canto.tar.gz`, o arquivo que a Central instala |

Fora da pasta:

- `central/callas-extras.py`: instalação, remoção, comparação de versão (`canto_current`), aviso e descrição da Central IA. `canto_menu` grava o nome e o ícone do menu, também para quem se atualizou pelo botão do aplicativo.
- `tests/test_canto.py`: testa o pacote de verdade com a Central.
- Listas que conhecem o pacote: `atualizador/callas-release.py`, `callas-security.sh`, `callas-update-gui-install.py`, `callas-update-state.py` e `central/instalar-central.sh`.

No computador da pessoa:

- Programa: `~/.local/share/callas-canto/`. A versão anterior fica em `callas-canto.anterior` quando o aplicativo se atualiza.
- Dados: `~/.local/share/canto/` (`conversas/`, `chaves.json`, `github.json`, `voz/`, `copilot/` e os demais). Continuam lá se ele for removido. **Nunca quebrar a leitura dos arquivos antigos**: campo novo precisa de valor padrão (`serde(default)`).

## Como funciona

### Troca de IA

O motor segue a ordem escolhida nos Ajustes. Uma IA que falha fica de fora por um tempo: o que a API pedir ou 60 s no limite, 30 min sem crédito, 24 h com chave recusada, 30 s fora do ar. Conversa grande demais é resumida.

### Ações no computador

Ferramentas, iguais para todas: `executar`, `escrever_arquivo`, `editar_arquivo` e `atualizar_canto`. Com plugin ligado, a IA dele ganha também `usar_habilidade`, que só lê e não pede permissão.

- Toda ferramenta tem o campo obrigatório `resumo`: uma frase simples do que a ação faz. É ela que aparece na tela. O comando só aparece ao abrir a ação ou no pedido de permissão.
- Na conversa fica uma linha só: "Claude está trabalhando… 1 min 12 s" com a etapa atual e, no fim, "Trabalhou por 1 min 12 s" (`Message.seconds`). Clicar mostra as ações.

- Acesso: **Acesso total**, **Perguntar antes** (padrão) e **Só conversar**. O padrão pergunta porque a Central distribui o aplicativo para outras pessoas; "Permitir sempre" liga o acesso total.
- Comandos rodam no `bash`, sem terminal, em sessão própria. Tempo padrão de 120 s, até 3600 s. Parar ou estourar o tempo encerra os filhos também.
- Administrador só pelo `pkexec`, que abre a janela de senha do sistema. **Não usar `sudo` nem tentar senhas**: tentativas sem terminal já bloquearam a conta do dono.
- Chaves de API e a do GitHub são apagadas da saída antes de ir para a IA.
- Limite de 150 passos por resposta.
- Se uma IA cai no meio, a próxima recebe o que já foi feito e não repete.

### Cuidados com cada API

- **Claude**: o raciocínio assinado volta igual, sem nenhuma alteração no que veio antes, e só para o mesmo modelo. Se algo mudou, vai sem ele; caso contrário a API recusa.
- **OpenAI**: usa `/v1/responses` com `store: false`; o raciocínio volta cifrado (`reasoning.encrypted_content`).
- **Gemini**: exige `thought_signature` nas ações. As feitas por outra IA vão com `skip_thought_signature_validator`.
- **Grok**: formato de chat comum; as ações podem vir inteiras ou em pedaços.

### GitHub Copilot

Não tem chave de API: a API interna recusa chave comum, e fingir ser outro aplicativo é proibido. O caminho permitido é o programa oficial (`@github/copilot-linux-x64` no npm), usado como no SDK do Copilot: escondido, por JSON-RPC.

- Ele pediu para não ter passo a passo: **Entrar com o GitHub** baixa o programa (190 MB, cerca de 650 MB em disco), abre o navegador e, depois de a pessoa confirmar, traz a conta e os modelos. Nada de colar chave.
- Tudo fica em `~/.local/share/canto/copilot/`, longe de um Copilot já instalado. A senha fica em `conta/config.json` (`storeTokenPlaintext`, para não abrir a janela do cofre do sistema) e é apagada da saída como as chaves. Em `chaves.json` vai só o nome da conta. **Sair** apaga a pasta inteira.
- As ações dele ficam desligadas (`availableTools: custom:*`). Só valem as daqui, com a permissão, o repositório travado e a limpeza de senhas de sempre.
- Cada resposta abre uma sessão com a conversa inteira numa mensagem só. Enquanto ele age, a sessão segue aberta e recebe só o resultado (`Session::answer`), uma ação de cada vez. No fim, a sessão é apagada do disco.
- Trocar de versão: mudar `VERSION` e `SHA256` em `copilot.rs` (baixar do npm e conferir com o `integrity` de lá), o nome em `tests/comum/mod.rs` e rodar `CANTO_COPILOT=/caminho/copilot cargo test --test motor -- --ignored oficial`.

### Limite de uso

O círculo ao lado do modelo mostra o limite que a API informa nos cabeçalhos de cada resposta (`providers::limit`). No Copilot é a cota do mês. Gemini não informa: o círculo fica vazio até ele bater no limite. **Chave de API não tem limite diário nem semanal como os planos**; "Hoje" e "Esta semana" são os tokens contados pelo aplicativo em `uso.json`, a partir da 1.3.0. Não inventar porcentagem semanal.

### Biblioteca e plugins

- **Biblioteca**: imagens e arquivos das conversas e os arquivos criados pelas IAs. É montada das conversas, sem índice próprio.
- **Plugins**: pacotes de habilidades (`SKILL.md` e `commands/*.md`), separados por IA. Ficam em `~/.local/share/canto/plugins/` e valem só para a IA escolhida, pela chave de API dela. Nada é instalado no site da IA. A IA recebe a lista de habilidades e abre a que precisar.
- `plugins.json` é o catálogo: 56 itens tirados dos catálogos oficiais da Anthropic, OpenAI, Google, xAI e GitHub, cada um preso a um commit conferido. Ficaram de fora os que dependem de conector (MCP) ou de entrar com conta. Para atualizar um item, trocar o `commit` e rodar `cargo test --test motor -- --ignored catalogo`, que baixa todos.
- Também aceita link de um repositório do GitHub. O pacote não escapa da pasta dele: atalhos e caminhos para fora são recusados.

### GitHub

A chave é colada em **Ajustes → Computador**. O git a recebe só para `github.com` e só durante o comando; nada é gravado na configuração do git da pessoa. Cada projeto pode ter uma pasta de trabalho.

### Repositório do projeto

Cada projeto pode ficar preso a **um repositório** (`Project.repo`, "dono/nome"), escolhido numa lista vinda da conta. Ele pediu isto porque tem um repositório de Linux e outro de Windows: toda conversa do projeto trabalha e envia só para o escolhido, com qualquer IA.

- O botão fica no campo de mensagem do projeto e das conversas dele, na tela do projeto e nas configurações (`repo_menu`).
- Na primeira conversa o aplicativo baixa o repositório em `~/.local/share/canto/repositorios/dono/nome`. Se a pasta de trabalho escolhida já é uma cópia dele, usa essa (`tools::project_folder`).
- As orientações mandam trabalhar só nele e enviar ao terminar. Além disso, o git só recebe a chave para esse repositório (`GitHub::env`). A API, com `GH_TOKEN`, não tem essa trava: ali vale só a orientação.

### Projetos

Menu no botão direito e nos três pontos, como no aplicativo do Claude: abrir, fixar, não lido, mudar nome, mover e configurações (nome, descrição, ícone, repositório e IA das conversas novas). A ordem é a da lista em `projetos.json`. Resposta que termina fora da tela marca a conversa como não lida. Conversa de projeto não aparece em Recentes: a bolinha de trabalho fica no projeto, e Recentes só mostra conversa solta. Não há coordenador: cada conversa fala direto com a IA.

Na tela larga, a conversa fica no meio e **Threads** / **Contexto** abrem numa aba à direita, como no Claude. Threads lista as conversas; clicar abre ali mesmo (`project_chat`), sem ir para outra tela. O histórico também fica logo abaixo do campo de conversa nova. Contexto guarda repositório, pasta, instruções e arquivos. O botão do modelo nesse campo mostra e grava `Project.provider` e `Project.model`: a conversa nasce nesse modelo, não na última IA usada. O menu abre com "Começar com" cada IA, sem precisar rolar a lista de modelos. Se ela está no limite, o nome fica vermelho.

### Ditado

Botão do microfone ou Ctrl+D. Grava com `parec` (reserva: `arecord`) e transcreve no próprio computador com o Whisper, sem depender da IA. O texto aparece **enquanto a pessoa fala** (`Ear::follow`): a primeira leitura entra na hora, a palavra do fim só fica quando a seguinte a repete, e se o começo mudar a correção entra. Esconder a frase até ela repetir deixava o campo mudo. O trecho fecha numa pausa de meio segundo, ou no ponto mais baixo depois de 12 s. Enquanto grava, as barras seguem o volume real da voz (`Recording::wave`). **Parar** (ou Ctrl+D) deixa o texto no campo; **Enviar** (ou Enter) termina e já envia, sem segundo clique, como ele pediu; Esc cancela. Sem nada ouvido, nada é enviado. O primeiro uso baixa 190 MB (Rápido) ou 574 MB (Mais preciso), com conferência SHA-256. Precisa de processador com AVX2. Há uma lista de nomes em `voice.rs` para acertar palavras como "GitHub"; nome novo que ele errar entra ali.

### Atualização própria

O botão nos Ajustes instala a versão da `main`. Quando a IA muda o código, `atualizar_canto` instala o executável que ela compilou. O novo só entra depois de provar que abre, e vale ao reiniciar. A Central só troca o aplicativo por uma versão **mais nova**.

## Passo a passo de uma atualização

1. Buscar a `main`, alterar o código e criar ou ajustar os testes.
2. Aumentar `version` em `canto/Cargo.toml`. Sem isso, ninguém recebe a mudança.
3. Compilar exige Rust, cmake e clang. Rodar `cargo test` em `canto/` e olhar as fotos em `target/fotos` se a tela mudou.
4. Rodar `python3 empacotar.py`. Ele recusa um programa que não abriria em Fedora, Debian e Ubuntu atuais (glibc acima de 2.39).
5. Conferir o tamanho de `callas-canto.tar.gz`: hoje 7,5 MB, com limite de **16 MB** no atualizador.
6. Rodar `python3 instrucoes/proxima-versao.py`; pôr o número em `atualizador/VERSION` e no topo de `atualizador/CHANGELOG.md` (manter o fim de linha CRLF).
7. Em `programas-callas-os`, rodar pelo menos `tests/test_canto.py`, `test_update_preparation.py`, `test_version.py`, `test_stage_compatibility.py`, `test_central_version_notice.py` e `test_extras.py`.
8. Buscar a `main` outra vez. Se outra sessão publicou, trazer a mudança e pegar o próximo número.
9. Atualizar este guia (`canto/AGENTS.md`) se a mudança alterou algo que ele descreve, inclusive a versão no topo.
10. Commit com título `Callas OS X.Y.Z: …`, push na `main` e comparar os arquivos publicados com os locais.

Na sessão de nuvem em que a 1.1.0 foi feita, `test_extras.py` já dava 8 erros antes da mudança (`DiskTests`, `IdleTests` e `RateTests`). Erro novo além desses é da alteração.

## Erros que já aconteceram

- **4.3.28**: o pacote do aplicativo passava do limite de download, de 4 MB, e travou a atualização da Central para todos. A 4.3.29 subiu o limite para 16 MB, e `test_update_preparation.py` confere isso.
- A Central trocava o aplicativo sempre que a versão era diferente e desfaria uma versão mais nova feita pela IA. Corrigido na 4.3.31.

## Ainda não testado de verdade

Passaram 41 testes em Rust, a instalação real dos 56 plugins do catálogo, a instalação pela Central em pasta temporária e o ditado no pacote final com frases geradas por computador. As IAs foram testadas só com o servidor falso. Do Copilot, o programa oficial conversou e agiu de verdade com o servidor falso no lugar da conta, e a entrada abriu a página do GitHub. No PC dele, o Grok e a chave do GitHub já funcionam de verdade. Falta confirmar:

- chaves reais de Claude, OpenAI e Gemini, inclusive ações com cada uma;
- **Copilot com uma conta real**: confirmar no navegador, a senha guardada valer depois de fechar, a lista de modelos, a cota e a resposta;
- escolher o repositório num projeto com a conta dele, baixar e enviar;
- o círculo com os limites reais de cada chave;
- um plugin em uso com cada IA;
- microfone real e a velocidade do ditado ao vivo;
- janela de senha do administrador;
- botão **Atualizar a Central IA** e o reinício.

Se ele relatar um erro, começar por essa lista.
