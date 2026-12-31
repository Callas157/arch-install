<p align="center">
  <img src="assets/logo/callas-kde-menu-black.png" alt="Escudo dracônico grafite do Callas OS" width="150">
</p>

<h1 align="center">Callas OS</h1>

<p align="center">
  Arch Linux com KDE Plasma Wayland, em português do Brasil, feito para jogar e usar todo dia.
</p>

<p align="center">
  <a href="#instalar-o-callas-os"><strong>⬇ Instalar o Callas OS</strong></a> ·
  <a href="#instalar-só-a-central"><strong>⬇ Baixar só a Central</strong></a> ·
  <a href="https://github.com/Callas157/arch-install/raw/main/programas-callas-os/remoto/callas-os.apk"><strong>⬇ APK Android</strong></a> ·
  <a href="#também-para-windows-callas-optima"><strong>🪟 Callas Optima para Windows</strong></a>
</p>

<p align="center">
  <a href="#área-de-trabalho">Área de trabalho</a> ·
  <a href="#central-callas-os">Central</a> ·
  <a href="#kernel-cachyos-eac">Kernel CachyOS EAC</a> ·
  <a href="#aplicativo-android">Android</a> ·
  <a href="#callas-periféricos">Periféricos</a> ·
  <a href="#jogos-e-hardware">Jogos e hardware</a>
</p>

## Instalar o Callas OS

> [!CAUTION]
> **A instalação formata o disco escolhido: apaga todas as partições e todos os dados.**
> Faça backup antes e confira o modelo e o tamanho do disco.

> [!IMPORTANT]
> O Callas OS tem suporte a **Secure Boot** e **TPM 2.0**, mas é preciso seguir o passo a passo: instale com o Secure Boot **desligado** e ative depois, como explicado em [Kernel CachyOS EAC](#kernel-cachyos-eac).

No terminal da [ISO oficial do Arch](https://archlinux.org/download/), como `root`:

```bash
bash <(curl -sL bit.ly/archcallas157)
```

O mesmo instalador pelo endereço completo:

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/Callas157/arch-install/main/instalar-arch.sh)
```

1. Grave a [ISO oficial do Arch Linux](https://archlinux.org/download/) em um pendrive.
2. Na BIOS, inicie em **UEFI**, deixe o **Secure Boot desligado** e ligue o **TPM 2.0**. Em máquina virtual, habilite EFI.
3. Com internet, execute um dos comandos acima.
4. Escolha o disco, informe usuário e senha e siga a tela. No fim, retire o pendrive e reinicie.

Para conferir a assinatura OpenPGP antes de executar, veja as [entregas assinadas](programas-callas-os/instrucoes/assinatura-entregas.md).

<p align="center">
  <img src="assets/wallpapers/desktop/callas-wallpaper-black.jpg" alt="Wallpaper do tema Black: montanhas sob um eclipse" width="900">
</p>

## Área de trabalho

<p align="center">
  <img src="assets/readme/area-de-trabalho.jpg" alt="Área de trabalho do Callas OS" width="900">
</p>

<table>
  <tr>
    <td width="50%" align="center"><img src="assets/readme/menu.jpg" alt="Menu iniciar" width="430"><br><strong>Menu iniciar</strong></td>
    <td width="50%" align="center"><img src="assets/readme/nekofetch.png" alt="NekoFetch no Konsole" width="430"><br><strong>NekoFetch no terminal</strong></td>
  </tr>
  <tr>
    <td align="center"><img src="assets/readme/tela-login.jpg" alt="Tela de login" width="430"><br><strong>Login</strong></td>
    <td align="center"><img src="assets/readme/tela-bloqueio.jpg" alt="Tela de bloqueio" width="430"><br><strong>Bloqueio</strong></td>
  </tr>
  <tr>
    <td align="center" colspan="2"><img src="assets/plymouth/tela-de-inicio.gif" alt="Animação da tela de início, com o dragão em C" width="640"><br><strong>Tela de início</strong></td>
  </tr>
</table>

Seis temas Glass, cada um com seu wallpaper, trocados em **Central → Aparência**:

<table>
  <tr>
    <td align="center"><img src="assets/wallpapers/desktop/callas-wallpaper-black.jpg" alt="Tema Black" width="290"><br>Black</td>
    <td align="center"><img src="assets/wallpapers/desktop/callas-wallpaper-14-mountains-moon.jpg" alt="Tema Callas Blue" width="290"><br>Callas Blue (padrão)</td>
    <td align="center"><img src="assets/wallpapers/desktop/callas-wallpaper-violet.jpg" alt="Tema Violet" width="290"><br>Violet</td>
  </tr>
  <tr>
    <td align="center"><img src="assets/wallpapers/desktop/callas-wallpaper-crimson.jpg" alt="Tema Crimson" width="290"><br>Crimson</td>
    <td align="center"><img src="assets/wallpapers/desktop/callas-wallpaper-emerald.jpg" alt="Tema Emerald" width="290"><br>Emerald</td>
    <td align="center"><img src="assets/wallpapers/desktop/callas-wallpaper-sunset.jpg" alt="Tema Sunset" width="290"><br>Sunset</td>
  </tr>
</table>

Veja a [coleção completa de wallpapers](assets/wallpapers/).

## Central Callas OS

Um só lugar para instalar programas, atualizar, trocar o visual e cuidar do computador.

<p align="center">
  <img src="assets/readme/central-inicio.jpg" alt="Tela inicial da Central Callas OS" width="820">
</p>

| Área | O que você faz |
| --- | --- |
| **Atualizar** | Atualiza o sistema e os programas, ou pausa os avisos de atualização da Central |
| **Programas** | Instala, abre, atualiza e desinstala aplicativos |
| **Aparência** | Temas, ícone do menu e wallpaper |
| **Kernel e Driver de vídeo** | Versões em uso, troca de kernel e de driver, Secure Boot e [kernel CachyOS EAC](#kernel-cachyos-eac) |
| **Monitores e janelas** | Tela principal, Hz, encaixe de janelas e o controle pelo celular |
| **Limpeza e manutenção** | Limpeza segura, discos, backups, pacotes órfãos, reparo e diagnóstico de jogo |

### Instalar só a Central

Para quem já usa outra distribuição com KDE Plasma, como CachyOS, Bazzite ou Arch. **Não formata nada** e não precisa de `sudo`:

```bash
curl -fsSL https://raw.githubusercontent.com/Callas157/arch-install/main/programas-callas-os/central/instalar-central.sh | bash
```

Para desinstalar:

```bash
curl -fsSL https://raw.githubusercontent.com/Callas157/arch-install/main/programas-callas-os/central/desinstalar-central.sh | bash
```

A Central mostra o que funciona no seu sistema; kernel, driver e Secure Boot continuam nas ferramentas da própria distribuição. O desinstalador remove a Central e os temas dela, restaura a aparência anterior e preserva seus aplicativos e arquivos. No Callas OS a Central já vem instalada.

### Programas: nativo ou Flatpak

Quando um programa tem as duas versões, a Central pergunta qual você quer: a **nativa** da sua distribuição ou a **Flatpak**. Ela reconhece o sistema (Arch, CachyOS, Fedora, Bazzite e outros) e só oferece o que existe nele. Em sistemas atômicos, como o Bazzite, a opção é o Flatpak.

<p align="center">
  <img src="assets/readme/central-programas.png" alt="Aba Programas da Central" width="820">
</p>

<p align="center">
  <img src="assets/readme/central-flatpak.jpg" alt="A Central perguntando entre a versão nativa e a Flatpak" width="820">
</p>

Na mesma aba ficam os extras, instalados só se você quiser:

- **Claude Code** e **Codex**
- **Callas Periféricos**
- **Smart Video Wallpaper**, **Relógio Moderno**, **Relógio Japonês** e **Relógio nos Jogos**
- **Cursor RGB**
- **Epic Games Launcher**, **Ventoy** e **Digital Vibrance** (placas NVIDIA)
- **Rise Mode Aura Ice**, quando o water cooler está conectado
- **Ultron** (experimental)

### Ultron (experimental)

<p align="center">
  <img src="assets/readme/ultron.png" alt="Janela do Ultron" width="360">
</p>

Um assistente de voz com IA: você chama pelo nome, pede e envia arquivos.

> [!WARNING]
> O Ultron ainda é **experimental**. Ele não está 100% e pode falhar. Mantenha atualizado, teste e use **por sua conta e risco**.

Ele ocupa cerca de 2 GB e pede a chave de um serviço de IA na primeira abertura. O que você fala, os arquivos que ele ler e a foto da tela, quando pedida, podem ser enviados à IA que responder.

### Aparência, telas e manutenção

<p align="center">
  <img src="assets/readme/central-aparencia.jpg" alt="Aparência" width="820">
</p>

<table>
  <tr>
    <td width="50%" align="center"><img src="assets/readme/central-monitores.png" alt="Monitores e janelas" width="430"><br><strong>Monitores e janelas</strong></td>
    <td width="50%" align="center"><img src="assets/readme/central-limpeza.png" alt="Limpeza e manutenção" width="430"><br><strong>Limpeza e manutenção</strong></td>
  </tr>
</table>

### Kernel CachyOS EAC

<p align="center">
  <img src="assets/readme/central-kernel.png" alt="Aba Kernel Linux com o kernel CachyOS EAC em uso" width="820">
</p>

O Callas OS vem com os kernels **Linux** e **Linux LTS** do Arch. Para jogar **Fortnite** ele usa o **kernel CachyOS EAC** (`linux-cachyos-eac`), o kernel do CachyOS com os componentes do Easy Anti-Cheat. Ele é opcional e é ativado na Central, em **Kernel e Driver de vídeo → Kernel Linux**, onde também aparecem a versão em uso, o Secure Boot e o TPM.

**Passo a passo:**

1. Com o Callas OS instalado e o Secure Boot ainda desligado, clique em **Preparar para Fortnite**. A Central instala o kernel CachyOS EAC, prepara as chaves e pede para reiniciar na BIOS.
2. Na BIOS, ative **TPM 2.0** e **IOMMU**, limpe as chaves do Secure Boot, deixe o **Secure Boot ligado** e salve. Em placas ASUS: **Boot → Secure Boot → Key Management → Clear Secure Boot Keys** e **OS Type → Windows UEFI Mode**. Não reinstale as chaves padrão.
3. O sistema cadastra as chaves e passa a iniciar pelo CachyOS EAC. O menu de inicialização mantém o **Arch LTS** e o **Arch** para emergência.

Quem decide se a partida abre é o Easy Anti-Cheat. Detalhes no [guia de Secure Boot e TPM](programas-callas-os/instrucoes/secure-boot-tpm2.md).

### Atualizações

A Central avisa quando há versão nova e mostra o que mudou antes de atualizar. A **atualização automática** vem desligada: ligue se quiser que ela baixe e instale sozinha.

<p align="center">
  <img src="assets/readme/central-atualizar.png" alt="Área Atualizar da Central" width="820">
</p>

**[Versão atual](programas-callas-os/atualizador/VERSION)** · **[Histórico de mudanças](programas-callas-os/atualizador/CHANGELOG.md)** · [Detalhes sobre kernel e NVIDIA](programas-callas-os/instrucoes/atualizacao-kernel.md)

## Aplicativo Android

Ligue, veja e controle o computador pelo celular, em qualquer rede. O mesmo aplicativo também se conecta ao Windows pelo [Callas Optima](#também-para-windows-callas-optima).

<table>
  <tr>
    <td width="25%" align="center"><img src="assets/readme/app-inicio.png" alt="Lista de computadores no aplicativo" width="200"><br><strong>Seus computadores</strong></td>
    <td width="25%" align="center"><img src="assets/readme/app-ajustes.png" alt="Configurações do aplicativo" width="200"><br><strong>Configurações</strong></td>
    <td width="50%" align="center"><img src="assets/readme/app-tela.png" alt="Tela do computador no celular" width="420"><br><strong>Tela do computador</strong></td>
  </tr>
</table>

- Até **3 computadores**, cada um com seu botão de ligar e desligar.
- O dedo vira mouse, com teclado, rolagem, troca de monitor e janelas abertas.
- Avisa quando há **atualização** e atualiza o próprio aplicativo, sem parear de novo.

**Para começar:**

1. No celular, [baixe o APK](https://github.com/Callas157/arch-install/raw/main/programas-callas-os/remoto/callas-os.apk) e instale. Precisa de Android 8 ou mais novo.
2. No computador, abra **Central → Monitores e janelas → Celular**, ative e pareie.

Desligar é simples. Para **ligar** o computador é preciso configurar antes: o Wake-on-LAN na placa-mãe e na rede de casa, ou a Alexa para ligar de fora. Os passos estão na própria Central, em **Celular**.

## Callas Periféricos

A bateria do fone, do mouse, do teclado e do controle em um só ícone ao lado do relógio. Já vem no Callas OS; nas outras distribuições, instale em **Central → Programas**.

<p align="center">
  <img src="assets/readme/callas-perifericos.png" alt="Janela do Callas Periféricos" width="720">
</p>

- Aviso com som aos 10% de bateria.
- No fone, uma voz fala a carga ao ligar.
- No mouse, botões, macros e DPI.

| Aparelho | Bateria | Ajustes |
| --- | --- | --- |
| Fone Logitech G733 | Porcentagem | Luzes, equalizador, microfone e voz da bateria |
| Mouse Attack Shark X6 | Porcentagem; sem fio, estimada (`~80%`) | Botões, macros, DPI, sensor, taxa e luz |
| Teclado FreeWolf F75 | Porcentagem | Brilho, efeitos, cor, velocidade e tempo do RGB |
| Controle do Xbox (receptor USB) | Cheia, alta, normal ou baixa | Brilho da logo |

## Jogos e hardware

| Hardware | O que o instalador prepara |
| --- | --- |
| NVIDIA série RTX e GTX 16 | Driver aberto oficial do Arch, Vulkan e bibliotecas de 32 bits |
| AMD Radeon | Mesa, RADV e Vulkan |
| Intel | Mesa e Vulkan Intel |
| Volante Logitech G920 | Driver nativo e troca do modo USB |

Placas NVIDIA GTX 10 e anteriores não são atendidas pelo instalador.

## O que já vem instalado

| Para quê | Aplicativos |
| --- | --- |
| Jogar | Steam · ProtonPlus **(Flatpak)** |
| Conversar | Discord |
| Navegar | Brave Origin **(AUR)**, com Bonjourr |
| Gravar e editar | GPU Screen Recorder · Shotcut |
| Ouvir e assistir | Spotify **(AUR)** · Haruna |
| Baixar arquivos | qBittorrent |
| Lojas e monitoramento | Bazaar **(Flatpak)** · Mission Center |
| Arquivos e máquinas virtuais | Dolphin · Ark · GNOME Boxes |
| Sistema | Konsole · Kate · Spectacle · NekoFetch |

## Também para Windows: Callas Optima

<p align="center">
  <img src="assets/readme/callas-optima.png" alt="Janela do Callas Optima no Windows 11" width="820">
</p>

Usa Windows em outro computador? Conheça o [**Callas Optima — Fênix Edition**](https://github.com/Callas157/Callas-Optimizer-Windows), nosso programa para cuidar e otimizar o **Windows 11 x64**: limpeza, manutenção e instalação de programas em uma única janela.

Ele também se conecta ao [aplicativo Android](#aplicativo-android) deste repositório: pelo celular você vê a tela, usa mouse e teclado, troca de janelas entre monitores e desliga o PC. No Windows, o controle funciona com o Callas Optima aberto (pode ser na bandeja) e o computador desbloqueado.

**[⬇ Baixar o instalador para Windows](https://github.com/Callas157/Callas-Optimizer-Windows/releases/latest/download/Callas_Optimizer_Setup_x64.exe)** · **[➜ Abrir o repositório do Windows](https://github.com/Callas157/Callas-Optimizer-Windows)**

> [!NOTE]
> O instalador ainda não tem assinatura digital, então o SmartScreen do Windows pode mostrar um alerta. Baixe somente pelo link oficial.
