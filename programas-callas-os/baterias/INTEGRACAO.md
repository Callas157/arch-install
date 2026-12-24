# Callas Baterias (retirado)

O Callas Periféricos ocupa o lugar do Callas Baterias e do Solaar desde a versão 3.61.0. O código antigo está no histórico do Git.

**Não apague `callas-baterias-install.py` nem `callas-baterias.tar.gz`.** Os atualizadores já instalados, da 3.5.0 à 3.60.0, baixam uma lista fixa com esses dois caminhos e param com erro se um deles faltar no GitHub. Os dois existem só por isso: o primeiro apenas avisa da troca e o segundo está vazio. Nenhum é usado pela entrega atual.

## A troca no Callas OS

`callas-security.sh` chama `callas-extras.py --root-callas-os USUARIO` na instalação limpa (`--installation`) e no Callas OS Update (`--config-update`), com o mesmo pacote oferecido pela Central.

1. Instala o Callas Periféricos no perfil da pessoa. Uma versão igual já aberta não é reiniciada.
2. Só depois encerra o Callas Baterias e apaga serviço, atalhos, regra e o ajuste do painel. Sem Plasma aberto, o ajuste do painel sai no próximo login.
3. Fecha o Solaar. O pacote sai na etapa `apps` pelo catálogo, uma única vez (`once`): quem instalar o Solaar de novo fica com ele. A regra `59-callas-logitech-hidraw.rules` fica se houver Solaar em Flatpak.
4. Outros perfis do computador que usavam o Callas Baterias recebem a mesma troca.

São respeitados: quem removeu o Callas Periféricos pela Central (não volta sozinho), quem tinha desligado o início do Callas Baterias (o novo é instalado sem iniciar com o sistema), macros e preferências. Se a instalação falhar, os programas anteriores ficam.
