# Ultron

Assistente de voz com aplicativo próprio, feito em 2026-12-29 a pedido do usuário. O plano para ele mexer nos aplicativos, responder no Discord e aparecer a IA local no menu Usando está em `AGENTS.md`. Não comece esse plano sem o Callas pedir a fase. Usa o código do
[OpenUltron](https://github.com/codeWithNitish01/OpenUltron) (licença Apache 2.0, só para Windows), commit `a0a112fea928fd486051dd5a2f3d97886caa6201`,
**sem alterações**. O pacote leva a licença e o aviso dele em `app/openultron`.

- `app/callas_ultron`: o que é nosso. Importa o cérebro do OpenUltron e ajusta por cima o português, o som, a tela, os programas
  e os arquivos do Linux. Um processo só, sem servidor nem porta aberta.
- `app/requirements.txt`: bibliotecas com versão e SHA-256 fixos, para Python 3.12 em x86_64 (o uv baixa este Python).
- `empacotar.py` gera `callas-ultron.tar.gz`, o que a Central instala. Rode depois de qualquer mudança em `app`.
- Para publicar uma versão nova, aumente `VERSION` em `app/callas_ultron/__init__.py` e gere o pacote de novo. Quem já o tem vê
  o botão Atualizar.
- As chaves das IAs ficam só em `~/.config/callas-ultron/cloud-keys.env`, digitadas na janela. Nunca vêm para o repositório.
- `ias.py`: as IAs gratuitas (NVIDIA, Groq, Gemini e OpenRouter) e a troca sozinha quando uma chega no limite, cai ou recusa a chave.
  O Claude fica de fora, por decisão do Callas. Limites conferidos em 2026-12-29; eles mudam, e por isso o código segue o que cada
  resposta diz, sem contar pedidos. Nos testes, `ULTRON_API_BASE` e `ULTRON_BASE_GROQ` (`_GEMINI`, `_OPENROUTER`) trocam o endereço.
- `local.py`: a IA deste computador, baixada só quando a pessoa pede. O motor é o llama.cpp (MIT) do conda-forge, com cada arquivo
  preso por SHA-256 em `motor-local.txt`; o modelo é o Qwen3.5-4B (Apache 2.0). Responde o papo e os pedidos simples, e tudo quando
  não há outra. Só atende neste computador, com uma senha nova a cada vez. Sai da placa de vídeo com jogo pesado aberto ou depois de
  15 minutos parada: não mexer nisso sem conferir os jogos do Callas.
- A imitação de voz usa o Chatterbox (licença MIT), baixado à parte quando a pessoa pede. Ele marca o áudio, de forma que não se
  ouve, como feito por IA: não tirar essa marca.
- A voz da pessoa no microfone: `microfone.py` cria o "Microfone do Ultron" só enquanto é preciso e o desfaz ao fechar. Os efeitos
  (`efeitos.py`) são contas nossas. A voz de um áudio usa o [Seed-VC](https://github.com/Plachtaa/seed-vc) (GPL-3.0, commit
  `51383efd921027683c89e5348211d93ff12ac2a8`), baixado do projeto original quando a pessoa pede; `trocador.py` segue o laço dele e por
  isso também é GPL-3.0. Precisa de placa NVIDIA. O pedido é feito na hora, sem perguntas (decisão do Callas); o menu
  de vozes lembra que é só com a voz de quem deixou.
- Na call (`chamada.py`) ele se apresenta como IA e só conversa: quem está lá não alcança ferramenta, arquivo nem dado do computador.
  Não ligar ferramentas ali.
- Tudo dele fica em `Documentos/Ultron` (pedido do Callas): `Memoria`, `Vozes`, `Programa`, `Reconhecimento-de-voz`, `Troca-de-voz`,
  `IA-local` e `Registros`. Fora dela só as chaves e o endereço da pasta, em `~/.config/callas-ultron`, para elas não irem junto numa cópia. Remover
  o Ultron pela Central mantém `Memoria` e `Vozes`.
- `baixados.py` mede o que o Ultron baixa e conta para a Central, que mostra no Histórico. A instalação pela Central também o usa.
- `copia.py`: todo dia copia `Memoria` e `Vozes` para outro disco, achado pelo UUID e só se estiver montado; as chaves não vão. Cada
  instalação tem um número, e uma instalação nova nunca apaga as cópias da anterior. A volta acontece ao abrir, em `settle()`.
- `topo.py` e `topo.qml`: a janelinha no topo do monitor principal, com ondas que seguem a voz. O KWin a desenha, como o Relógio nos
  Jogos: fica por cima da tela cheia, sem foco e com o clique passando para o jogo. Fechada, só um pedido fica em espera no D-Bus;
  aberta, desenha a 30 quadros. O custo em FPS em um jogo real ainda não foi medido.
- `amostra.py` escolhe os melhores quinze segundos de fala de um áudio, de um vídeo ou da call e avisa se há barulho ou mais de uma voz.
  A cópia pela call (`Call.copy`) ouve só o som do Discord, não fala nada ali e guarda só a amostra: o resto da gravação é apagado.
- `notas.py`: depois da conversa, anota na memória gostos e correções da pessoa, só das falas dela (nunca call, tela ou arquivo), sem
  senha, número ou assunto íntimo. No máximo 20 notas; "para de anotar" desliga.
- A foto da tela vai só para a IA deste computador (`local.look`, com o mmproj do Qwen3.5). Quem está na nuvem recebe o texto.
- `controle.py`: mouse e teclado pelo `/dev/uinput`, só a pedido da pessoa; enviar, comprar e apagar pedem um sim.
