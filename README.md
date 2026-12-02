<p align="center">
  <img src="assets/logo/callas-plasma-icon.png" alt="Callas OS" width="150">
</p>

<h1 align="center">Callas OS</h1>

<p align="center">
  <strong>Seu próximo jogo começa aqui.</strong><br>
  Arch Linux + KDE Plasma Wayland, em português do Brasil, com foco em jogos e uso diário.
</p>

<p align="center">
  <a href="#instalação">Instalar</a> ·
  <a href="#aplicativos">Aplicativos</a> ·
  <a href="#drivers-e-periféricos">Drivers</a> ·
  <a href="#atualizações">Atualizações</a>
</p>

<p align="center">
  <img src="assets/wallpapers/callas-wallpaper-14-mountains-moon.jpg" alt="Wallpaper Callas OS com montanhas, lua e iluminação azul" width="900">
</p>

## Instalação

O Callas OS é instalado a partir da **ISO oficial do Arch Linux**. O comando abaixo prepara e configura o sistema; o projeto ainda não distribui uma ISO própria.

> [!CAUTION]
> **ATENÇÃO: a instalação apaga todas as partições e todos os dados do disco escolhido.**
>
> Faça backup dos seus arquivos antes de começar e confira o modelo e o tamanho do disco.

1. Inicie pela ISO oficial do Arch em modo **UEFI**, com acesso à internet. Cabo de rede é recomendado.
2. Abra o [histórico da main](https://github.com/Callas157/arch-install/commits/main/) e copie o SHA completo do commit escolhido. No terminal da ISO, como `root`, baixe o instalador localmente e confira o conteúdo antes de executá-lo:

```bash
CALLAS_REF='COLE_O_SHA_COMPLETO_DO_COMMIT'
curl --proto '=https' --proto-redir '=https' -fL \
  "https://raw.githubusercontent.com/Callas157/arch-install/$CALLAS_REF/instalar-arch.sh" \
  -o instalar-arch.sh && bash -n instalar-arch.sh
```

3. Confira o arquivo com `less instalar-arch.sh`. Depois, execute o instalador com a mesma referência:

```bash
CALLAS_ASSET_REF="$CALLAS_REF" bash ./instalar-arch.sh
```

4. Confirme o disco indicado pelo instalador e informe seu usuário e senha. A conta criada administra o sistema com `sudo`. Ao concluir, remova a mídia de instalação e reinicie.

O [link curto](https://bit.ly/archcallas157) continua disponível para abrir o instalador da `main` no navegador. Use o procedimento acima para fixar a revisão do script e dos auxiliares.

**Em máquina virtual:** habilite EFI/UEFI antes de iniciar a ISO.

Para usar uma chave pública do projeto verificada por um canal independente, siga o [procedimento de entregas assinadas](programas-callas-os/instrucoes/assinatura-entregas.md).

O instalador usa auxiliares compartilhados de `programas-callas-os/`, obtidos de um mesmo commit da `main` e verificados antes do uso. Ele não executa a interface do Callas OS Update durante a instalação. Correções nos auxiliares também atendem instalações novas, mesmo quando o arquivo principal não muda.

A instalação limpa inicia com Callas Blue, painel inferior, wallpaper do Callas OS e tela de login Glass. Os seis temas aparecem em **Configurações do Sistema → Aparência → Tema global** e na **Central Callas OS → Aparência**. Na Central, a rotação por boot e a troca do wallpaper da área de trabalho têm controles independentes.

## Aplicativos

| Para quê | O que vem no Callas OS |
| --- | --- |
| Jogar | Steam **(nativo)** · ProtonPlus **(Flatpak)** |
| Conversar | Discord **(nativo)** |
| Navegar | Brave **(nativo, AUR)**, com Bonjourr e [SteamDB](https://steamdb.info/extension/) |
| Gravar e editar | GPU Screen Recorder **(nativo)** · Shotcut **(nativo)** |
| Ouvir música | Spotify **(nativo, AUR)** |
| Assistir a vídeos | Haruna **(nativo)** |
| Baixar arquivos | qBittorrent **(nativo)** |
| Instalar e acompanhar apps | Bazaar **(Flatpak)** · Mission Center **(Flatpak)** |
| Gerenciar arquivos | Dolphin **(nativo)** · Ark **(nativo)** |
| Máquinas virtuais | GNOME Boxes **(nativo)**, com suporte a redirecionamento USB |
| Baterias de periféricos | Callas Baterias **(aplicativo do projeto)**, para FreeWolf F75 e variantes Attack Shark suportadas |
| Acessórios e sistema | Solaar **(nativo)** · Konsole **(nativo)** · Kate **(nativo)** · Spectacle **(nativo)** · Fastfetch **(nativo)** · NekoFetch **(nativo, script do projeto)** |

**Nativo** indica instalação no próprio sistema; **Flatpak**, instalação pelo Flathub. Os nativos identificados com **AUR** são preparados a partir do Arch User Repository. Bonjourr e SteamDB são extensões do Brave.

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

A instalação limpa usa **Linux e Linux LTS atuais dos repositórios do Arch**, com seus headers e opção de recuperação no GRUB. Em GPUs compatíveis, instala a pilha assinada NVIDIA Open DKMS **610.57.04** do Arquivo do Arch e confere os módulos para os dois kernels. A Central permite trocar ou reverter kernel e driver dentro das combinações que ela verifica. A administração direta pelo Pacman segue as regras do Arch. O funcionamento de cada periférico depende do modelo e do jogo.

## Identidade visual

As artes abaixo são os fundos usados pelo projeto no GRUB e na tela de login.

<table>
  <tr>
    <td align="center" width="50%">
      <img src="assets/grub/background.png" alt="Arte de fundo do GRUB do Callas OS" width="440"><br>
      <strong>GRUB</strong>
    </td>
    <td align="center" width="50%">
      <img src="assets/login/background.png" alt="Arte de fundo da tela de login do Callas OS" width="440"><br>
      <strong>Login</strong>
    </td>
  </tr>
</table>

Explore também a [coleção de wallpapers](assets/wallpapers/).

## Atualizações

Abra **Central Callas OS** nos **Favoritos do menu de aplicativos do KDE**. A interface mostra o progresso das operações e solicita a senha do sistema quando precisa de autorização administrativa.

A Estação de trabalho reúne Hardware e Manutenção. Use as abas no topo para acessar Aparência, Programas e Atualizações.

| Opção | O que faz |
| --- | --- |
| **1. Limpeza e manutenção** | Limpeza, espaço em disco e backups |
| **2. Aplicativos nativos** | Atualiza aplicativos compatíveis com a base já instalada; preserva kernels |
| **3. Monitores** | Detecta as telas conectadas e permite escolher o monitor principal para painel, notificações e login |
| **4. Atualizar geral** | Atualiza Arch, AUR e Flatpaks, mantém a NVIDIA instalada nessa operação e valida o boot |
| **5. Callas OS Update** | Aplica configurações, ferramentas, correções e migrações de aplicativos do projeto; preserva kernels, headers e NVIDIA, e desativa os agendamentos antigos de atualização |
| **6. Codex** | Baixa e instala o chat opcional e adiciona seu acesso ao menu KDE; quando instalado, abre o aplicativo. Entre com sua própria conta ChatGPT/OpenAI |

O **Codex não é instalado junto com o sistema**: o download começa somente ao escolher o botão na Central.

As atualizações pela Central acontecem **manualmente**: clique em **Aplicativos nativos** para atualizar os aplicativos ou em **Atualizar geral** para atualizar o sistema.

A **Steam** e o **Discord** mantêm seus próprios mecanismos de atualização interna. Eles continuam funcionando normalmente, inclusive quando o aplicativo pede para reiniciar para aplicar uma atualização.

**Kernel e NVIDIA:** antes de trocar kernel e headers, a opção 4 testa a compilação da NVIDIA escolhida em uma área isolada. Se a verificação falhar ou não puder ser concluída com segurança, a transação é interrompida e os pacotes anteriores são preservados. Não há troca automática do driver para liberar a atualização. Após uma transação aprovada, módulos, initramfs e GRUB ainda precisam ser validados. Consulte os [detalhes da proteção de kernel e NVIDIA](programas-callas-os/instrucoes/atualizacao-kernel.md).

Depois de uma atualização geral concluída, você pode **reiniciar ou deixar para depois**. Logs e backups ficam em **Documentos → Callas OS → Callas OS Logs / Callas OS Backups**. Se uma operação ficar pendente, consulte os detalhes na Central.

Feche o Brave antes da opção 5 para permitir a aplicação das preferências visuais. Se o Brave estiver aberto, a Central registra a etapa pendente para a próxima execução. Antes de atualizar o GNOME Boxes, desligue as VMs e feche o aplicativo. Na migração do Flatpak para o pacote nativo, os dados em `~/.var/app/org.gnome.Boxes/` são preservados, mas as VMs podem precisar de importação manual.

---

**Versão atual** · [VERSION](programas-callas-os/atualizador/VERSION) · [Histórico de mudanças](programas-callas-os/atualizador/CHANGELOG.md)

Projeto em desenvolvimento. Mantenha seus backups em dia.

<p align="center">
  <strong>Callas OS</strong><br>
  Seu desktop. Seus jogos. Do seu jeito.
</p>
