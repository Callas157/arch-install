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

### Baixar a Central

Para usar somente a Central em outra distribuição com **KDE Plasma**, como CachyOS, Bazzite e Arch Linux, execute no terminal, sem `sudo`:

**[Link da Central Callas OS](https://raw.githubusercontent.com/Callas157/arch-install/main/programas-callas-os/central/instalar-central.sh)**

```bash
curl -fsSL https://raw.githubusercontent.com/Callas157/arch-install/main/programas-callas-os/central/instalar-central.sh | bash
```

O instalador cria o atalho da Central no menu KDE e usa o gerenciador de pacotes da distribuição. A aba **Programas** mostra os aplicativos do Callas OS em versão nativa ou Flatpak, conforme o sistema, começando pelo **Claude Code**. A aba **Aparência** aplica os temas Glass no seu perfil. As atualizações Flatpak ficam separadas. Kernel, NVIDIA, Secure Boot e configurações exclusivas do Callas OS permanecem nas ferramentas nativas da distribuição.

### Desinstalar a Central

Feche a Central e execute no terminal, sem `sudo`:

**[Link do desinstalador da Central](https://raw.githubusercontent.com/Callas157/arch-install/main/programas-callas-os/central/desinstalar-central.sh)**

```bash
curl -fsSL https://raw.githubusercontent.com/Callas157/arch-install/main/programas-callas-os/central/desinstalar-central.sh | bash
```

O desinstalador restaura a aparência anterior e remove a Central e os temas dela. Os aplicativos instalados e seus arquivos pessoais são preservados. No Callas OS, a Central faz parte do sistema e não é removida por este comando.

## Central Callas OS

Um só lugar para instalar programas, trocar o visual e cuidar do sistema. No Callas OS, ela já vem nos **Favoritos** do menu do KDE. Em outra distribuição com KDE Plasma, use o [link da Central](#baixar-a-central).

<p align="center">
  <img src="assets/readme/central-programas.png" alt="Aba Programas da Central Callas OS com Claude Code, Smart Video Wallpaper, Ark, Bazaar, Boxes e Brave" width="720">
</p>

| Aba | O que você faz nela |
| --- | --- |
| **Estação de trabalho** | Atualiza, limpa e diagnostica o sistema, configura monitores e armazenamento e mostra o hardware |
| **Aparência** | Aplica um dos seis temas Glass na área de trabalho e na tela de bloqueio |
| **Programas** | Instala, atualiza e remove aplicativos com um clique |

A Central é igual em todas as distribuições. No Callas OS, a Estação de trabalho tem uma linha a mais: Kernel Linux, Diagnóstico de jogo e driver de vídeo. Ao abrir, a Central avisa quando há versão nova.

## Callas Periféricos

A bateria do fone, do mouse, do teclado e do controle em **um só ícone** ao lado do relógio. No Callas OS, ele já vem instalado. Nas outras distribuições, abra a Central e vá em **Programas → Callas Periféricos**.

<p align="center">
  <img src="assets/readme/callas-perifericos.png" alt="Callas Periféricos com a bateria do Logitech G733, do Attack Shark X6, do FreeWolf F75 e do controle Xbox" width="720">
</p>

<table>
  <tr>
    <td width="36%" align="center">
      <img src="assets/readme/callas-perifericos-menu.png" alt="Menu do ícone com a bateria de cada aparelho" width="191"><br>
      <strong>Botão direito no ícone</strong>
    </td>
    <td width="64%">
      <ul>
        <li><strong>Aviso aos 10%:</strong> notificação do sistema com som, uma vez por descarga.</li>
        <li><strong>Só o que está em uso:</strong> aparelho parado por 1 minuto sai da lista e volta sozinho; a última carga fica na janela.</li>
        <li><strong>Cabo reconhecido sozinho:</strong> a lista mostra a porcentagem e “carregando”.</li>
        <li><strong>Discreto:</strong> inicia com o sistema sem abrir janela.</li>
      </ul>
    </td>
  </tr>
</table>

| Aparelho | Bateria | Ajustes |
| --- | --- | --- |
| Fone Logitech G733 | Porcentagem | Luzes, equalizador, retorno do microfone e desligamento automático |
| Mouse Attack Shark X6 | Porcentagem; sem fio, pode ser estimada (`~80%`) | Botões, macros, DPI, sensor, taxa de resposta e luz |
| Teclado FreeWolf F75 | Porcentagem | Brilho, efeitos, cor, velocidade e tempo até o RGB apagar |
| Controle do Xbox, no receptor USB | Nível: cheia, alta, normal ou baixa | Brilho da logo |

Funciona no Callas OS, Arch Linux, CachyOS, Fedora e Bazzite.

## Aplicativos

O que já vem instalado no Callas OS:

| Para quê | Aplicativos |
| --- | --- |
| Jogar | Steam · ProtonPlus **(Flatpak)** |
| Conversar | Discord |
| Navegar | Brave Origin **(AUR)**, com Bonjourr e [SteamDB](https://steamdb.info/extension/) |
| Gravar e editar | GPU Screen Recorder · Shotcut |
| Ouvir e assistir | Spotify **(AUR)** · Haruna |
| Baixar arquivos | qBittorrent |
| Instalar e acompanhar apps | Bazaar **(Flatpak)** · Mission Center **(Flatpak)** |
| Arquivos e máquinas virtuais | Dolphin · Ark · GNOME Boxes |
| Periféricos | Callas Periféricos **(do projeto)** |
| Sistema | Konsole · Kate · Spectacle · Fastfetch · NekoFetch |

Os que não têm marcação vêm dos repositórios do Arch. Na aba **Programas**, você também encontra opcionais como **Claude Code**, **Codex**, Epic Games Launcher, papel de parede em vídeo e relógios para a área de trabalho.

## Drivers e periféricos

O instalador reconhece o hardware e prepara o que ele precisa:

| Hardware | Preparação |
| --- | --- |
| NVIDIA compatível com `nvidia-open` | Driver Open DKMS atual do Arch, Vulkan e bibliotecas de 32 bits |
| AMD Radeon | Mesa, RADV e Vulkan |
| Intel | Mesa e Vulkan Intel |
| Volante Logitech G920 | Driver nativo e troca automática do modo USB |

O sistema vem com dois kernels, **Linux** e **Linux LTS**. O LTS fica no menu de inicialização como entrada de recuperação. Os painéis **Kernel Linux** e **Driver NVIDIA** da Central trocam ou revertem versões. O water cooler **Rise Mode Aura Ice Black** é ativado por você, em **Programas**.

## Identidade visual

O Callas OS inicia com o tema **Callas Blue** e o wallpaper escuro nas telas de login e de bloqueio. Os outros temas ficam em **Central → Aparência**.

<p align="center">
  <img src="assets/readme/central-aparencia.png" alt="Aba Aparência da Central com os seis temas Glass e as prévias da área de trabalho e da tela de bloqueio" width="720">
</p>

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

Veja também a [tela de inicialização](assets/plymouth/tela-de-inicio.gif) e a [coleção de wallpapers](assets/wallpapers/).

## Atualizações

Nada atualiza sozinho pela Central: você escolhe a hora. Steam e Discord mantêm os próprios atualizadores.

| Na Central | O que faz |
| --- | --- |
| **Estação de trabalho → Atualizar sistema** | Atualiza a distribuição. No Callas OS, inclui Arch, AUR e Flatpaks e confere se o sistema vai iniciar bem |
| **Procurar atualização**, no topo | Atualiza a Central. No Callas OS, traz também os temas e as configurações do projeto, sem mexer em kernel e NVIDIA |
| **Programas → Atualizar todos** | Atualiza só os aplicativos |

Se algo ficar pendente, veja **Histórico** na Central. Logs e backups ficam em **Documentos → Callas OS**. [Detalhes sobre kernel e NVIDIA](programas-callas-os/instrucoes/atualizacao-kernel.md)

**[Versão atual](programas-callas-os/atualizador/VERSION)** · **[Histórico de mudanças](programas-callas-os/atualizador/CHANGELOG.md)**
