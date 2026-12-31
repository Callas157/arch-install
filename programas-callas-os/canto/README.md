# Canto

Claude, ChatGPT/Codex, Gemini e Grok na mesma conversa. Quando uma IA chega no limite, fica sem crédito ou sai do ar, a próxima da lista continua de onde parou, com a conversa inteira.

Aplicativo nativo para Linux, escrito em Rust. Não usa navegador nem servidor.

A Central instala, atualiza e remove em **Programas → Canto**. As chaves de API entram em **Ajustes → IAs e chaves**. Conversas e chaves ficam em `~/.local/share/canto` (o arquivo de chaves só é lido pelo seu usuário) e continuam lá se o Canto for removido.

## Desenvolvimento

| Arquivo | O que faz |
| --- | --- |
| `src/providers.rs` | APIs das quatro IAs e tradução dos erros delas |
| `src/engine.rs` | Troca de IA, espera depois do limite e resumo de conversa longa |
| `src/store.rs` | Conversas, projetos, ajustes e chaves em disco |
| `src/app.rs`, `src/view.rs`, `src/theme.rs`, `src/md.rs` | Janela |

```bash
cargo test
```

```bash
python3 empacotar.py
```

O segundo comando compila e refaz `callas-canto.tar.gz`, o arquivo que a Central usa. A versão sai de `Cargo.toml`: mude-a a cada alteração, porque é por ela que a Central sabe que há atualização.

As fontes Noto usam a licença SIL OFL 1.1 (`fontes/OFL.txt`).
