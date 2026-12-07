# Central Callas OS portátil — plano de implementação

**Objetivo:** oferecer a Central como download independente para sessões KDE Plasma em distribuições Arch/CachyOS, Fedora/Bazzite e outras famílias Linux suportadas.

**Arquitetura:** a Central existente detecta o modo portátil e troca ações Arch/Callas por atalhos KDE ou por um adaptador de gerenciador de pacotes. O instalador baixa uma única revisão do código, prepara Python/PySide6, cria o atalho de menu e não altera kernels, drivers ou Secure Boot. O README ganha apenas o comando e a explicação desse download.

**Stack:** Python 3, PySide6, Bash, Flatpak e os gerenciadores nativos disponíveis.

**Restrições:** exigir KDE Plasma; aceitar Arch/pacman, Fedora/dnf, Bazzite e sistemas atômicos/rpm-ostree, Debian/apt e openSUSE/zypper; preservar o modo Callas instalado; não chamar `instalar-arch.sh`; não instalar/remover dependências em cascata por código; mudanças visuais ou administrativas devem usar as ferramentas nativas apropriadas.

## Arquivos

- `programas-callas-os/atualizador/callas-update-gui.py`: detectar modo portátil, atualizar rótulos/ações e encaminhar configurações e programas ao KDE/Discover.
- `programas-callas-os/central/callas-central-portable.py`: identificar distro/gerenciador, validar operações de pacotes e executar atualização nativa/Flatpak.
- `programas-callas-os/central/instalar-central.sh`: baixar código da mesma revisão, instalar dependências PySide6 isoladamente e registrar atalho KDE.
- `programas-callas-os/tests/test_central_portable.py`: cobrir detecção, comandos, validação e modo Plasma.
- `README.md`: incluir somente a seção e comando para obter a Central separada.

## Revisão e testes

Revisar identificação por `ID`/`ID_LIKE`, imutabilidade Bazzite, cancelamento/falha do gerenciador, sessão sem Plasma e o fato de os módulos Kernel/NVIDIA/Secure Boot permanecerem exclusivos do Callas OS. Executar os testes novos, a suíte offline relacionada à Central, compilação Python, verificação Bash e `git diff --check`. Não afirmar validação real em distros/VMs ausentes desta máquina.
