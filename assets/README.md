# Callas OS visual pack

This branch contains the visual layout for the Callas OS installer.

- `logo/`: project icon used by Plasma and boot visuals, and the menu icons offered in the Central.
  `bazzite-kde-menu.svg` is the Bazzite logo (Universal Blue), under Apache-2.0 in `LICENSE-Bazzite.txt`
- `grub/`: centered GRUB theme
- `plymouth/callas/`: boot splash
- `login/`: KDE/SDDM background assets
- `wallpapers/desktop/`: Callas OS desktop wallpaper collection
- `wallpapers/lockscreen/`: lock-screen background assets

The generated JPG/PNG artwork is added separately from the text theme files.

A tela de início é o dragão em C, desenhado em `programas-callas-os/ferramentas/logo/`.
O `LEIA.md` dessa pasta mostra como refazer as camadas. Depois,
`python programas-callas-os/ferramentas/gerar-plymouth.py PASTA_DAS_CAMADAS` (requer Pillow)
junta tudo no `splash.png` e atualiza as posições no `callas.script`. O instalador e o
atualizador distribuem esses dois arquivos. O MP4 e o `background.jpg` são da tela antiga.
