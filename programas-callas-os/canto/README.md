# Central IA

Antes se chamava Canto: a pasta, o programa (`callas-canto`) e os dados continuam com o nome antigo para não perder nada de quem já usa.

Claude, ChatGPT/Codex, Gemini, Grok e GitHub Copilot na mesma conversa. Quando uma IA chega no limite, fica sem crédito ou sai do ar, a próxima da lista continua de onde parou, com a conversa inteira. Ao colar o que o Copiar do Histórico da Central leva de uma atualização, ela mostra qual IA a fez e deixa escolher quem corrige.

Aplicativo nativo para Linux, escrito em Rust. Não usa navegador nem servidor.

A Central instala, atualiza e remove em **Programas → Central IA**. As chaves de API entram em **Ajustes → IAs e chaves**. O GitHub Copilot não usa chave: **Entrar com o GitHub** abre o navegador para confirmar e, na primeira vez, baixa o programa oficial dele (190 MB). Conversas e chaves ficam em `~/.local/share/canto` (o arquivo de chaves só é lido pelo seu usuário) e continuam lá se ela for removida.

## No computador

Qualquer uma das IAs pode executar comandos, criar e editar arquivos e usar o git. O botão ao lado do clipe, ou **Ajustes → Computador**, escolhe entre **Acesso total**, **Perguntar antes** (o padrão) e **Só conversar**. Comandos de administrador passam pela janela de senha do sistema. Se uma IA cai no meio do trabalho, a próxima continua do que já foi feito.

- **GitHub**: com uma chave em **Ajustes → Computador**, as IAs baixam e enviam repositórios. A chave fica em `github.json`, só vale para o github.com e é apagada de tudo o que é mostrado à IA. Cada projeto pode ter a sua pasta de trabalho.
- **Repositório do projeto**: escolha um na lista, e todas as conversas do projeto trabalham e enviam só para ele. O aplicativo baixa sozinho.
- **Tela do projeto**: a conversa fica no meio. Na direita, a aba Threads lista as conversas (e abre ali mesmo) e Contexto guarda repositório, pasta, instruções e arquivos. O menu abre com "Começar com" cada IA, e a escolha vale para a conversa nova. Conversa do projeto não aparece em Recentes.
- **Ditado**: o microfone do campo de mensagem (ou Ctrl+D) vira texto com o Whisper, no próprio computador e com qualquer IA, escrevendo enquanto você fala. A primeira leitura aparece na hora; só a palavra do fim espera repetir. **Parar** deixa o texto no campo e **Enviar** (ou Enter) manda na hora. O primeiro uso baixa 190 MB. Precisa de processador com AVX2 (de 2013 para cá).
- **Plugins**: na lateral, escolha a IA e instale. Cada plugin ensina habilidades só para ela e usa a chave de API que já está nos Ajustes.
- **Biblioteca**: reúne as imagens e os arquivos das conversas e o que as IAs criaram.
- **Limite de uso**: o círculo ao lado do modelo mostra o limite informado pela IA, quando zera e o uso do dia e da semana.
- **Atualização**: em **Ajustes → Geral**, ou pedindo à IA, a Central IA instala a versão publicada aqui ou uma que ela mesma compilou. A anterior fica em `~/.local/share/callas-canto/callas-canto.anterior`. A Central só troca a Central IA por uma versão mais nova.

## Desenvolvimento

| Arquivo | O que faz |
| --- | --- |
| `src/providers.rs` | APIs das IAs com chave e tradução dos erros delas |
| `src/copilot.rs` | GitHub Copilot, pelo programa oficial dele |
| `src/engine.rs` | Troca de IA, espera depois do limite e resumo de conversa longa |
| `src/tools.rs` | O que as IAs podem fazer no computador |
| `src/plugins.rs`, `plugins.json` | Plugins e o catálogo deles |
| `src/voice.rs` | Gravação e ditado |
| `src/update.rs` | Atualização do próprio aplicativo |
| `src/store.rs` | Conversas, projetos, ajustes e chaves em disco |
| `src/app.rs`, `src/view.rs`, `src/theme.rs`, `src/md.rs` | Janela |

Para compilar é preciso ter Rust, cmake e clang, por causa do Whisper.

```bash
cargo test
```

Com `CANTO_VOZ` (modelo) e `CANTO_FALA` (áudio cru, 16 kHz, mono, dizendo "projeto" e "GitHub"), o teste do ditado usa o Whisper de verdade.

```bash
python3 empacotar.py
```

O segundo comando compila e refaz `callas-canto.tar.gz`, o arquivo que a Central usa. A versão sai de `Cargo.toml`: mude-a a cada alteração, porque é por ela que a Central sabe que há atualização.

As fontes Noto usam a licença SIL OFL 1.1 (`fontes/OFL.txt`).
