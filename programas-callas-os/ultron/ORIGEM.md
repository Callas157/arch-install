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
- A voz da pessoa no microfone: `microfone.py` cria o "Microfone do Ultron" só enquanto é preciso e o desfaz ao fechar. Os efeitos
  (`efeitos.py`) são contas nossas. A voz de um áudio usa o [Seed-VC](https://github.com/Plachtaa/seed-vc) (GPL-3.0, commit
  `51383efd921027683c89e5348211d93ff12ac2a8`), baixado do projeto original quando a pessoa pede; `trocador.py` segue o laço dele e por
  isso também é GPL-3.0. Precisa de placa NVIDIA. Sempre pede o sim e lembra que é só com a voz de quem deixou.
- Na call (`chamada.py`) ele se apresenta como IA e só conversa: quem está lá não alcança ferramenta, arquivo nem dado do computador.
  Não ligar ferramentas ali.
- Tudo dele fica em `Documentos/Ultron` (pedido do Callas): `Memoria`, `Vozes`, `Programa`, `Reconhecimento-de-voz`, `Troca-de-voz` e
  `Registros`. Fora dela só a chave e o endereço da pasta, em `~/.config/callas-ultron`, para a chave não ir junto numa cópia. Remover
  o Ultron pela Central mantém `Memoria` e `Vozes`.
- `copia.py`: todo dia copia `Memoria` e `Vozes` para outro disco, achado pelo UUID e só se estiver montado; a chave não vai. Cada
  instalação tem um número, e uma instalação nova nunca apaga as cópias da anterior. A volta acontece ao abrir, em `settle()`.
