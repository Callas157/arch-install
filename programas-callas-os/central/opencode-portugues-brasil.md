# OpenCode em Português (Brasil) com ditado local

A opção **OpenCode** da página Programas instala, no perfil da pessoa, a janela oficial do OpenCode e os arquivos que precisam ser da mesma versão. Não substitui `/usr/bin/opencode-desktop` nem altera o pacote do gerenciador do sistema.

## Versões e fontes fixadas

- OpenCode Desktop `v2.6.7`: `opencode-desktop-linux-amd64.deb`, do GitHub oficial `anomalyco/opencode`; SHA-256 `f328f3c9c6653a03705f5e2eb962e98198183f3320816abe133cd9c8b94b0d0e`.
- Hex `v3.9.1`: executável Linux x86-64 oficial e instalador oficial do mesmo tag. O executável e o script são conferidos por SHA-256 antes de instalar.
- Modelo selecionado: **Cohere Transcribe 2**, GGUF Q8_0, cerca de **2,35 GB**, baixado pelo próprio Hex, que verifica a revisão e a integridade. O idioma escolhido é `pt`. O processamento do áudio é local depois do download.

O Cohere Transcribe 2 é a opção multilíngue de maior capacidade no catálogo dessa versão do Hex que aceita português e detecção automática de idioma. O resultado público citado pelo Hex é uma média de 4,31% no conjunto FLEURS de 14 idiomas; não é uma medição exclusiva de português brasileiro nem uma garantia de qualidade em qualquer gravação.

## Layout e idioma

A Central instala os quatro componentes correspondentes em `~/.local/lib/opencode-desktop/`:

- `opencode-desktop` — janela;
- `opencode-cli` e `opencode-cli.version` — auxiliar correspondente à janela;
- `i18n/` — traduções oficiais da mesma versão, incluindo `br.txt` e `br.spans`.

O atalho `~/.local/share/applications/ai.opencode.desktop.desktop` aponta para a janela local e pode substituir o atalho do pacote do sistema no KDE. Um atalho preexistente só é adotado se já apontar para esse mesmo executável; outro atalho não é sobrescrito.

A interface usa o locale **`br`** (não `pt-BR`) em `~/.local/share/rune-opencode.stable/opencode.sqlite`, tabela `state`, registro `opencode.global.dat/language`. A instalação recusa atualizar os arquivos e o banco enquanto a janela estiver aberta. Conversas e demais preferências não são alteradas.

O Hex instala seu aplicativo e serviço da sessão usando o instalador oficial verificado, mas o início automático com o sistema é desligado. O atalho do OpenCode inicia o Hex em segundo plano; ele mostra o ícone da bandeja enquanto houver uma janela do OpenCode aberta e fecha quando a última janela fecha. O Callas OS Update também migra instalações existentes para esse comportamento. **Alt+Espaço** inicia o ditado e insere o texto no campo ativo, inclusive no OpenCode; não é um botão dentro da janela do OpenCode. O modelo fica em `~/.local/share/hex/models/`. A instalação não sobrescreve um Hex já instalado nesse caminho. A remoção do OpenCode remove junto esse Hex: programa, atalho, serviço e início automático. O modelo de voz, as configurações do Hex e as conversas do OpenCode ficam guardados. Um Hex instalado em outro caminho não é apagado.

## Requisitos e validação

Esta distribuição da Central oferece o pacote x86-64. O Hex oficial exige processador x86-64-v3/AVX2, Vulkan funcional e bibliotecas de áudio/gráficas presentes no sistema; o recurso de colar texto também depende dos auxiliares Wayland apropriados ao compositor. O instalador não instala dependências de sistema nem altera kernel, headers ou NVIDIA. Se o Hex não puder iniciar ou o modelo não concluir o download, a Central mostra a falha e a opção Atualizar OpenCode pode retomar a instalação.

O repositório contém apenas o instalador/integrador e este guia, nunca o `.deb`, executáveis ou o modelo. Os hashes são os publicados nos assets oficiais do GitHub para os binários e o script; o próprio Hex valida o modelo baixado.
