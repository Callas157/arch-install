# Callas OS

## Leitura obrigatória no início do trabalho



Instruções para agentes
Economia de tokens
No início de cada conversa, antes de analisar a tarefa, carregue $ultracave e $caveman-compress quando disponíveis. Use ultracave para responder de forma concisa, preservando os detalhes técnicos. Use caveman-compress apenas quando o usuário pedir a compressão de um arquivo e indicar seu caminho.


Antes de planejar ou implementar alterações, consulte a `main` remota atualizada de `Callas157/arch-install`, examine a árvore do repositório e leia estas instruções, [o roteiro de versionamento](instrucoes/versionamento.md), `atualizador/VERSION` e o histórico relevante em `atualizador/CHANGELOG.md`. Leia também os arquivos e as instruções relacionados à tarefa. Repita essa consulta em cada novo chat ou retomada; não dependa da memória de conversas anteriores. A regra vale também para tarefas no instalador da raiz ou em `assets/`. Antes de alterar o instalador, cumpra o backup obrigatório no Google Drive descrito abaixo.

## Autorização para editar o README

**É proibido alterar o `README.md` da raiz sem um pedido explícito do usuário para editar esse arquivo na tarefa atual.** A regra vale para ChatGPT, Codex, Claude e qualquer outro agente ou automação, inclusive para mudanças indiretas.

Sem esse pedido, preserve o README inteiro, incluindo links, comandos de instalação, imagens, referências de versão e formatação. Preserve também as imagens usadas exclusivamente pelo README. Pedidos genéricos de revisão, correção ou atualização do projeto e permissões dadas em tarefas anteriores não autorizam a edição.

## Regra obrigatória: cada opção respeita seu escopo

Estas regras devem ser lidas antes de qualquer tarefa, em cada novo chat e retomada. Não são sugestões: não as ignore, flexibilize ou contorne para concluir uma instalação. Leia também [a política de kernel](instrucoes/atualizacao-kernel.md) quando a tarefa alcançar atualização de pacotes, dependências, drivers ou agendamento. Um pedido para adicionar um aplicativo não autoriza manutenção geral do sistema.

| Opção | Escopo permitido |
| --- | --- |
| 2 — Atualizar aplicativos nativos | Atualizar aplicativos com as proteções existentes; preservar kernel, headers e NVIDIA. |
| 3 — Monitores | Escolher o monitor principal na sessão do usuário; não atualizar pacotes. |
| 4 — Atualizar geral | Fluxo separado para atualização geral, inclusive kernel/headers, sujeito à validação de compatibilidade. Com EAC instalado, atualiza de forma coordenada a pilha NVIDIA Open DKMS. |
| 5 — Callas OS Update | Adição ou remoção de aplicativos conforme a entrega autorizada e atualização de configurações do Linux/Callas OS. Nunca atualizar kernel ou driver NVIDIA. |

- **Callas OS Update não é atualização geral.** Na opção 5, é proibido atualizar, reinstalar, substituir, remover ou fazer downgrade dos pacotes de kernel, headers e driver NVIDIA, direta ou indiretamente por dependências, AUR, hooks, auxiliares ou agendamento. Isso inclui tentativas de “preparar”, “reparar” ou “completar dependências” para instalar um aplicativo.
- Se adicionar/remover/atualizar um aplicativo exigir alterar kernel, headers ou NVIDIA, interrompa essa transação e informe o impedimento. Não instale o aplicativo dessa forma e não execute atualização geral como alternativa.
- Atualizações são exclusivamente manuais por pedido explícito do usuário em 2026-11-15. Instalação limpa, opção 5 e reaplicação do modo manual devem desativar os timers de atualização atuais e antigos; nunca reativá-los. Preserve datas históricas sem executá-las nem recalculá-las. A limpeza periódica não é atualização de pacotes. Essa política abrange as atualizações gerenciadas pela Central; preserve os mecanismos internos de atualização da Steam e do Discord, conforme esclarecimento explícito do usuário. Não bloqueie esses mecanismos ao aplicar o modo manual.
- **Exceção de 2026-12-30, por pedido do usuário:** a Central pode atualizar a si mesma sozinha, só quando a pessoa ligar a atualização automática (vem desligada). Usa o mesmo caminho do botão, inclusive a opção 5 quando a versão muda partes do sistema, e nunca atualiza kernel, driver, pacotes ou aplicativos. Quem procura e instala é a janela aberta ou o ícone da bandeja; não crie timers. Sem a opção, nenhuma versão começa a ser instalada antes de a pessoa ver as novidades e clicar em **Atualizar agora**.
- **Liberdade de administração — 2026-12-01.** O usuário pode instalar, trocar ou remover kernels, drivers e personalizações diretamente pelo Pacman ou por ferramentas do Arch. Não instale hooks globais de veto, listas `IgnorePkg` do projeto ou rotinas que revertam escolhas manuais. Migre os hooks antigos do Callas OS. Verificações e limites de escopo podem valer para a operação específica acionada na Central.
- **Novas instalações** usam os pares `linux`/`linux-headers` e `linux-lts`/`linux-lts-headers` atuais dos repositórios do Arch. Para hardware compatível, instale a pilha NVIDIA Open DKMS atual dos mesmos repositórios, sem fixar versão, por pedido explícito do usuário em 2026-12-24. O padrão da instalação não é uma trava permanente.
- O Callas OS Update diagnostica o boot antes de alterar seus arquivos. Em instalações com boot personalizado ou NVIDIA inconsistente, preserve o boot e mostre a etapa pendente. O reparo DKMS fica no painel **Driver NVIDIA → Reparar versão instalada**, acionado pela pessoa.
- Antes de publicar, revise o caminho completo da opção afetada, incluindo os auxiliares e efeitos indiretos. Testes simulados e compilação bem-sucedida não comprovam funcionamento dos jogos, dos dois monitores ou boot real. Não anuncie essas garantias sem validação correspondente.
- Exceções não podem ser presumidas por um agente: precisam de instrução explícita do usuário para aquela tarefa. Não use urgência, conveniência ou falha de dependência para ultrapassar o escopo autorizado.

### Kernel da instalação limpa e seleção manual

Na instalação limpa, a primeira entrada do GRUB inicia o kernel atual do Arch após cinco segundos. O LTS é a segunda entrada. Preserve a seleção de boot e a contagem existentes em migrações.

**Central Callas OS → Kernel Linux** instala ou reverte o par principal escolhido. **Driver NVIDIA** permite trocar a versão de uma pilha oficial Open DKMS instalada em hardware compatível. A experiência de jogo só pode ser confirmada na GPU e no jogo em questão. A opção 5 atende a aplicativos e configurações.

## Favoritos do menu do KDE

- Preserve os favoritos existentes. A instalação limpa deve fixar Central Callas OS, Konsole, Configurações do Sistema, o gerenciador de tarefas (Mission Center ou Monitor do Sistema do KDE), Discord e Steam no menu Favoritos, junto dos demais favoritos aprovados disponíveis no sistema. Gere a lista após instalar os aplicativos, incluindo os Flatpaks.
- Em correções de sistemas instalados, acrescente as entradas necessárias sem limpar a lista do usuário. Preserve a liberdade de fixar e desafixar aplicativos. O Brave Origin é o navegador padrão da instalação limpa e pertence aos atalhos do painel, conforme o perfil de desktop.

## Organização de imagens e diretórios na main

Esta regra vale para ChatGPT, Codex, Claude e outros agentes ou automações. Só crie um novo diretório na raiz da `main` quando o usuário pedir explicitamente ou aprovar a criação antes da alteração. Reutilize as pastas existentes por tipo de recurso, inclusive para novas variantes dos temas Glass.

- Em `assets/wallpapers/desktop/`, guarde os papéis de parede do desktop. Use o padrão `callas-wallpaper-<tema>.<ext>` para novas variantes.
- Em `assets/wallpapers/lockscreen/`, guarde as imagens de bloqueio. Por exemplo, um upload chamado “Wallpaper Retro — tela de bloqueio” vai para `assets/wallpapers/lockscreen/callas-lockscreen-retro.<ext>`.
- Em `assets/login/`, guarde os fundos do SDDM. Use `callas-login-<tema>.<ext>` para novas variantes.
- Em `assets/logo/`, guarde os ícones do sistema, do menu de aplicativos e da dock do KDE. Preserve os nomes canônicos dos ícones padrão.
- Ao revisar um upload em qualquer lugar do repositório, identifique a finalidade e o tema pelo nome e pelo conteúdo. Mova o arquivo para a pasta existente e normalize o nome, mantendo a extensão correspondente ao formato real. Se a finalidade estiver ambígua ou se o destino já contiver outra imagem, confirme com o usuário antes de mover ou sobrescrever.
- Atualize no mesmo conjunto de alterações os caminhos da Central, do instalador e do atualizador que consomem o arquivo. Verifique a disponibilidade de cada recurso obrigatório e o comportamento dos temas sem imagem própria. Não recrie `assets/callas-glass/` nem introduza outra pasta que misture finalidades.

## Limpeza de arquivos substituídos ou obsoletos

- Ao publicar uma imagem que substitui outra para a mesma finalidade, remova a anterior na mesma entrega quando ela estiver comprovadamente sem uso. Exemplo: uma nova captura da Central substitui a captura antiga exibida no README. Confirme os caminhos e retire a captura antiga sem pedir confirmação adicional. A regra de autorização para editar o README continua valendo.
- Antes de remover, verifique referências no código e na documentação, arquivos baixados pelo instalador e pelo atualizador, temas, padrões como curingas e listas geradas, conteúdo de pacotes, catálogos opcionais e caminhos usados por versões anteriores ainda suportadas.
- Se um arquivo comprovadamente obsoleto ainda for exigido por uma lista ou referência desnecessária, ajuste os consumidores afetados na mesma entrega e valide a instalação limpa, a Central e o Callas OS Update conforme o alcance da mudança.
- Quando houver dúvida sobre uma imagem antiga, mostre o caminho e o motivo e pergunte ao usuário antes de apagar. Preserve imagens oferecidas para seleção manual, arquivos com papel de compatibilidade e material histórico intencional até haver uma decisão explícita sobre eles.

## Regras existentes do projeto

- Keep the repository root limited to the existing `assets/`, `programas-callas-os/`, `instalar-arch.sh`, and `README.md`. New programs, metadata, docs and tests belong inside `programas-callas-os/`; visual resources belong inside `assets/`. Do not create extra top-level files. New root directories require explicit user authorization as described above.

- Preserve `instalar-arch.sh`, canonical program paths and existing installation short links. The root updater bridge was retired after the user confirmed migration; do not recreate it.
- Apply authorized updates directly to `main`, preserving canonical paths and installer/update URLs. Do not create branches or pull requests unless the user explicitly requests them.
- Keep embedded `put-update` and `callas-nekofetch` in the installer identical to their canonical files under `programas-callas-os/atualizador/`.
- Every delivery must cover both clean installation and Callas OS Update. Check the current installer together with the migration before publishing. Shared helpers must come from the same verified release; update embedded copies when applicable and test the files actually staged/installed. A shared-helper change may already serve both flows without changing the installer itself; verify this instead of relying on file timestamps. Never publish an updater-only fix when clean installation needs the same correction.
- Aplicativos distribuídos pelo Update devem ser declarados em `atualizador/callas-apps.json`, compartilhado com a instalação limpa. Consulte [o contrato do catálogo](instrucoes/catalogo-aplicativos.md): adições usam `present`; remoções para máquinas antigas usam `absent`; entradas anteriormente gerenciadas retiradas do catálogo são removidas pelo registro local. Preserve aplicativos pessoais, dados e processos ativos; não mantenha provisionamento paralelo que reinstale um app retirado do catálogo.
- Preserve the installer's initial hardware detection, disk selection and account/password prompts. Prepare shared installation files only after these prompts, within the automatic installation sequence and before destructive disk operations. Sharing verified helper code must never display the Callas OS Update interface/banner/file list during installation; detailed updater progress belongs to option 5 on the installed system. Clean installation applies current configurations automatically in its own setup flow.
- Keep driver selection explicit in Driver NVIDIA. General Update preserves that selection unless the installed EAC profile requires a coordinated NVIDIA Open DKMS update. Remove old project-managed IgnorePkg blocks during configuration migration and preserve user-managed settings.
- User-visible logs and backups belong under the user's XDG Documents folder: `Callas OS/Callas OS Logs` and `Callas OS/Callas OS Backups`. Backup archives stay root-only and bounded by the configured combined quota. Migrate existing files without overwriting collisions or following symlinks.
- Validate relevant changes with the offline test suite and shell/Python syntax checks. Clearly distinguish mocked checks from real Arch, boot, VM and hardware validation.

## Compatibilidade de atualização entre versões

Por pedido explícito do usuário em 2026-11-17, a distância entre releases não deve exigir atualizações intermediárias. O cliente instalado deve preparar a entrega atual completa, com auxiliares e assets do mesmo commit verificado, e retomar etapas pendentes sem apagar escolhas do usuário. Cada mudança de formato/auxiliar deve manter compatibilidade com os formatos existentes e adicionar casos históricos à suíte. Não valide migrações somente contra o instalador mais recente; consulte [a política de compatibilidade](instrucoes/compatibilidade-atualizacoes.md).

A compatibilidade não autoriza contornar corrupção real, dependências protegidas ou validações de boot, nem transformar a opção 5 em atualização geral. Preserve configurações de boot funcionais até validar as candidatas; erros devem identificar a incompatibilidade e manter a retomada. Testes simulados não autorizam prometer boot ou atualização universal em máquinas não verificadas.

Brave Origin é o padrão somente da instalação limpa. Em máquinas existentes, ele permanece opcional na lista de aplicativos da Central: o Callas OS Update não deve instalá-lo automaticamente, remover o Brave tradicional nem trocar o navegador padrão do usuário.

## Primeiro boot após instalação limpa

### Mídia de instalação com Ventoy

- Para o ambiente do Callas, use o pendrive Ventoy existente. Automatize a geração ou reutilização da chave local, a assinatura, a preparação da mídia e a cópia para o Ventoy. Mantenha a chave privada no ambiente local protegido e valide a confiança antes de formatar. Quando a UEFI exigir cadastro local, prepare o certificado público e identifique apenas a ação que precisa ser feita no firmware. Preserve as chaves já cadastradas e o TPM 2.0.

### Revisão de alterações críticas do instalador

Antes de implementar mudanças em Secure Boot, TPM 2.0, discos, kernel ou dependências essenciais, revise todo o fluxo da mídia até o primeiro login. Planeje a preparação dos pacotes e a validação de confiança antes da primeira formatação. Confira as listas de pacotes do Arch, AUR e Flatpak, inclusive fontes, assinaturas, dependências e saída quando um aplicativo falha. O boot utilizável deve estar preparado antes do provisionamento de aplicativos.

Registre a versão testada, os erros reproduzidos e os testes executados. A instalação limpa em VM com Secure Boot e TPM 2.0 ativos vem antes da máquina principal. Confira o primeiro boot pelo disco virtual, a recuperação pelo LTS e os avisos de aplicativos. Use testes isolados para reproduzir falhas e registre separadamente o que ainda precisa de validação no firmware e no hardware reais.

### Discord: preservar a última janela e evitar interferência indireta

O Discord já apresentou regressões recorrentes de posição em tarefas sem relação
com ele. Por pedido explícito do usuário em 2026-11-17, revise os efeitos indiretos
de Update, monitores, sessão, autostart e regras do KWin antes de qualquer entrega
que alcance esses caminhos. Uma alteração no relógio ou na Central não autoriza
redefinir a janela do Discord.

- Ao abrir ou iniciar com o PC, o Discord deve recuperar o monitor, a posição, o
  tamanho e o estado (normal, maximizado ou tela cheia) da última janela principal.
  O usuário o mantém no monitor secundário; nunca force o principal nem grave
  coordenadas transitórias de splash/login/encerramento como preferência.
- Preserve valores aprendidos, regras pessoais, ordem e identificadores. Trate os
  formatos `General/Order` e `General/rules` conforme o KWin instalado; escrever
  uma lista legada incompleta pode fazer o KWin descartar regras de outras janelas.
- Se uma entrega interferir com o Discord, inclua a correção e regressões antes de
  publicar. Não resete perfis, login, dados, atalhos ou as janelas de outros apps
  para contornar o problema. Preserve a política do primeiro boot e o atualizador
  interno do Discord.
- Desde a 3.76.0, um lugar guardado em **Central → Janelas** (`janelas/callas-lugares.py`) vale
  sobre a memória automática: `callas-discord.py` sai de cena enquanto o Discord estiver nessa
  lista, o encaixe automático estiver ligado (3.77.0) ou a Central estiver lembrando as janelas.
- Desde a 3.82.0, por pedido do usuário, a Central salva sozinha onde cada janela foi deixada, a cada
  mudança e direto no disco. Só conta o que a pessoa faz: splash, login, encerramento, jogo, tela
  cheia e monitor que apaga nunca viram preferência. Um lugar escolhido na lista fica fixo.
  Testes isolados: `python tests/probes/lugares_native.py` e o mesmo com `--memoria`.
- Testes simulados não comprovam restauração após reiniciar o PC. Registre quais
  cenários foram efetivamente verificados; não feche Discord, chamadas ou a sessão
  do usuário apenas para declarar um teste de boot concluído.

Por pedido explícito do usuário em 2026-12-26, Steam, Discord e navegadores **só podem abrir sozinhos depois que a pessoa abrir cada um pela primeira vez**. Vale por aplicativo: abrir a Steam não libera o Discord. Reiniciar o PC, quantas vezes for, ou sair e entrar na sessão nunca libera nada. Depois do primeiro uso, Steam e Discord iniciam com o sistema normalmente. `sessao/callas-autostart.py` reconhece o primeiro uso pelos arquivos que o próprio aplicativo cria no perfil; não crie esses arquivos na instalação nem no Update. Preserve as demais inicializações automáticas.

## Versionamento público do Callas OS

**Regra do usuário, de 2026-12-27, que substitui a anterior:** o número que aparece para as pessoas anda a cada 50 entregas, e não pelo que mudou. Vale para toda entrega: visual, programa, correção, adição ou remoção, na Central ou no Callas OS.

- **Na tela, dois números:** `4.0`, `4.1` … `4.9`, `5.0`. Cada número reúne 50 entregas, e a seguinte avança um passo; depois de `.9` vem o próximo número inteiro.
- **Em `atualizador/VERSION`, três números:** `4.0.0`, `4.0.1`, `4.0.2`… O terceiro conta as entregas, de 0 a 49: sobe um em cada uma e volta a zero quando o passo muda (`4.0.49 → 4.1.0`). A Central compara os três para oferecer a atualização. Ele não aparece no botão, nos avisos, na tela inicial nem nos títulos do Histórico.
- **Não escolha o número.** Use o que `python3 programas-callas-os/instrucoes/proxima-versao.py` mostrar, com a `main` atualizada. Um recurso grande não adianta o passo; só um pedido explícito do usuário adianta.
- Uma entrega pode reunir vários commits e recebe um único número. Prefira juntar o que ficar pronto na mesma tarefa.
- Mudanças apenas em documentação ou organização de pastas não mudam a versão.
- O número nunca diminui: quem tem uma versão maior deixaria de receber atualizações.

### Codex opcional: distribuição e versão independentes

Por instrução permanente do usuário em 2026-11-17, melhorias exclusivas do
aplicativo Codex são publicadas diretamente na `main`, em `codex/`, sem gerar
instalador em Documentos. O cliente mantém seu versionamento próprio: alterações
exclusivas do Codex, de seu pacote e da referência/SHA-256 desse download na
Central não incrementam `atualizador/VERSION` nem a versão do sistema principal.
Esta regra é específica do aplicativo opcional; mudanças no restante do sistema
continuam seguindo o versionamento público acima. Preserve a instalação por
escolha na Central, o commit imutável e a conferência de integridade do pacote.
Para publicar: execute `python build_installer.py` em `codex/` (gera apenas
`codex.tar.gz` nesse diretório), valide fontes/pacote/testes, publique o pacote e
fixe o commit publicado e seu SHA-256 na Central. Confira o download público.
Não crie instaladores em Documentos, salvo novo pedido explícito do usuário.

### Antes de alterar

1. Consulte a branch `main` atualizada do repositório `Callas157/arch-install`.
2. Leia `programas-callas-os/atualizador/VERSION` nessa referência remota.
3. Use essa versão como referência, mesmo que outro agente tenha publicado alterações desde sua última participação.
4. Não use a versão lembrada de uma conversa antiga.

Se a memória indicar `4.0.2`, mas o repositório já estiver em `4.0.7`, a próxima entrega será `4.0.8`. Não volte para `4.0.3` nem tente compensar entregas anteriores.

### Antes de publicar

- Confira se a entrega já recebeu seu incremento, evitando aumentá-la duas vezes.
- Confira novamente a versão e o commit remotos. Se houver mudanças concorrentes, reconcilie-as antes de publicar; não sobrescreva trabalho de outro agente nem force a referência.
- Em entregas que alteram a versão pública, atualize `atualizador/VERSION` e a entrada correspondente de `atualizador/CHANGELOG.md`. Documentação ou organização isoladas mantêm a versão.
- Valide as alterações antes de publicar. Use o roteiro em `instrucoes/versionamento.md`.

### Integração com o sistema

- `atualizador/VERSION` é a fonte única da versão pública.
- Preserve a integração existente com instalador, Callas OS Update, NekoFetch, logs e backups. A identidade instalada é mantida por `callas-version`; não altere o `os-release` do Arch para exibir a versão do projeto.
- A identidade instalada só deve avançar após as etapas obrigatórias terminarem com sucesso. Preserve o estado incompleto ou de boot legado sem anunciar uma entrega concluída.
- Atualizações comuns do Arch, kernel ou aplicativos não aumentam a versão do projeto Callas OS.
- A revisão interna por data (`VERSAO`) e o identificador do commit são separados da versão pública; preserve suas funções existentes.

## Backup obrigatório do instalador antes de alterações

**Exceção explícita de 2026-11-24 — alterações visuais de baixo risco:** adicionar ou substituir fotos de perfil, wallpapers e ícones, ou ajustar exclusivamente sua cópia/seleção visual no instalador, não exige novo backup no Google Drive. Registre o commit de origem e valide a alteração. A exceção não se aplica a mudanças de particionamento, formatação, boot, kernel, drivers, dependências, contas/permissões ou lógica crítica de instalação; em entregas mistas ou de risco incerto, mantenha o backup obrigatório. Esta exceção prevalece sobre as regras gerais de backup abaixo, sem dispensar testes nem alterar a retenção de 10 backups.

Esta é uma autorização permanente do usuário para realizar o backup e a retenção abaixo como parte de cada atualização do instalador, sem pedir nova confirmação.

1. **Antes de editar ou implementar qualquer atualização em `instalar-arch.sh`**, consulte a `main` remota atualizada e fixe o commit de origem. Leia VERSION e baixe o instalador original desse mesmo commit, sem alterações locais.
2. Salve a cópia no Google Drive, dentro da pasta existente **CallasOS**, em uma pasta chamada **CallasOS X.Y.Z**, usando a versão anterior efetivamente lida em VERSION. Destino verificado: [CallasOS](https://drive.google.com/drive/folders/1gGvO2rTC4Y0iH1R5BosbWsJH8fwxaMgm), ID `1gGvO2rTC4Y0iH1R5BosbWsJH8fwxaMgm`. Já existe uma pasta `CallasOS 3.3.2`; confira seu conteúdo antes de reutilizá-la.
3. Preserve o arquivo como `instalar-arch.sh` e registre junto a versão, o commit, a data do backup e o SHA-256 do conteúdo. Confirme por leitura do Drive que o arquivo foi salvo integralmente e corresponde ao original do GitHub. A existência da pasta, sozinha, não comprova backup.
4. **Só depois de confirmar o backup, implemente a alteração no instalador e publique na main.** Se o Drive estiver indisponível, o envio falhar ou a integridade não puder ser confirmada, pare a alteração do instalador e informe o bloqueio. Não substitua o backup anterior pelo arquivo já atualizado.
5. Mantenha **no máximo 10 backups do instalador**, incluindo o novo. Após confirmar o novo backup, envie à lixeira somente os backups mais antigos que excederem esse limite; preserve o novo e todos os arquivos alheios a esses backups. Nunca apague primeiro o backup anterior para tentar enviar o próximo.
6. Não sobrescreva backups históricos. Se já houver cópia íntegra do mesmo instalador/commit, reutilize-a após conferir. Se a mesma versão tiver um instalador diferente, use uma pasta com sufixo de data/hora (`CallasOS X.Y.Z — AAAA-MM-DD HH-mm-ss`, horário de São Paulo); essa cópia também conta no limite de 10.
7. Antes de publicar, confira a main novamente. Se o instalador remoto tiver mudado, preserve também essa nova origem em backup verificado antes de reconciliar e publicar. Nunca sobrescreva trabalho concorrente.
8. Mudanças somente nas instruções/documentação, sem alteração do instalador, não exigem uma cópia idêntica adicional nem incremento de versão. Esses backups no Drive não substituem nem alteram a política de backups locais do sistema.

O procedimento completo está em [instrucoes/versionamento.md](instrucoes/versionamento.md).

## Kernel e NVIDIA nas operações da Central

- **Atualizar geral** preserva a NVIDIA instalada, com atualização coordenada da pilha Open DKMS quando o perfil EAC estiver instalado. Os seletores manuais permitem trocar de versão e voltar a versões anteriores. Habilite o diagnóstico antes e a validação de módulos, initramfs e GRUB depois nas transações gerenciadas pela Central. Se a tentativa falhar, preserve os logs e indique as opções de recuperação.
- **Aplicativos nativos**, AUR e **Callas OS Update** só podem alterar pacotes dentro do escopo escolhido. Use proteção temporária no Pacman para impedir que uma dependência inclua kernel, headers ou NVIDIA nessas operações. A proteção não deve afetar uma chamada independente ao Pacman.
- Desative os agendamentos de atualização antigos conforme o modo manual. A política de segurança de uma ação da Central não autoriza reinstalar, atualizar ou desfazer uma escolha do usuário em outro fluxo.
- Consulte [a política de kernel](instrucoes/atualizacao-kernel.md) e verifique testes, logs de compilação e boot antes de anunciar compatibilidade.
