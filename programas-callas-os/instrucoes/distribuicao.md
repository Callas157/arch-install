# Distribuição do Callas OS

A base da migração é o commit `0ec8b2bddca9b11704bb96eee273f3f27f6826e7` (3.27.0). O instalador original está arquivado no Google Drive em CallasOS 3.27.0. SHA-256 `cda954a4f83c0f790b108cb1a1643943566249051e0199fe2acc1e68ecfbda78`.

O número 3.28.0 identifica o código em revisão. A publicação usa tags estáveis `vX.Y.Z` e pré-releases `vX.Y.Z-test.N` para snapshots de commits da main. O índice no GitHub mantém o histórico, incluindo candidatos mais antigos. O motor filtra pelo canal e verifica o manifesto assinado antes de usar um bundle. Nenhum dos canais substitui pacman, AUR, Flatpak ou a manutenção do Arch.

## Assinatura e CI

1. Em uma máquina do mantenedor, gere um par Ed25519 com `openssl genpkey -algorithm Ed25519 -out release.pem` e extraia a parte pública com `openssl pkey -in release.pem -pubout -out distribution.pub`. Proteja o arquivo privado e distribua a chave pública por um caminho já confiável antes de usar o motor.
2. Configure o secret `CALLAS_RELEASE_SIGNING_KEY` com o PEM privado e a variável `CALLAS_RELEASE_PUBLIC_KEY` com o PEM público. Proteja o ambiente `callas-oficial` para a main e exija revisão quando a configuração do repositório permitir.
3. Uma execução bem-sucedida do CI na main com a chave disponível publica uma pré-release Teste. Registre em VM a tag, o SHA completo, o resultado de instalação e atualização e os testes de tema, monitores, login e rollback. Registre o teste em hardware quando aplicável.
4. Em um comentário do mantenedor registre `Aprovo oficialmente TAG SHA` e uma linha `VM:` com as evidências. Acione **Aprovar e publicar Callas OS Oficial** com a tag, o SHA e o ID numérico do comentário. O workflow compara as referências, confere assinatura e hash e promove o mesmo arquivo ZIP.
5. Verifique a tag estável e os assets na [página de releases](https://github.com/Callas157/arch-install/releases). Em uma rotação de chave, distribua primeiro a nova âncora por mecanismo administrativo confiável. Preserve a chave pública anterior em backup para verificar os snapshots que assinou, até preparar suporte a múltiplas chaves.

## Cliente e recuperação

O comando instalado é `/usr/local/libexec/callas-distribution`. Ele usa a chave pública em `/etc/callas-os/distribution.pub`. A Central mostra a versão do sistema legado e, quando existir, o snapshot ativo. O estado do snapshot não substitui a identidade em `/etc/callas-os/release.json`.

```bash
/usr/local/libexec/callas-distribution list teste
/usr/local/libexec/callas-distribution status
sudo /usr/local/libexec/callas-distribution recover
```

`rollback TAG` exige um snapshot do mesmo canal em cache. O motor verifica os arquivos e pausa a tag substituída. `resume` libera a tag para uma nova instalação. Se `recover` falhar, entre por TTY e preserve `/var/lib/callas-os/distribution/` para diagnóstico. O rollback abrange o snapshot do Callas OS. A ponte para migrar configurações de máquina legadas e ativar o motor no fluxo principal depende dos testes em Arch e da primeira release Oficial.

Para validar o bootstrap quando houver release e chave pública, copie o utilitário revisado e a âncora por canal confiável para a ISO. O comando `python3 distribution.py --key distribution.pub bootstrap TAG --canal teste --check-only` baixa, valida e extrai em diretório temporário. Em uma VM descartável, repita sem `--check-only` e confira a confirmação de canal, versão e disco. O parâmetro de canal é opcional para releases Oficiais. Uma instalação piloto ainda grava a identidade legada no sistema instalado. Use o bootstrap assinado apenas em VM até integrar o registro persistente de canal e a rota de atualização. O link de instalação em produção segue o fluxo legado enquanto a ponte está em revisão.

## Aparência

Na Central, abra **Aparência**. A configuração de aparência, o ajuste de painel e os wallpapers são independentes. O painel continua nativo e os widgets existentes são mantidos. A rotação roda no primeiro login KDE de cada boot e guarda sua preferência individual. Quando autorizada, altera apenas o wallpaper de desktop. O bloqueador KDE usa a interface nativa com o wallpaper escolhido.

O SDDM é compartilhado. Para validar o pacote Glass em VM, mantenha uma TTY disponível. Use `sudo /usr/local/libexec/callas-appearance sddm blue --activate --wallpaper` e valide no próximo login. `sudo /usr/local/libexec/callas-appearance sddm blue --deactivate` remove a seleção gerenciada e deixa o SDDM voltar à configuração anterior. Preserve a seleção de tema do sistema até testar autenticação, múltiplos monitores e interação com os ajustes de login existentes. O ajuste do SDDM é manual na etapa atual. A rotação não antecipa a cor do greeter. O ajuste legado de monitor do SDDM espera o Breeze. Desative o tema piloto antes de reaplicar esse ajuste.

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
| Histórico e restauração dos snapshots | Atualizações → Canais e recuperação | `test_distribution.py` |
