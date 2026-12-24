<p align="center">
  <img src="assets/logo/callas-kde-menu-black.png" alt="Escudo dracônico grafite do Callas OS" width="150">
</p>

<h1 align="center">Callas OS</h1>

<p align="center">
  Arch Linux + KDE Plasma Wayland, em português do Brasil, com foco em jogos e uso diário.
</p>

<p align="center">
  <a href="#instalação">Instalar</a> ·
  <a href="#aplicativos">Aplicativos</a> ·
  <a href="#drivers-e-periféricos">Drivers</a> ·
  <a href="#identidade-visual">Aparência</a> ·
  <a href="#atualizações">Atualizações</a>
</p>

<p align="center">
  <img src="assets/wallpapers/desktop/callas-wallpaper-mountains-moon-dark.png" alt="Wallpaper escuro do Callas OS com montanhas, lua e lago" width="900">
</p>

## Instalação

A instalação começa pela [ISO oficial do Arch Linux](https://archlinux.org/download/). Inicie a ISO em modo **UEFI**, com internet. Em máquina virtual, habilite EFI nas configurações da VM.

> [!CAUTION]
> **ATENÇÃO: a instalação apaga todas as partições e todos os dados do disco escolhido.**
>
> Faça backup dos seus arquivos antes de começar e confira o modelo e o tamanho do disco.

Para instalar o Callas OS pela ISO, no terminal da ISO como `root`, copie e execute **um dos dois comandos** abaixo.

**[Link curto](https://bit.ly/archcallas157)**

```bash
bash <(curl -sL bit.ly/archcallas157)
```

**[Link direto do GitHub](https://raw.githubusercontent.com/Callas157/arch-install/main/instalar-arch.sh)**

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/Callas157/arch-install/main/instalar-arch.sh)
```

Escolha o disco, informe seu usuário e senha e siga as etapas na tela. Ao concluir, remova a mídia da ISO e reinicie.

Para conferir a assinatura OpenPGP antes de executar o instalador, siga o [procedimento de entregas assinadas](programas-callas-os/instrucoes/assinatura-entregas.md).

### Baixar somente a Central

Em uma sessão **KDE Plasma** já instalada, use este comando para baixar somente a Central Callas OS e suas dependências:

**[Link direto da Central Callas OS](https://raw.githubusercontent.com/Callas157/arch-install/main/programas-callas-os/central/instalar-central.sh)**

```bash
curl -fsSL https://raw.githubusercontent.com/Callas157/arch-install/main/programas-callas-os/central/instalar-central.sh | bash
```

O instalador cria o atalho da Central no menu KDE e usa o gerenciador de pacotes da distribuição. A aba **Programas** mostra os aplicativos do Callas OS em versão nativa ou Flatpak, conforme o sistema, e a aba **Aparência** aplica os temas Glass no seu perfil. As atualizações Flatpak ficam separadas. Kernel, NVIDIA, Secure Boot e configurações exclusivas do Callas OS permanecem nas ferramentas nativas da distribuição.

### Baixar o Claude (Chat e Claude Code)

Instala o aplicativo oficial do Claude, da Anthropic, com a mesma interface do site e o **Claude Code** integrado, para trabalhar nas pastas e no terminal do computador. Funciona no **Callas OS**, no **Arch Linux e derivados** e no **Bazzite**.

**[Link direto do instalador do Claude](https://raw.githubusercontent.com/Callas157/arch-install/main/programas-callas-os/claude/instalar-claude.sh)**

```bash
curl -fsSL https://raw.githubusercontent.com/Callas157/arch-install/main/programas-callas-os/claude/instalar-claude.sh | bash
```

Para atualizar, feche o Claude e execute o mesmo comando. Para remover, mantendo suas conversas:

```bash
curl -fsSL https://raw.githubusercontent.com/Callas157/arch-install/main/programas-callas-os/claude/instalar-claude.sh | bash -s -- --remover
```

O instalador baixa o pacote dos servidores da Anthropic e confere a assinatura antes de instalar. O Claude Code exige um plano pago. A Anthropic oferece suporte oficial apenas para Debian e Ubuntu.

## Aplicativos

| Para quê | O que vem no Callas OS |
| --- | --- |
| Jogar | Steam **(nativo)** · ProtonPlus **(Flatpak)** |
| Conversar | Discord **(nativo)** |
| Navegar | Brave Origin **(nativo, AUR)** na instalação limpa, com Bonjourr e [SteamDB](https://steamdb.info/extension/) |
| Gravar e editar | GPU Screen Recorder **(nativo)** · Shotcut **(nativo)** |
| Ouvir música | Spotify **(nativo, AUR)** |
| Assistir a vídeos | Haruna **(nativo)** |
| Baixar arquivos | qBittorrent **(nativo)** |
| Instalar e acompanhar apps | Bazaar **(Flatpak)** · Mission Center **(Flatpak)** |
| Gerenciar arquivos | Dolphin **(nativo)** · Ark **(nativo)** |
| Máquinas virtuais | GNOME Boxes **(nativo)**, com suporte a redirecionamento USB |
| Baterias de periféricos | Callas Baterias **(aplicativo do projeto)**, para FreeWolf F75 e variantes Attack Shark suportadas |
| Acessórios e sistema | Solaar **(nativo)** · Konsole **(nativo)** · Kate **(nativo)** · Spectacle **(nativo)** · Fastfetch **(nativo)** · NekoFetch **(nativo, script do projeto)** |

Os aplicativos nativos são instalados no sistema. Os marcados com **AUR** vêm do Arch User Repository, e os **Flatpaks**, do Flathub. O **Codex** é opcional e pode ser instalado na aba **Programas** da Central.

## Drivers e periféricos

| Hardware | Preparação do sistema |
| --- | --- |
| NVIDIA compatível com `nvidia-open` | **610.57.04** Open DKMS por padrão, Vulkan e bibliotecas de 32 bits |
| AMD Radeon | Mesa, RADV e Vulkan |
| Intel | Mesa e Vulkan Intel |
| Logitech G920 | Driver nativo e troca automática do modo USB |
| Acessórios Logitech compatíveis | Gerenciamento pelo Solaar |
| FreeWolf F75 e variantes Attack Shark suportadas | Indicadores de bateria pelo Callas Baterias; suporte depende da identificação HID do dispositivo |
| Rise Mode Aura Ice Black `aa88:8666` | Driver preparado quando o dispositivo é detectado |

A instalação inclui os kernels **Linux e Linux LTS** atuais do Arch, com seus headers. O LTS tem uma entrada de recuperação no GRUB. Em GPUs compatíveis, o instalador usa a pilha NVIDIA assinada do Arquivo do Arch e confere os módulos nos dois kernels. Os painéis **Kernel Linux** e **Driver NVIDIA** permitem trocar ou reverter versões compatíveis. A administração direta pelo Pacman segue disponível.

## Identidade visual

O ambiente inicia com o tema **Callas Blue**, painel inferior e o wallpaper escuro na tela de login e na tela de bloqueio. Os seis temas globais estão na aba **Aparência** da Central e nas configurações do KDE. A troca do fundo da tela de login é manual.

<table>
  <tr>
    <td align="center" width="50%">
      <img src="assets/readme/grub-curva-da-meia-noite.jpg" alt="Menu do GRUB com Linux, Linux LTS de recuperação e diagnóstico, no tema Curva da Meia-Noite" width="440"><br>
      <strong>GRUB · Curva da Meia-Noite</strong>
    </td>
    <td align="center" width="50%">
      <img src="assets/wallpapers/desktop/callas-wallpaper-mountains-moon-dark.png" alt="Wallpaper escuro padrão da tela de login e de bloqueio do Callas OS" width="440"><br>
      <strong>Tela de login</strong>
    </td>
  </tr>
</table>

Veja também a [arte da tela de inicialização do Plymouth](assets/plymouth/callas/splash.png) e a [coleção de wallpapers](assets/wallpapers/).

## Atualizações

Abra a **Central Callas OS** nos **Favoritos** do menu do KDE. As atualizações na Central são manuais. Steam e Discord mantêm seus próprios atualizadores.

<p align="center">
  <img src="assets/readme/central-atualizacoes.png" alt="Aba Atualizações da Central Callas OS com as ações Aplicar atualização e Atualizar geral" width="900">
</p>

| Onde | O que você pode fazer |
| --- | --- |
| **Atualizações → Callas OS Update** | Aplica correções, configurações e migrações do projeto, preservando kernel, headers e NVIDIA |
| **Atualizações → Atualizar geral** | Atualiza o Arch, AUR e Flatpaks, preserva a versão NVIDIA escolhida e verifica a compatibilidade e o boot |
| **Programas → Atualizar aplicativos nativos** | Atualiza aplicativos compatíveis com a base instalada |
| **Estação de trabalho** | Configura monitores, kernel e drivers e reúne ferramentas de limpeza, armazenamento e backups |

Se uma operação ficar pendente, veja os detalhes em **Atividade**. Logs e backups ficam em **Documentos → Callas OS**. [Detalhes sobre atualizações de kernel e NVIDIA](programas-callas-os/instrucoes/atualizacao-kernel.md)

**[Versão atual](programas-callas-os/atualizador/VERSION)** · **[Histórico de mudanças](programas-callas-os/atualizador/CHANGELOG.md)**
