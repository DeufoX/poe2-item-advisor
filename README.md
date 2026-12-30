# PoE2 Item Advisor

Passe o mouse num item no Path of Exile 2, clique o **botão lateral do mouse** (ou Ctrl+D) e aparece uma janelinha com:

- **Serve pra sua build?** nota de 0 a 100, comparando mod a mod com o item que o guia do Mobalytics pede naquele slot
- **Quanto vale**: moedas/runas/essências pelo poe.ninja; únicos e raros por anúncios parecidos no trade oficial
- **Substitui alguma das suas armas ou anéis?** compara com cada posição pelo Path of Building, do jeito que o item está
  e com 20% de qualidade + a runa da arma que sai
- **O que fazer**: `USAR / GUARDAR`, `MELHORAR E USAR`, `VOCÊ JÁ USA`, `VENDER NO TRADE`, `DESENCANTAR`, `SALVAGE (bancada)` ou `VENDER NO NPC`
- **Por quê**: ✔ mods que a build quer (com % do alvo e tier), ✘ mods inúteis, • o que está faltando

## Baixar

Em **Releases**, baixe o `PoE2-Item-Advisor.zip`, extraia numa pasta sua (ex.: Documentos) e abra o
`PoE2 Item Advisor.exe`. O passo a passo está no `LEIA-ME.txt`. Depois disso, o texto **atualizar**, embaixo
do menu, baixa e instala as versões novas; config, equipamento e cache ficam como estão.

Ferramenta não oficial, sem ligação com a Grinding Gear Games. `pob_engine/_SimpleGraphic.def.lua` vem do
Path of Building Community (licença MIT). A fonte dos títulos é a Cinzel
(The Cinzel Project Authors, licença SIL OFL 1.1, em `assets/fonts/Cinzel-OFL.txt`).

## Como usar (pelo código)

1. Dê dois cliques em `iniciar.bat` (na primeira vez ele instala o que precisa).
2. No PoE2, use **Tela cheia em janela** (Windowed Fullscreen). Em tela cheia exclusiva a janelinha não aparece por cima.
3. No programa, escolha a **Build** e a **Etapa** (Act 1, Act 2… Endgame) que você está seguindo.
4. No jogo: mouse em cima do item → **botão lateral da frente do mouse** (ou **Ctrl+D**). Dá pra trocar o botão em **Ajustes**. Também funciona se você mesmo apertar **Ctrl+C** no item.

### Recompensas da expedição
Com a lista "Runeshape Combinations" aberta, o mesmo botão lê as opções na tela e mostra qual vale mais
(`rewards.py`: OCR do Windows + preço e volume do poe.ninja). Não clica em nada.

### Monstros de essência e baús
O mesmo botão, com o mouse em cima do monstro preso ou do strongbox, diz se vale jogar uma currency antes de abrir
(`encounters.py`). As chances da Vaal Orb na essência são estimativa da comunidade; para baús o conselho é por regra.

### Itens no chão
O PoE2 não deixa copiar item que está no chão. Nesse caso o programa tira um print na hora do clique e lê
o quadro do item que o jogo mostra (OCR do próprio Windows, não mexe no jogo). Deixe o mouse em cima do
**nome** do item até o quadro aparecer e clique. Por ser leitura de tela, confira os números; no inventário a
leitura é exata. Para desligar: `"read_ground_items": false` no `config.json`.

### A build
O programa lê sozinho os arquivos `.build` que o Mobalytics exporta para o jogo, em
`Documentos\My Games\Path of Exile 2\BuildPlanner`. Para trocar ou atualizar, abra **Ajustes → Pegar build por link…** e cole o link do guia
(ou exporte os arquivos no site e clique em **Recarregar arquivos**).

### Telas (menu da esquerda)
- **Item**: o último item lido, com nota, preço e o porquê.
- **Comprar**: o boneco com o que você usa e a nota de cada peça. Clique numa peça, ajuste defesa, preço e nível e clique
  em **Procurar**: ele pega os anúncios de **compra instantânea** mais baratos com os mods da build e dá nota a cada um.
  **Duplo clique** abre no site só aquele anúncio; aí é clicar no saquinho verde (**Travel to Hideout**).
  Em **Lista do guia** está o que a build pede em cada peça.
- **Ajuda** e **Ajustes**: o tutorial completo; build por link, defesa, botão do mouse, liga e avisos do jogo.
- As molduras e botões (`assets/ui`) são desenho próprio, gerado por `tools/ui_art.py`. As imagens dos itens são do jogo:
  não vêm com o programa, são puxadas na hora (trade e poe2db) e ficam em `cache/icones`.
- **Personagem**: ligue **Registrar equipamento**, abra a tela do personagem no jogo e clique (botão do mouse)
  em cada item que você usa. Preencha as **resistências atuais** que a tela do personagem mostra.
  A partir daí a nota considera o teto de 75% (resistência que passa do teto não vale ponto), avisa se trocar
  um item derruba uma resistência e mostra se o item é melhor ou pior que o seu atual. A busca também procura
  a resistência que falta em cada slot e ignora a que já está no teto ("Considerar meu equipamento").
  Atualize as resistências quando trocar de item ou mudar de ato.
  **Mais fácil: pelo Path of Building (PoE2).** No PoB, use Import/Export Build, faça o login oficial da GGG,
  importe o personagem com "Items" marcado e salve (Ctrl+S). Aqui, em **Personagem**, clique ↻, escolha a
  build e **Usar este personagem**: itens equipados e resistências (já com passivas e penalidade de ato) entram
  sozinhos. Escolha em **"Você está no"** o ato atual: o PoB calcula com a penalidade de Endgame (-60%) por
  padrão, e o programa refaz a conta para o seu ato (e soma as missões de resistência dos atos anteriores).
  **Botão "🔄 Atualizar"**: abre o PoB (se estiver fechado) já na build certa e faz os cliques por você —
  Import/Export Build → Start → Passive Tree and Jewels (confirma) → Items and Skills → Ctrl+S — e fecha
  o PoB. Se houver mais de um PoB aberto, fecha os antigos antes. O **scan** faz essa atualização sozinho antes
  de buscar (opção "Atualizar pelo PoB antes", ao lado de "Considerar meu equipamento"). Leva uns 5 s com o PoB aberto e ~15 s com ele fechado; não mexa no mouse enquanto isso.
  Quem baixa o personagem é o próprio PoB, com o login dele. Se o login do PoB vencer, o programa avisa
  e você clica em "Authorize with Path of Exile" no PoB uma vez.
  **Cálculo do PoB**: com a build do PoB escolhida, o programa roda o cálculo do próprio Path of Building
  (sem abrir a janela, usando o PoB instalado) com a sua árvore, gemas e itens. Cada item copiado ou achado no
  scan é testado no seu personagem: "equipando no lugar de X: DPS +12% · Vida +30 · Res. Frio +20%", e isso entra
  na nota. A habilidade usada para o DPS é a de maior dano (dá pra trocar em "Cálculo do PoB — habilidade
  principal"). As resistências passam a vir desse cálculo, com a penalidade do ato escolhido.
  O programa escolhe sozinho a build do PoB pela **classe** da build do Mobalytics (ex.: Duelist). Se houver
  mais de um personagem da mesma classe, ele pergunta uma vez qual é e só pergunta de novo se aparecer outro.
  Confira com a tela do personagem (tecla C). Quando reimportar e salvar no PoB, o programa recarrega em poucos segundos. O programa nunca vê
  sua senha: o login é feito só no PoB.
- **Gemas da build**: habilidades e suportes da etapa.
- **Bônus da campanha**: ao entrar num mapa com bônus permanente (Espírito, vida, resistência, pontos), um aviso ao
  lado do minimapa diz o que matar ou pegar, o que você ganha e qual opção escolher (do guia ou a mais usada).

Todas as buscas usam só anúncios de **compra instantânea** (os que têm o botão Travel to Hideout).
Para incluir também os "In Person", mude `trade_status` para `available` no `config.json`.

## Ajustes (`config.json`, criado na primeira execução)
| chave | padrão | o que faz |
|---|---|---|
| `league` | Conquerors of Wraeclast | liga do preço (dá pra mudar na tela) |
| `hotkey` | `ctrl+d` | atalho |
| `mouse_button` | `x2` | botão do mouse: `x2` lateral da frente, `x` lateral de trás, `middle` rodinha, vazio = nenhum |
| `sell_threshold_exalted` | 5 | a partir de quantos Exalted vale anunciar no trade |
| `good_score` | 55 | nota mínima para "USAR / GUARDAR" |
| `overlay_seconds` | 25 | tempo até a janelinha sumir (0 = só fecha no botão) |
| `only_when_game_focused` | true | o Ctrl+D só age com o PoE2 em foco |

## Limitações
- O preço de raros é uma **estimativa** (mediana dos anúncios mais baratos com mods parecidos). Para itens
  caros, confira no botão **Abrir no trade**.
- O site do trade limita buscas (~5 a cada 10 s). Se aparecer "limite atingido", espere alguns segundos.
- A nota compara com os mods que o guia lista; ela não calcula DPS como o Path of Building.
- Se o PoE2 estiver rodando como administrador, o atalho só funciona abrindo este programa como administrador também.
- O atalho manda uma única tecla (Ctrl+Alt+C) por aperto, como as ferramentas de preço populares (Exiled Exchange 2). Use por sua conta.

## Teste sem o jogo
```
.venv\Scripts\python teste_itens.py --preco
```

## Gerar o .exe para outra pessoa

Rode `build_exe.bat "<pasta de saída>" "<pasta temporária>"`. A pasta `PoE2 Item Advisor` gerada tem o
`PoE2 Item Advisor.exe` (com o ícone do orbe) e a pasta `_internal`; junte o `LEIA-ME.txt` (texto de `tutorial.py`)
e compacte. Cada cópia guarda config, cache e equipamento na própria pasta. O cálculo do PoB roda pelo próprio .exe
(`--pob-worker`) e precisa do Path of Building (PoE2) instalado na máquina.

## Recursos de dinheiro (dez/2026)

- `flips.py` / `tab_flip.py`: revenda (diferença entre o preço em Exalted e em Divine na Casa de Câmbio, pelo
  poe.ninja, sem login; únicos baratos pelo trade). O câmbio em lote do site do trade passou a exigir login.
- `economy.py` / `tab_economy.py`: valores do poe.ninja e histórico próprio do câmbio (`cache/cambio_historico.json`).
- `loot_filter.py` / `tab_filter.py`: gera, em `Documents\My Games\Path of Exile 2`, `PoE2 Advisor.filter` (destaques +
  filtro escolhido no jogo, lido de `poe2_production_Config.ini`, sem esconder currency) e
  `PoE2 Advisor - <Classe>.filter` (o mesmo, escondendo o equipamento fraco para a classe da build).
- `client_log.py` / `tab_session.py`: lê `Client.txt` (áreas, mapas, mortes, nível) — ganho por hora e "Seguir o jogo".
- `guide_fetch.py`: build pelo link. Lê a página do Mobalytics e gera os `.build`; se o site só aceitar navegador, abre o
  guia e pega o arquivo da pasta Downloads. Guarda cópia dos arquivos antigos e mantém as joias (`advisor_jewels`).
- `craft_coach.py`: avaliador de craft da janelinha. Mede cada família de mods no PoB e simula as currencies até o fim;
  compara o custo por acerto de continuar com o de começar outra base branca. Todas as famílias têm a mesma chance.
- `craft_jewel.py`: as regras do craft de joia (2 + 2 mods, Liquid Emotions, Cranium) e em qual espaço ela entraria.
- `craft.finish_cost`: custo para completar o craft (moedas no preço do poe.ninja).

## Publicar uma versão nova

1. Mude `VERSION` em `version.py` e escreva as novidades em `NOTAS.md`.
2. Faça o commit e crie a tag: `git tag v1.2.0` e `git push origin main v1.2.0`.
3. O GitHub Actions (`.github/workflows/release.yml`) gera o .exe, testa se abre e publica o Release. O botão
   **Atualizar programa** de cada cópia passa a achar essa versão (`updater.py` confere o SHA-256 antes de trocar).
