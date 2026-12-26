# Compatibilidade do Callas OS Update

O botão Callas OS Update deve buscar a entrega atual diretamente, mesmo quando a versão instalada ficou várias releases atrás. Não introduza dependência de execução das releases intermediárias nem listas fixas de arquivos que obriguem o cliente antigo a conhecer todos os auxiliares futuros.

## Contratos obrigatórios

- Resolver uma referência imutável e verificar todos os arquivos pelo mesmo commit. O lançador histórico pode preparar uma lista antiga; o estágio atual deve completá-la antes de aplicar alterações. Preserve URLs e pontos de entrada compatíveis existentes.
- Tratar dados instalados como entradas de migração, incluindo variações válidas de sintaxe. Não presumir que sejam idênticos ao template do instalador atual. Não executar arquivos de configuração para descobrir parâmetros: leia-os e preserve argumentos, UUIDs, caminhos e dados pessoais.
- Verificar antes de alterar. A atualização visual do boot não pode reescrever argumentos ou descartar microcódigo. Só substituir grub.cfg após validar o candidato; manter backup das entradas e marcador de retomada em falhas parciais.
- Manter checkpoints por conteúdo, opções removidas/restauradas, estado pendente e identidade incompleta em falhas. Não remover essas proteções para anunciar sucesso.
- Preservar o escopo de aplicativos/configurações: nunca atualizar kernel, headers ou NVIDIA como forma de resolver uma migração. Uma dependência protegida ou corrupção real deve continuar interrompendo a operação com diagnóstico, em vez de forçar alterações.
- Brave Origin continua padrão apenas na instalação limpa. Em máquinas existentes, os navegadores são escolhas da pessoa e a oferta da Central não equivale a instalação automática.

## Atualização da Central sem senha

Por pedido do usuário em 2026-12-26, uma versão que muda só `CENTRAL_FILES` (em `callas-update-gui.py`) entra no perfil da pessoa, em `~/.local/share/callas-os/central`, sem administrador. Qualquer outro arquivo de `FILES` ou de `assets/` que tenha mudado desde o commit instalado leva ao Callas OS Update completo. A cópia do perfil só abre enquanto for mais nova que a do sistema, e nada dela é executado como administrador: `callas-extras.py`, que usa sudo, continua sendo o arquivo do sistema.

No mesmo dia ele pediu a permissão total: no Callas OS, nada feito pela Central pede senha, inclusive o Callas OS Update. A liberação fica em `/etc/sudoers.d/20-callas-security`, escrito por `callas-security.sh` (`CALLAS_CENTRAL`), e cobre só os auxiliares do sistema com os argumentos que a Central usa. Regras:

- Operação nova com administrador precisa de uma linha em `CALLAS_CENTRAL` e de um caso em `tests/test_central_without_password.py`. Sem isso, ela volta a pedir senha.
- Nunca liberar `pacman`, um shell ou o Python soltos, nem um arquivo que a pessoa possa alterar: isso daria administrador a qualquer programa. Use um auxiliar em `/usr/local/libexec` ou uma opção `--root-` de `callas-extras.py` que confira o que recebe.
- Textos que anunciam a senha usam `PASSWORD_NOTE` (janela) ou `password()` (extras), vazios no Callas OS. Nas outras distribuições a senha continua.

## Casos históricos e validação

`tests/fixtures/historical-release-files.json` preserva listas reais de arquivos dos lançadores 3.2.2, 3.7.0, 3.9.0 e 3.10.0 com seus commits de origem. `test_stage_compatibility.py` prepara o estágio atual a partir delas e confere download pelo mesmo commit e reaplicação sem downloads repetidos. Preserve esses casos quando adicionar auxiliares.

`test_boot_theme.py` cobre formatos válidos de entradas, incluindo microcódigo Intel/AMD, tabulação, caminhos, comandos EFI, comentários, aspas e CRLF. `test_boot_migration_integration.py` executa o bloco real do Update com boot temporário, incluindo falha e retomada sem sobrescrever a configuração anterior. `test_kernel_check.py` verifica a aceitação coerente dos caminhos citados na etapa final. Esses testes não executam boot ou atualização de pacotes reais.

Uma máquina sem atualizar por muito tempo deve continuar encontrando o protocolo de entrega e as migrações mantidas. Não prometa compatibilidade irrestrita com configurações desconhecidas ou corrompidas, indisponibilidade externa ou qualquer combinação de pacotes: diagnostique a condição real, adicione uma regressão e preserve o sistema enquanto corrige a incompatibilidade.
