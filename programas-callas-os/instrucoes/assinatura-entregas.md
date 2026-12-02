# Entregas assinadas do Callas OS

O manifesto contém o SHA completo do commit e os hashes SHA-256 dos arquivos. A chave privada fica sob custódia do mantenedor. Distribua a chave pública e confirme sua impressão digital por um canal independente do repositório.

## Publicar a assinatura

Use uma cópia conferida do repositório, com a chave de assinatura disponível no GnuPG. Substitua `IMPRESSAO_DIGITAL` pelo identificador completo da chave do projeto.

```bash
set -euo pipefail
ref=$(git rev-parse HEAD)
pasta=$(mktemp -d)
trap 'rm -rf -- "$pasta"' EXIT
manifesto="$pasta/callas-manifest.json"
python programas-callas-os/atualizador/callas-release.py --make-manifest "$ref" "$manifesto"
gpg --local-user IMPRESSAO_DIGITAL --detach-sign "$manifesto"
gpg --export IMPRESSAO_DIGITAL > "$pasta/release-keyring.gpg"
git show "$ref:instalar-arch.sh" > "$pasta/instalar-arch.sh"

arvore=$(
  for nome in callas-manifest.json callas-manifest.json.sig release-keyring.gpg instalar-arch.sh; do
    objeto=$(git hash-object -w "$pasta/$nome")
    printf '100644 blob %s\t%s\n' "$objeto" "$nome"
  done | git mktree
)
assinatura=$(printf 'Manifesto OpenPGP do Callas OS para %s\n' "$ref" |
  git commit-tree "$arvore" -p "$ref")
git push --atomic origin "$ref:refs/heads/main" \
  "$assinatura:refs/tags/callas-assinatura-$ref"
```

A tag `callas-assinatura-<SHA completo>` publica os arquivos da assinatura de uma revisão. Use o mesmo push para publicar a revisão e sua tag. Uma revisão sem assinatura fica indisponível para instalações que exigem a chave.

## Ativar a verificação

Em sistemas existentes, atualize primeiro para uma versão que contenha o novo verificador e confirme que a revisão de destino já tem os dois arquivos assinados. Instale o chaveiro público verificado em `/etc/callas-os/release-keyring.gpg`, como root, com modo 0644. Use uma exportação binária do GnuPG contendo apenas as chaves autorizadas. O Update passará a exigir a assinatura antes de aplicar os arquivos.

Na ISO, instale o mesmo chaveiro antes de executar o instalador. Baixe o instalador, `callas-manifest.json` e `callas-manifest.json.sig` da tag `callas-assinatura-<SHA completo>` no repositório. Antes de executar o primeiro script, verifique localmente os três arquivos:

```bash
export CALLAS_ASSET_REF='SHA_COMPLETO_DA_ENTREGA'
home_gpg=$(mktemp -d)
gpg --no-options --batch --homedir "$home_gpg" --no-default-keyring \
  --keyring /etc/callas-os/release-keyring.gpg --no-auto-key-retrieve \
  --trust-model always --verify callas-manifest.json.sig callas-manifest.json &&
python - <<'PY'
import hashlib
import json
import os
from pathlib import Path

manifest = json.loads(Path('callas-manifest.json').read_bytes())
if (manifest['commit'] != os.environ['CALLAS_ASSET_REF'] or
        hashlib.sha256(Path('instalar-arch.sh').read_bytes()).hexdigest()
        != manifest['sha256']['instalar-arch.sh']):
    raise SystemExit('Instalador fora da entrega assinada.')
PY
```

Execute `bash ./instalar-arch.sh` depois que a verificação terminar com sucesso. O instalador verifica os auxiliares e assets e copia o chaveiro público para o novo sistema. Sem chaveiro local, instalações existentes continuam usando a verificação do commit e dos blobs do GitHub.
