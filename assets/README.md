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

Para regenerar o Plymouth a partir do MP4 em `plymouth/callas/`, execute
`python programas-callas-os/ferramentas/gerar-plymouth.py` com FFmpeg e Pillow
disponíveis. O instalador e o atualizador distribuem o `splash.png` gerado
e o script do tema. O MP4 é o arquivo-fonte da arte.
