# Plano de implementação do perfil CachyOS EAC no Callas OS

**Base revisada:** Callas OS 3.41.0, commit `f008e041eefa76b5f80687d67b256c9407c34b54`.

**Decisão proposta:** manter Arch como padrão da instalação e Arch LTS como recuperação. Adicionar **CachyOS EAC** como perfil opcional de boot. A Central pode oferecer um teste para o próximo boot e, após um boot confirmado, a escolha persistente como principal. Assim, a pessoa pode alternar sem reinstalar kernels a cada troca.

## 1. Confirmar o canal para a distribuição

- Confirmar com o CachyOS se o Callas OS pode oferecer esses pacotes e a configuração pela Central. As seções 4 a 7 da política distinguem os usuários finais de uma distribuição que entrega pacotes, ferramentas de habilitação ou instruções oficiais. Se a integração não for autorizada, o caminho de produto é consultar a Epic sobre uma cadeia assinada e reconhecida para o Callas OS ou uma origem autorizada de binários.
- Verificar no índice e nos metadados dos pacotes oficiais a variante EAC disponível para cada CPU, os requisitos de instruções e a impressão digital da CA. Verificar a assinatura dos pacotes e a assinatura EFI do kernel e do systemd-boot como controles distintos. Usar a mesma revisão do conjunto de pacotes em toda a preparação.
- Começar com uma instalação isolada, com UEFI, TPM 2.0 e IOMMU. A Epic confirmou testes com o CachyOS. A integração no Callas OS terá validação própria.

## 2. Preparar a cadeia de boot e recuperação

- Reutilizar as rotas atuais do Callas OS para Arch e Arch LTS. Criar uma entrada UEFI dedicada ao systemd-boot assinado pelo CachyOS e à sua entrada EAC, com caminhos que não colidam com GRUB, UKIs locais ou outros sistemas. O suporte documentado a GRUB pelo CachyOS é experimental.
- Preservar as assinaturas originais dos binários EAC e excluir esses arquivos de qualquer regra de assinatura local. Conferir certificado na base UEFI, Secure Boot, TPM 2.0, medição, IOMMU e os requisitos do kernel e dos módulos. O cadastro de confiança é explícito e aditivo quando o firmware permite. Conferir as chaves de recuperação de BitLocker ou LUKS vinculado ao TPM antes de alterações no firmware.
- Medir o espaço da ESP de instalações novas e antigas para os três kernels, initramfs e candidatos à atualização. Validar raiz, rede e armazenamento, incluindo ZFS e r8125 quando forem necessários. Começar com seleção de boot único. Gravar a preferência persistente só após confirmar um boot válido e oferecer retorno para Arch com LTS acessível.

## 3. Revisar a pilha gráfica

| Hardware | O que validar |
| --- | --- |
| AMD dedicada ou integrada | Driver do kernel compatível com a geração, firmware do Arch, Mesa, RADV e Vulkan de 32 bits quando necessário. |
| Intel integrada ou Arc | Driver do kernel `i915` ou `xe` conforme a geração, firmware do Arch, Mesa, ANV e Vulkan de 32 bits quando necessário. |
| NVIDIA Turing e posteriores | Módulo EAC pré-compilado `linux-cachyos-eac-nvidia-open`, versão exata de `nvidia-utils` e, quando necessário, bibliotecas de 32 bits correspondentes. Conferir a mesma pilha nos kernels do Arch e no LTS. |
| NVIDIA Maxwell, Pascal ou Volta | Módulo EAC `linux-cachyos-eac-nvidia-580xx` e a pilha correspondente. Habilitar o perfil somente após confirmar recuperação e compatibilidade com o Arch e o LTS. |
| Gráficos híbridos | Detectar todos os dispositivos PCI e testar o vídeo integrado e a GPU dedicada, incluindo offload e saídas de vídeo conectadas à dedicada. |

A pilha NVIDIA de espaço de usuário é compartilhada entre os boots do mesmo sistema. Se a versão exigida pelo EAC divergir da pilha instalada ou não funcionar em Arch e LTS, adiar a ativação e mostrar a incompatibilidade na Central. Caso exista uma combinação validada, a mudança de driver deve ser explícita e reversível. Os módulos DKMS atuais continuam servindo às entradas Arch conforme a política existente. A entrada EAC usa os módulos assinados fornecidos para seu próprio kernel.

## 4. Integrar na Central e no atualizador

- Em `callas-update-gui.py`, mostrar **Arch Linux** e **CachyOS EAC**, com kernel em uso, padrão do próximo boot, versão instalada, versão disponível e motivo de eventual bloqueio. Exibir **Arch LTS** como recuperação e manter a seleção de versões do Arch.
- Em `callas-kernel-policy.py` e `callas-kernel-check.sh`, acrescentar suporte por perfil à origem dos pacotes, à validação de módulos, à preparação dos artefatos e à recuperação da transação. Reutilizar os controles já existentes no fluxo Arch. Incorporar a verificação da entrada EAC ao diagnóstico de boot, mantendo os artefatos EAC fora da assinatura local.
- Resolver a versão estável mais recente no canal oficial no momento da instalação explícita ou de **Atualizar geral**. Se o conjunto kernel, bootloader e módulos não fechar com as dependências da máquina, mostrar a versão pendente e preservar o boot validado. A opção 5 distribui a Central e seus auxiliares. As instalações novas recebem a interface com Arch como padrão. Qualquer mudança direta no instalador exige o backup verificado previsto no projeto.

## 5. Critérios de entrega

- Testar atualização de 3.41.0 e revisões anteriores compatíveis, instalação limpa, primeira ativação, troca nos dois sentidos, falta de certificado, ESP cheia, interrupção da atualização, versão NVIDIA divergente, recuperação pelo LTS e Secure Boot ligado/desligado.
- Em VM com OVMF e TPM virtual, verificar a cadeia assinada e a medição, a escolha de boot único, a confirmação do boot e a volta para Arch. Em hardware, verificar firmware, rede, armazenamento, Wayland, Vulkan de 64 e 32 bits e os casos representativos de AMD, Intel, NVIDIA e GPU híbrida. Validar o diagnóstico oficial e o acesso ao jogo em hardware antes de anunciar compatibilidade.

## Fontes

- [Epic Games — requisitos do Easy Anti-Cheat Linux v2](https://onlineservices.epicgames.com/news/introducing-easy-anti-cheat-linux-v2)
- [Epic Games — Fortnite no Linux em beta](https://onlineservices.epicgames.com/news/eac-linux-v2-brings-fortnite-to-linux-in-beta)
- [CachyOS — configuração do Easy Anti-Cheat Linux v2](https://wiki.cachyos.org/pt/configuration/easy_anti_cheat/)
- [CachyOS — política do repositório](https://wiki.cachyos.org/policy/repository_policy/)
- [CachyOS — dependências dos módulos NVIDIA no pacote EAC](https://github.com/CachyOS/linux-cachyos/blob/master/linux-cachyos-eac/PKGBUILD)

## Implementação autorizada para a próxima revisão

1. Mostrar kernel em uso, Arch instalado, LTS de recuperação e estado de Secure Boot/TPM com uma consulta local. Renderizar as opções do Arch a partir de um cache de metadados de até 128 KiB. Consultar a rede em segundo plano quando o cache estiver ausente ou vencido. Preservar a lista visível e a escolha durante a consulta. Apagar o cache na Limpeza segura com a identidade do usuário.
2. Expor na aba a entrada CachyOS EAC já provisionada. Verificar a ESP e a cadeia assinada antes de agendar um boot único. Permitir promovê-la a principal após confirmar pelo kernel em execução, pela entrada UEFI e pelo diagnóstico EAC. Permitir voltar à entrada Arch conhecida. A distribuição automática de pacotes upstream depende da autorização descrita acima.
3. Com a mídia já inicializada em UEFI, detectar TPM e Secure Boot antes de qualquer operação no disco. Se a validação estiver ativa, exigir a chave de assinatura local já confiada pelo firmware e validar o par antes da formatação. Assinar Linux e Linux LTS para o novo sistema. Conservar o caminho GRUB da instalação padrão com Secure Boot desligado.
4. Verificar o cache e a seleção na suíte offline. Testar a instalação assistida e os boots em OVMF com TPM virtual nos cenários disponíveis. Registrar os limites de hardware e da mídia original do Arch.

## Continuação após a revisão do seletor

- Oferecer o CachyOS padrão e perguntar antes da instalação se a pessoa quer incluir os componentes do EAC. A recusa instala apenas o kernel padrão. O botão de componentes EAC permanece disponível para uma decisão posterior.
- Resolver e instalar os pacotes pelo Pacman a partir dos repositórios já configurados e confiáveis da máquina. A transação do seletor tem escopo explícito e proteção contra remoções ou mudanças nos kernels e drivers de recuperação. A opção 5 distribui os auxiliares verificados e o instalador limpo já consome essa mesma preparação.
- Preparar uma UKI para o CachyOS padrão. Para o EAC, manter o kernel original assinado e usar o systemd-boot assinado pelo fornecedor com entrada dedicada. Validar hardware, certificado e assinaturas antes de selecionar o próximo boot. Deixar a promoção ao padrão para depois de um teste efetivo da entrada. Se faltar o cadastro da CA, manter os componentes instalados para concluir o boot mais tarde.
- Cobrir as três respostas do diálogo, a instalação posterior, conflitos de pacote, falhas na assinatura ou prontidão do firmware e preservação da ordem de recuperação.
