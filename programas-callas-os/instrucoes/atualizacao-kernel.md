# Seleção e atualizações de kernel e NVIDIA

Leia junto com [AGENTS.md](../AGENTS.md) e [versionamento.md](versionamento.md).

## Instalação limpa

O instalador busca `linux`, `linux-headers`, `linux-lts` e `linux-lts-headers` nos repositórios atuais do Arch. Confere os pares e instala os pacotes com a política de assinaturas do Arch. O kernel principal aparece primeiro no GRUB e inicia após cinco segundos. O LTS fica em segundo. Em GPUs compatíveis, a escolha inicial do Callas OS é a versão mais recente do NVIDIA Open DKMS nos mesmos repositórios. AMD e Intel usam o Mesa atual. A validação verifica os módulos nos dois kernels e os arquivos de boot.

## Escolha no sistema instalado

- **Kernel Linux** mostra o kernel em uso, os pacotes instalados e as versões disponíveis. A seleção instala ou reverte `linux` e `linux-headers` em conjunto, enquanto o LTS fica disponível no GRUB. Pode digitar a versão de pacote completa se precisar, por exemplo `7.3.6.arch1-2`.
- **Driver NVIDIA** oferece versões do Arquivo do Arch para a pilha oficial Open DKMS, incluindo anteriores. A seleção verifica as assinaturas, a GPU e os módulos. **Reparar versão instalada** recompila a pilha selecionada no próprio sistema quando necessário. Os registros do Callas OS acompanham o estado efetivo dos pacotes após validação.
- **CachyOS** pode ser instalado com ou sem Easy Anti-Cheat. No primeiro uso, a Central importa a chave oficial pela impressão digital completa, testa o repositório `[cachyos]` e só então o acrescenta ao fim do `pacman.conf`. O repositório fica sem `Upgrade` no campo `Usage`, portanto não substitui pacotes do Arch ou do AUR numa atualização comum. Os kernels CachyOS são atualizados por **Atualizar geral**. O pacote de boot do EAC exige a mesma versão do systemd do Arch. Se o CachyOS ainda não tiver acompanhado uma versão nova, a instalação para antes de alterar pacotes e pode ser repetida depois.
- **Atualizar geral** instala as atualizações dos kernels Arch e CachyOS instalados e mantém a entrada UEFI escolhida. Com o perfil EAC, verifica a pilha NVIDIA Open DKMS e a atualiza junto do módulo EAC se a combinação exigir. Para os demais perfis, preserva a NVIDIA escolhida. A Central mostra o motivo da interrupção se os repositórios ainda estiverem oferecendo versões incompatíveis. Escolher outra versão no painel ou administrar o sistema diretamente segue disponível.
- **Aplicativos nativos** e **Callas OS Update** ficam no escopo de aplicativos e configurações. Se uma dependência exigir alterar kernel, headers ou NVIDIA, a Central adia essa operação e informa o motivo. A opção 5 mantém as atualizações manuais e conserva o boot quando uma migração depende de um ajuste do usuário.

## Administração direta

O Callas OS deixa o Pacman usar a configuração e os hooks do Arch e do próprio usuário. A migração retira os hooks globais de kernel e NVIDIA distribuídos pelo Callas OS. As verificações de escopo e compatibilidade são aplicadas somente aos comandos iniciados pela Central. Pacotes, kernels personalizados, drivers e personalizações do Callas podem ser modificados ou removidos por um administrador. O suporte e os testes da Central cobrem as pilhas que ela conhece.

## Verificação e recuperação

A Central confere dependências, pacotes e assinaturas e, nas trocas compatíveis, testa o DKMS num diretório temporário antes de aplicar. Depois, verifica módulos, initramfs e GRUB. Os seletores preparam os pacotes anteriores para tentar restaurá-los se a validação pós-transação falhar. Use a entrada LTS quando estiver operacional e consulte os detalhes ou a mídia de recuperação se o boot precisar de reparo. Uma compilação bem-sucedida confirma a construção dos módulos, enquanto Wayland e jogos exigem teste na GPU.

Ao revisar uma mudança, confira os comandos reais do Pacman, a instalação limpa, as migrações históricas e as permissões dos auxiliares. O teste opcional `test_pacman_transaction.py`, com `CALLAS_TEST_PACMAN`, executa transações reais do libalpm num banco privado com pacotes de teste.
