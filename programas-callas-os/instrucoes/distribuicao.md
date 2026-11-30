# Distribuição do Callas OS

A base da migração é o commit `0ec8b2bddca9b11704bb96eee273f3f27f6826e7` (3.27.0). O instalador original está arquivado no Google Drive em CallasOS 3.27.0. SHA-256 `cda954a4f83c0f790b108cb1a1643943566249051e0199fe2acc1e68ecfbda78`.

O número 3.28.0 identifica o código em revisão. A publicação usa tags estáveis `vX.Y.Z` e pré-releases `vX.Y.Z-test.N` para snapshots de commits da main. O índice no GitHub mantém o histórico, incluindo candidatos mais antigos. O motor filtra pelo canal e verifica o manifesto assinado antes de usar um bundle. Nenhum dos canais substitui pacman, AUR, Flatpak ou a manutenção do Arch.

## Assinatura e CI

1. Em uma máquina do mantenedor, gere dois pares Ed25519. Use `openssl genpkey -algorithm Ed25519 -out release.pem` e `openssl pkey -in release.pem -pubout -out distribution.pub` com nomes diferentes para cada canal. Proteja os arquivos privados e distribua as chaves públicas por um caminho já confiável antes de usar o motor.
2. Configure o secret de repositório `CALLAS_TESTE_SIGNING_KEY` e a variável `CALLAS_TESTE_PUBLIC_KEY`. Restrinja a chave privada `CALLAS_OFICIAL_SIGNING_KEY` ao ambiente `callas-oficial` e configure `CALLAS_OFICIAL_PUBLIC_KEY` nesse ambiente. Proteja o ambiente para a main e exija revisão quando a configuração do repositório permitir.
3. Uma execução bem-sucedida do CI na main com a chave disponível publica uma pré-release Teste. Depois de configurar a assinatura, também é possível executar **Callas OS CI** manualmente na main. Registre em VM a tag, o SHA completo, o resultado de instalação e atualização e os testes de tema, monitores, login e rollback. Registre o teste em hardware quando aplicável.
4. Em um comentário do mantenedor registre `Aprovo oficialmente TAG SHA`, uma linha `SHA256: HASH_DO_BUNDLE` e uma linha `VM:` com as evidências. Acione **Aprovar e publicar Callas OS Oficial** com a tag, o SHA e o ID numérico do comentário. O workflow verifica o candidato com a chave Teste e assina o manifesto Oficial para o mesmo arquivo ZIP.
5. Verifique a tag estável e os assets na [página de releases](https://github.com/Callas157/arch-install/releases). Em uma rotação de chave, distribua primeiro a nova âncora por mecanismo administrativo confiável. Preserve a chave pública anterior em backup para verificar os snapshots que assinou, até preparar suporte a múltiplas chaves.

## Cliente e recuperação

O comando instalado é `/usr/local/libexec/callas-distribution`. As chaves públicas ficam em `/etc/callas-os/distribution.pub` para o Oficial e `/etc/callas-os/distribution-teste.pub` para o Teste. Instale a chave pública do canal de destino por uma origem confiável antes de trocar de canal. Depois da adesão, a Central e o NekoFetch leem a versão dos componentes ativos em `/var/lib/callas-os/distribution/state.json`. A versão registrada pelo instalador ou pelo atualizador legado fica em `/etc/callas-os/release.json`.

```bash
/usr/local/libexec/callas-distribution list teste
/usr/local/libexec/callas-distribution status
sudo /usr/local/libexec/callas-distribution recover
```

O motor atualiza a Central, seus utilitários de aparência, atualização e identidade e os recursos da Glass Collection. Ele guarda cópias dos arquivos alterados até consolidar a versão e restaura a cópia se a transação falhar. Após uma interrupção, o comando `recover` usa esse registro sem depender da rede. O rollback usa os arquivos do snapshot assinado anterior. Alterações locais em arquivos já gerenciados interrompem a operação e são preservadas. Configurações de sessão, pacotes do Arch, serviços do sistema e recursos de boot ficam fora dessa restauração.

`rollback TAG` exige um snapshot anterior do mesmo canal em cache. `resume` volta a oferecer a versão que ficou pausada após uma restauração. Se `recover` falhar, entre por TTY e preserve `/var/lib/callas-os/distribution/` para diagnóstico.

Para validar o bootstrap quando houver release e chave pública, copie o utilitário revisado e a âncora por canal confiável para a ISO. O comando `python3 distribution.py --key distribution.pub bootstrap TAG --canal teste --check-only` baixa, valida e extrai em diretório temporário. Em uma VM descartável, repita sem `--check-only` e confira canal, versão e disco. Após o instalador confirmar o commit no volume de destino, o bootstrap grava a chave pública, a versão inicial e o snapshot de recuperação. O parâmetro de canal é opcional para releases Oficiais.

A primeira adesão de uma instalação legada a um canal assinado exige confirmação na Central e verifica se há migração legada pendente ou se a versão selecionada é mais antiga. Depois, a opção **Callas OS Update** aponta ao canal instalado. A homologação em Arch e a primeira publicação Oficial precedem a ativação do bootstrap assinado no link público.

## Aparência

Na Central, abra **Aparência**. A configuração de aparência, o ajuste de painel e os wallpapers são independentes. O painel continua nativo e os widgets existentes são mantidos. A rotação roda no primeiro login KDE de cada boot e guarda sua preferência individual. Quando autorizada, altera apenas o wallpaper de desktop. O bloqueador KDE usa a interface nativa com o wallpaper escolhido.

O SDDM é compartilhado. Para validar o pacote Glass em VM, mantenha uma TTY disponível. Use `sudo /usr/local/libexec/callas-appearance sddm blue --activate --wallpaper` e valide no próximo login. Com o tema ativo, a opção **Aplicar também à tela de login** pede confirmação e senha administrativa. As caixas de aparência e wallpapers controlam o que será sincronizado. `sudo /usr/local/libexec/callas-appearance sddm blue --deactivate` restaura a seleção anterior. A rotação aplica a escolha da sessão KDE depois do login. O ajuste legado de monitor do SDDM espera o Breeze. Desative o tema piloto antes de reaplicar esse ajuste.

As paletas usam o Breeze como base visual. Transparência em conteúdo Qt, decoração personalizada do Dolphin, sincronização do SDDM, personalização da geometria do bloqueador e validação de fontes PF2 do GRUB continuam pendentes. Valide em Plasma 6 Wayland com dois monitores, preferências existentes e GPU NVIDIA antes de promover.

## Paridade da Central

| Função existente | Localização | Verificação |
| --- | --- | --- |
| Callas OS Update e Atualizar geral | Atualizações | `test_update_gui.py`, `test_update_gui_integration.py` |
| Aplicativos nativos, padrões, relógio e desinstalação | Programas | `test_app_catalog.py`, `test_defaults_gui.py`, `test_widget_gui.py`, `test_uninstall_gui.py` |
| Codex opcional | Programas | `test_codex_optional.py` |
| Limpeza, diagnóstico, reparos e logs | Manutenção e detalhes da operação | `test_maintenance.py`, `test_central_navigation.py` |
| Monitores, G920, GPU, kernel e armazenamento | Hardware | `test_monitores.py`, `test_g920.py`, `test_update_gui.py`, `test_kernel_policy.py`, `test_automount.py` |
| Aparência e rotação | Aparência | `test_appearance.py`, `test_central_glass.py` |
| Histórico, troca de canal e restauração de componentes | Atualizações → Canais e recuperação | `test_distribution.py` |
