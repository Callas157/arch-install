# Secure Boot e TPM 2.0 no Callas OS

A instalação limpa e a opção **Callas OS Update** instalam o diagnóstico e a manutenção das imagens assinadas. O diagnóstico lê o firmware em cada boot. O TPM 2.0 aparece como ativo assim que o firmware expõe o dispositivo ao Linux. Nenhuma configuração de criptografia ou limpeza do TPM é necessária.

## Instalação com Secure Boot já ativo

O instalador consulta Secure Boot e TPM 2.0 antes de gravar os discos. O Secure Boot ativo seleciona `sbsigntools` e `systemd-ukify`. Um TPM 2.0 detectado seleciona `tpm2-tools` independentemente do estado do Secure Boot. A resolução e a instalação dessas dependências são automáticas. O caminho assinado requer que a mídia já tenha iniciado com Secure Boot ativo, que as variáveis UEFI possam ser gravadas e que um administrador disponibilize o certificado e a chave privada em `/var/lib/sbctl/keys/db/db.pem` e `/var/lib/sbctl/keys/db/db.key` no ambiente de instalação. A chave privada deve pertencer ao root e ter modo 0600. O certificado precisa constar na base `db` do firmware. Se a verificação falhar, a instalação para antes de formatar.

Quando a checagem passa, o instalador cria e registra as duas UKIs Arch assinadas na nova ESP e prioriza a principal. A entrada Arch LTS fica disponível na UEFI para recuperação. Em instalações limpas assinadas a UKI LTS também fica no caminho de recuperação `EFI/BOOT/BOOTX64.EFI` e acompanha atualizações do LTS. Se a NVRAM for apagada, selecione o disco na UEFI ou inicialize pelo arquivo `EFI/CallasOS-UKI/linux-lts.efi`. Em uma inicialização normal com Secure Boot desativado, vale a preparação descrita abaixo.

O instalador resolve as dependências essenciais e baixa os pacotes do Arch para um cache temporário da ISO antes de formatar. Esse cache fica na memória. Quando a memória é insuficiente, como em VMs pequenas, o instalador confere a lista e as versões antes de formatar e baixa a base no disco escolhido. Um disco pequeno demais é recusado antes da formatação. Depois de instalar a base, o instalador prepara o boot e só então instala os aplicativos dos repositórios do Arch, do AUR e do Flathub que ficaram para essa etapa. Falhas nesses aplicativos aparecem em `/var/log/callas-instalacao-avisos.log` e podem ser tratadas pelo catálogo da Central.

Para validar uma mudança de firmware, faça a instalação limpa em VM e teste o primeiro boot pelo disco virtual com Secure Boot e TPM 2.0 ativos. Confira também a entrada de recuperação Arch LTS e o log dos aplicativos antes de testar a máquina principal.

A UEFI valida a mídia antes de executar o instalador. Para manter Secure Boot ativo desde o início, use uma mídia Arch assinada e uma chave de assinatura correspondente a um certificado já confiado pela UEFI. A ISO oficial, sem essa preparação, é recusada antes de chegar ao script. [ArchWiki — mídia de instalação com Secure Boot](https://wiki.archlinux.org/title/Unified_Extensible_Firmware_Interface/Secure_Boot#Booting_an_installation_medium)

## Adicionar Secure Boot a uma instalação existente

A preparação distribui duas imagens de kernel UEFI (UKIs), uma para o Linux principal e outra para o LTS. Cada imagem contém o kernel, os initramfs e a linha de comando usados pelo GRUB. O firmware verifica a assinatura de toda a imagem e o stub do systemd mede a imagem no TPM, quando disponível. O procedimento cobre instalações Callas OS x86-64 com a ESP GPT montada em `/boot` e entradas reconhecidas do GRUB. Layouts personalizados, como uma ESP em `/boot/efi`, precisam de configuração própria.

1. Inicie o Callas OS instalado com o GRUB atual enquanto Secure Boot estiver desativado.
2. Instale as ferramentas com `sudo pacman -S --needed sbctl sbsigntools systemd-ukify efibootmgr`. Na Central, abra **Kernel Linux → Preparar Secure Boot**. O equivalente no terminal é `sudo /usr/local/libexec/callas-secure-boot --prepare`. A preparação usa o certificado local e cria as chaves quando ainda não existem e Secure Boot está desativado. Se o systemd instalado for incompatível com o pacote, use **Atualizar geral** antes de repetir.
3. Cadastre na base `db` da UEFI o certificado público `EFI/CallasOS-UKI/callas-db.cer`, que o preparador gravou na partição EFI em formato DER. Preserve os certificados que já estão no firmware. A chave privada `db.key` fica no sistema.
4. Habilite Secure Boot e **TPM 2.0**, **AMD fTPM** ou **Intel PTT** no firmware. Teste **Callas OS Secure Boot** e **Callas OS Secure Boot LTS** pelo menu de boot. O preparador acrescenta as duas entradas ao final da ordem atual. Muitos firmwares tentam a entrada seguinte se o GRUB sem assinatura for recusado. Para garantir que a entrada assinada seja escolhida antes de outro sistema ou do GRUB, ajuste a prioridade na UEFI depois de testar. Enquanto Secure Boot estiver desativado, o GRUB com seu menu continua disponível.

Confirme o estado atual com `sudo /usr/local/libexec/callas-secure-boot`. Para verificar o boot medido, consulte `bootctl status`. Para consultar o diagnóstico deste boot, use `journalctl -b -u callas-secure-boot.service`.

## Preparar para Fortnite

**Kernel Linux → Preparar para Fortnite** reúne as etapas do perfil EAC. A Central instala os pacotes, prepara as entradas assinadas do Arch como primeiras da ordem UEFI, habilita o serviço temporário `callas-eac-setup.service` e pede o próximo reinício na BIOS. O usuário ativa TPM 2.0 e IOMMU, limpa as chaves do Secure Boot, deixa o Secure Boot ativado e salva.

No boot seguinte, com o firmware em modo de configuração, o serviço cadastra as chaves locais, as da Microsoft e a CA CachyOS EAC com o `sbctl`, sem `--firmware-builtin`, que pode impedir o boot em placas ASUS e Gigabyte. Depois reinicia, seleciona a entrada EAC, valida o boot e a torna principal. O serviço se remove ao concluir ou falhar. Se faltar um passo na BIOS, ele aguarda e a Central mostra qual é.

Teste de 2026-12-24 em VM (QEMU, OVMF com Secure Boot, TPM 2.0 virtual, sem NVIDIA, pacotes reais do Arch e do CachyOS 7.3.9): o fluxo partiu do GRUB com Secure Boot desligado e chegou ao kernel EAC como principal, com a CA do CachyOS registrada no TPM. Também passaram a volta ao Arch, a IOMMU desligada e a KEK de outro dono. A sessão KDE, o firmware de placas reais, a NVIDIA e o Fortnite não foram cobertos.

Em placas ASUS, a Central mostra os nomes do firmware: **Boot → Secure Boot → OS Type → Windows UEFI Mode** ativa o Secure Boot, e **Boot → Secure Boot → Key Management → Clear Secure Boot Keys** limpa as chaves. Se a opção **Secure Boot Mode** aparecer, mude-a antes para **Custom**. Algumas placas, como a TUF Gaming B550M-Plus, não têm essa opção, e o passo não se aplica. As chaves padrão não devem ser reinstaladas, porque isso remove a CA do CachyOS.

Com o kernel do Fortnite como principal, o computador inicia pelo systemd-boot assinado pelo CachyOS, porque a passagem pelo GRUB não é aceita pelo EAC. O menu aparece por 5 segundos com **CachyOS (EAC)** selecionado e oferece **Arch Linux LTS** e **Arch Linux** para emergência. As duas entradas abrem as imagens assinadas em `EFI/CallasOS-UKI`. A entrada automática **EFI Default Loader** é ocultada, porque aponta para o GRUB sem assinatura, que o Secure Boot recusa. As entradas **Callas OS Secure Boot** e **Callas OS Secure Boot LTS** continuam no menu da placa-mãe.

Se o certificado local estiver na base `db`, mas a KEK do firmware for de outro dono, o acréscimo da CA é recusado e a Central pede a limpeza das chaves. A IOMMU é conferida pelas tabelas ACPI antes do primeiro boot EAC.

A tela azul do MokManager, usada pelo Bazzite, não se aplica: o carregador e o kernel EAC do CachyOS são verificados pela base `db`, e o EAC exige que toda MOK cadastrada seja de um fornecedor reconhecido.

- [CachyOS — Easy Anti-Cheat](https://wiki.cachyos.org/configuration/easy_anti_cheat/)
- [ASUS — ativar ou desativar o Secure Boot](https://www.asus.com/support/faq/1050047/)

## VirtualBox com o Callas OS já instalado

Se a tela mostrar `Access Denied` ao carregar `EFI/CallasOS/grubx64.efi`, desligue a VM, desmarque **Secure Boot** e mantenha **EFI** habilitado. Isso permite voltar pelo GRUB e preparar as duas entradas assinadas sem formatar nem reinstalar o disco virtual.

1. Dentro do Callas OS, instale as ferramentas e execute **Kernel Linux → Preparar Secure Boot**. Anote o **Signature GUID** exibido nos detalhes se o certificado ainda precisar de cadastro.
2. Abra o menu da UEFI da VM com **Esc** durante a inicialização. Em versões do VirtualBox que oferecem o menu de cadastro, abra **Device Manager → Secure Boot Configuration**, selecione **Custom Mode** e abra **Custom Secure Boot Options → DB Options → Enroll Signature**. Escolha **Enroll Signature Using File** e abra `EFI/CallasOS-UKI/callas-db.cer` na partição EFI. Preencha **Signature GUID** se solicitado e confirme em **Commit Changes and Exit**. Use a opção de acrescentar o certificado à base `db`, preservando PK, KEK e os certificados existentes.
3. Com o certificado cadastrado, habilite Secure Boot para a VM e escolha **Callas OS Secure Boot** no **Boot Manager**. Teste também **Callas OS Secure Boot LTS**. Depois de entrar no sistema, confirme `Secure Boot: ativo` e `Certificado local na base db: sim` com `sudo /usr/local/libexec/callas-secure-boot`. Para priorizar a entrada assinada do Arch após o teste, execute `sudo /usr/local/libexec/callas-secure-boot --boot-profile arch`.

O cadastro precisa ser feito na base `db` do firmware da VM. O comando `VBoxManage modifynvram … enrollmok` escreve em `MokList`, que serve para carregadores com shim. As entradas Callas OS Secure Boot são iniciadas diretamente pela UEFI.

- [Manual do VirtualBox](https://docs.oracle.com/en/virtualization/virtualbox/7.2/user/vboxmanage.html#vboxmanage-modifynvram)
- [Menu Secure Boot da UEFI do VirtualBox](https://github.com/mirror/vbox/blob/master/src/VBox/Devices/EFI/Firmware/SecurityPkg/VariableAuthenticated/SecureBootConfigDxe/SecureBootConfig.vfr)

## Atualizações e recuperação

Após a preparação, o pós-hook do mkinitcpio atualiza a imagem assinada correspondente ao initramfs padrão gerado. Isso também vale enquanto Secure Boot ou TPM estiverem desativados. Assim, ativar o firmware mais tarde não depende de uma atualização naquele boot. O hook usa o certificado local e verifica a assinatura antes de substituir a imagem. Se a geração falhar, verifique a montagem da ESP, o espaço livre e a disponibilidade da chave. Corrija a causa e reaplique `--prepare` antes de reiniciar. Uma imagem antiga do kernel principal pode perder acesso aos módulos após uma atualização de pacotes, portanto teste a entrada LTS de recuperação também.

Se a UEFI perder a ordem ou bloquear todas as entradas, use a inicialização por arquivo EFI para abrir a UKI LTS. Nas instalações feitas com Secure Boot desativado, o GRUB também permanece disponível enquanto o firmware aceitar seu executável. Em seguida confirme a base `db`, a ordem UEFI e a preparação das duas imagens. Mudanças de certificados podem exigir a chave de recuperação de outro sistema que use BitLocker.

O suporte aqui cobre a cadeia UEFI, os kernels Arch do Callas OS e o acesso ao TPM 2.0. Easy Anti-Cheat Linux v2 aplica critérios próprios para o certificado de assinatura, o kernel e seus módulos. O CachyOS fornece pacotes específicos para esses critérios.

- [ArchWiki — Secure Boot](https://wiki.archlinux.org/title/Unified_Extensible_Firmware_Interface/Secure_Boot)
- [Arch Linux — sbctl](https://archlinux.org/packages/extra/x86_64/sbctl/)
- [Arch Linux — systemd-ukify](https://archlinux.org/packages/core/x86_64/systemd-ukify/)
- [Arch Linux — tpm2-tools](https://archlinux.org/packages/extra/x86_64/tpm2-tools/)
- [CachyOS — Easy Anti-Cheat Linux v2](https://wiki.cachyos.org/pt/configuration/easy_anti_cheat/)


## CachyOS e componentes do Easy Anti-Cheat

Em **Kernel e Driver de vídeo → Kernel Linux**, o quadro do CachyOS tem um botão só, **Preparar para Fortnite**, que instala o kernel com os componentes do EAC (pedido do usuário em 2026-12-28). O Arch e o Arch LTS ficam disponíveis para voltar.

O Pacman usa as origens de pacotes já configuradas pelo administrador. Se elas não oferecerem os pacotes assinados, a Central mostra quais faltam. A instalação dos componentes inclui o kernel `linux-cachyos-eac`, o systemd-boot assinado pelo CachyOS, a CA pública e os módulos exigidos pela configuração detectada. No perfil padrão, o Pacman pode instalar a versão de pahole exigida pelos headers. No perfil EAC com NVIDIA Open, o pacote `nvidia-open-dkms` não aceita outro fornecedor de módulos NVIDIA. A Central o troca por `nvidia-open` e `nvidia-open-lts`, os módulos prontos do Arch, na mesma transação que instala o módulo EAC assinado pelo CachyOS. Antes de instalar, confere se cada módulo corresponde à versão exata do kernel. Se ainda faltarem dependências compatíveis, a Central informa o motivo e interrompe a transação. O instalador e a opção 5 entregam a mesma interface e seus auxiliares.

Depois da instalação, a Central prepara a entrada EAC preservando as assinaturas originais. Para iniciar por ela, a CA pública do CachyOS deve estar cadastrada na base `db` da UEFI, com CPU compatível, Secure Boot, TPM 2.0 e IOMMU habilitados. Se faltar a etapa de firmware, os componentes permanecem instalados e a Central mantém a seleção de boot atual. A opção de tornar o EAC principal usa os controles de integridade e a medição do boot atual. A aceitação para partidas depende também da verificação do Easy Anti-Cheat.

Com o perfil padrão ou EAC instalado, use **Atualizar geral** para atualizar o sistema e esses kernels na mesma operação. Se você escolheu um deles como principal, a Central conserva a ordem UEFI. Com EAC e NVIDIA, a mesma atualização mantém os módulos prontos e os kernels na versão compatível, e a troca manual de driver e de kernel fica indisponível. Se o driver novo sair primeiro em um dos repositórios, os kernels e módulos que ainda não combinam aguardam na versão atual e o restante do sistema é atualizado. Os kernels Arch e Arch LTS continuam sendo as opções de recuperação.

A opção **Limpeza segura** remove apenas o arquivo de metadados da lista de versões armazenado pela aba, que ocupará no máximo 128 KiB. Os pacotes de kernel continuam sujeitos às regras normais da limpeza do Pacman.
