# Secure Boot e TPM 2.0 no Callas OS

A instalação limpa e a opção **Callas OS Update** instalam o diagnóstico e a manutenção das imagens assinadas. O diagnóstico lê o firmware em cada boot. O TPM 2.0 aparece como ativo assim que o firmware expõe o dispositivo ao Linux. Nenhuma configuração de criptografia ou limpeza do TPM é necessária.

## Instalação com Secure Boot já ativo

O instalador consulta Secure Boot e TPM 2.0 antes de gravar os discos. O caminho assinado requer que a mídia já tenha iniciado com Secure Boot ativo, que as variáveis UEFI possam ser gravadas e que um administrador disponibilize o certificado e a chave privada em `/var/lib/sbctl/keys/db/db.pem` e `/var/lib/sbctl/keys/db/db.key` no ambiente de instalação. A chave privada deve pertencer ao root e ter modo 0600. O certificado precisa constar na base `db` do firmware. Se a verificação falhar, a instalação para antes de formatar.

Quando a checagem passa, o instalador cria e registra as duas UKIs Arch assinadas na nova ESP e prioriza a principal. A entrada Arch LTS fica disponível na UEFI para recuperação. Se a NVRAM for apagada, use a opção de inicializar por arquivo EFI para abrir `EFI/CallasOS-UKI/linux-lts.efi` na ESP ou recupere as entradas por uma mídia UEFI confiável. Em uma inicialização normal com Secure Boot desativado, vale a preparação descrita abaixo.

## Preparação inicial

A preparação distribui duas imagens de kernel UEFI (UKIs), uma para o Linux principal e outra para o LTS. Cada imagem contém o kernel, os initramfs e a linha de comando usados pelo GRUB. O firmware verifica a assinatura de toda a imagem e o stub do systemd mede a imagem no TPM, quando disponível. O procedimento cobre instalações Callas OS x86-64 com a ESP GPT montada em `/boot` e entradas reconhecidas do GRUB. Layouts personalizados, como uma ESP em `/boot/efi`, precisam de configuração própria.

1. Inicie o Callas OS com o GRUB atual enquanto Secure Boot estiver desativado. A imagem de instalação oficial do Arch também requer Secure Boot desativado para iniciar.
2. Instale as ferramentas com `sudo pacman -S --needed sbctl sbsigntools systemd-ukify efibootmgr`. Execute `sudo /usr/local/libexec/callas-secure-boot --prepare`. A preparação usa o certificado local do `sbctl` e cria as chaves quando elas ainda não existem e Secure Boot está desativado. Se a versão instalada do systemd não corresponder à requerida pelo pacote, use **Atualizar geral** separadamente antes de repetir.
3. Cadastre o certificado público da máquina na base `db` do firmware. Nos firmwares com importação em DER, gere o arquivo com `sudo openssl x509 -in /var/lib/sbctl/keys/db/db.pem -outform DER -out /root/callas-db.cer`. Use a opção de adicionar um certificado à base `db` quando ela existir, preservando as chaves do fabricante e de outros sistemas. Em outras placas, siga o procedimento de cadastro do fabricante e o guia do sbctl. A opção de apagar as chaves do firmware afeta Windows, dispositivos e recuperação. Guarde as chaves existentes e os meios de recuperação antes de escolher qualquer procedimento de substituição. O arquivo `db.key` é privado e fica no sistema.
4. Habilite Secure Boot e **TPM 2.0**, **AMD fTPM** ou **Intel PTT** no firmware. Teste **Callas OS Secure Boot** e **Callas OS Secure Boot LTS** pelo menu de boot. O preparador acrescenta as duas entradas ao final da ordem atual. Muitos firmwares tentam a entrada seguinte se o GRUB sem assinatura for recusado. Para garantir que a entrada assinada seja escolhida antes de outro sistema ou do GRUB, ajuste a prioridade na UEFI depois de testar. Enquanto Secure Boot estiver desativado, o GRUB com seu menu continua disponível.

Confirme o estado atual com `sudo /usr/local/libexec/callas-secure-boot`. Para verificar o boot medido, consulte `bootctl status`. Para consultar o diagnóstico deste boot, use `journalctl -b -u callas-secure-boot.service`.

## Atualizações e recuperação

Após a preparação, o pós-hook do mkinitcpio atualiza a imagem assinada correspondente ao initramfs padrão gerado. Isso também vale enquanto Secure Boot ou TPM estiverem desativados. Assim, ativar o firmware mais tarde não depende de uma atualização naquele boot. O hook usa o certificado local e verifica a assinatura antes de substituir a imagem. Se a geração falhar, verifique a montagem da ESP, o espaço livre e a disponibilidade da chave. Corrija a causa e reaplique `--prepare` antes de reiniciar. Uma imagem antiga do kernel principal pode perder acesso aos módulos após uma atualização de pacotes, portanto teste a entrada LTS de recuperação também.

Se a UEFI bloquear todas as entradas, desative temporariamente Secure Boot no firmware e use o GRUB existente. Em seguida confirme a base `db`, a ordem UEFI e a preparação das duas imagens. Mudanças de certificados podem exigir a chave de recuperação de outro sistema que use BitLocker.

O suporte aqui cobre a cadeia UEFI, os kernels Arch do Callas OS e o acesso ao TPM 2.0. Easy Anti-Cheat Linux v2 aplica critérios próprios para o certificado de assinatura, o kernel e seus módulos. O CachyOS fornece pacotes específicos para esses critérios.

- [ArchWiki — Secure Boot](https://wiki.archlinux.org/title/Unified_Extensible_Firmware_Interface/Secure_Boot)
- [Arch Linux — sbctl](https://archlinux.org/packages/extra/x86_64/sbctl/)
- [Arch Linux — systemd-ukify](https://archlinux.org/packages/core/x86_64/systemd-ukify/)
- [Arch Linux — tpm2-tools](https://archlinux.org/packages/extra/x86_64/tpm2-tools/)
- [CachyOS — Easy Anti-Cheat Linux v2](https://wiki.cachyos.org/pt/configuration/easy_anti_cheat/)


## Perfil CachyOS EAC já provisionado

A aba **Kernel Linux** reconhece o perfil EAC quando o administrador já tem os pacotes oficiais, o diagnóstico upstream e a entrada UEFI dedicada configurados nesta máquina. Com Secure Boot e TPM ativos, **Testar no próximo boot** confere o diagnóstico antes de selecionar a entrada. Após iniciar pelo kernel EAC e passar nas verificações, **Usar CachyOS como principal** ajusta a ordem UEFI. **Usar Arch como principal** restaura a prioridade do Arch. O LTS continua disponível como recuperação.

O Callas OS aguarda um canal autorizado para distribuir os pacotes do CachyOS. A assinatura original do kernel e do bootloader EAC fica sob responsabilidade daquele canal. A opção **Limpeza segura** remove apenas o arquivo de metadados da lista de versões armazenado pela aba, que ocupará no máximo 128 KiB. Os pacotes de kernel continuam sujeitos às regras normais da limpeza do Pacman.
