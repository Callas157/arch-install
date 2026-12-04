# Plano de implementação de Secure Boot e TPM 2.0

> **Execução:** aplicar e verificar os passos na ordem abaixo.

**Objetivo:** disponibilizar diagnóstico automático e uma rota de inicialização assinada para os kernels padrão e LTS do Callas OS.

**Arquitetura:** duas imagens de kernel UEFI (UKIs) assinadas com a chave local. Cada imagem contém os argumentos de inicialização e os initramfs da entrada correspondente. A ESP e as entradas do GRUB existentes são validadas antes de preparar a rota assinada. A preparação é acionada uma vez pelo administrador. Ela acrescenta entradas ao fim da ordem UEFI. O diagnóstico lê o estado efetivo do firmware e do TPM a cada boot. A manutenção usa o pós-hook do mkinitcpio após a preparação.

**Ferramentas:** systemd-ukify, sbctl, sbsigntools, efibootmgr, mkinitcpio e Python.

- [x] Cobrir os estados de firmware/TPM, as restrições de layout e a preservação das imagens anteriores em caso de falha.
- [x] Implementar a preparação, assinatura, verificação, registro UEFI idempotente e atualização das imagens após mkinitcpio.
- [x] Integrar o diagnóstico e o pós-hook à preparação compartilhada pelo instalador e pela opção 5 do Update. Incluir os novos arquivos na preparação verificada.
- [x] Documentar o cadastro local de confiança, a recuperação, o diagnóstico e os limites de compatibilidade.
- [x] Executar a suíte offline e testar o boot assinado em OVMF. Conferir a referência remota e publicar após a validação.

## Verificação

Em QEMU com OVMF e swtpm, os kernels Arch principal e LTS chegaram ao initramfs com Secure Boot em modo de usuário e TPM 2.0. O stub registrou a medição da UKI no TPM. Uma imagem sem assinatura foi recusada. Em outro boot, o OVMF pulou a primeira entrada recusada e iniciou pela entrada assinada seguinte. Os testes offline verificam o empacotamento compartilhado, a chamada feita pelo mkinitcpio e a preservação das imagens diante de uma falha de assinatura.

A suíte completa reproduziu uma falha preexistente de rearranjo dos cartões da Central também na revisão-base, que passa quando executada isoladamente. A validação em VM usa um initramfs de diagnóstico e cobre a cadeia UEFI, sem exercitar a instalação completa ou o firmware de uma placa física.
