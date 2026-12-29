# Ultron

Assistente de voz com aplicativo próprio, feito em 2026-12-29 a pedido do usuário. Usa o código do
[OpenUltron](https://github.com/codeWithNitish01/OpenUltron) (licença Apache 2.0, só para Windows), commit `a0a112fea928fd486051dd5a2f3d97886caa6201`,
**sem alterações**. O pacote leva a licença e o aviso dele em `app/openultron`.

- `app/callas_ultron`: o que é nosso. Importa o cérebro do OpenUltron e ajusta por cima o português, o som, a tela, os programas
  e os arquivos do Linux. Um processo só, sem servidor nem porta aberta.
- `app/requirements.txt`: bibliotecas com versão e SHA-256 fixos, para Python 3.12 em x86_64 (o uv baixa este Python).
- `empacotar.py` gera `callas-ultron.tar.gz`, o que a Central instala. Rode depois de qualquer mudança em `app`.
- Para publicar uma versão nova, aumente `VERSION` em `app/callas_ultron/__init__.py` e gere o pacote de novo. Quem já o tem vê
  o botão Atualizar.
- A chave da NVIDIA fica só em `~/.config/callas-ultron/cloud-keys.env`, digitada na janela. Nunca vem para o repositório.
- A imitação de voz usa o Chatterbox (licença MIT), baixado à parte quando a pessoa pede. Ele marca o áudio, de forma que não se
  ouve, como feito por IA: não tirar essa marca.
