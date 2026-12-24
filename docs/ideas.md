# Ideias guardadas

Sugestões avaliadas e ainda não executadas. Nada aqui existe no código.

---

## Caixa girando (WebP animado)

**Situação:** adiada em 2026-12, depois de um mockup aprovado visualmente.

**Proposta:** um comando separado, `box3d spin`, para gerar só os jogos em destaque. O `render`
continua como está.

### Variantes testadas (616x671, capa de teste)

| | Balanço (recomendado) | Giro 360° |
|---|---|---|
| Movimento | 30° ± 22° (senoide), frente e lombada | Volta completa, cerca de 3,4 s |
| Quadros (70 ms cada) | 40 | 48 |
| Tamanho | 1,1 MB | 787 KB |
| Verso | Nunca aparece | Precisa de arte de contracapa, que o projeto não tem |

### Como o mockup foi feito

- Caixa de 6 faces com medidas fixas (0,705 x 1,0 x 0,135), câmera 9° acima e a 3,4 alturas de
  distância. Na versão final, as medidas viriam do perfil.
- Para um vértice `(x, y, z)` e ângulo `a`, com inclinação `t` e distância `d`:

  ```
  X  = x·cos a + z·sin a          Z  = −x·sin a + z·cos a
  Y  = y·cos t − Z·sin t          Z' = Z·cos t + y·sin t
  tela = (X, −Y) · d / (d − Z')
  ```

- Cada face visível passa por `engine.perspective.warp()`. A lombada vem de `build_spine()`, o
  título de `render_title()`, a sombra e o reflexo de `add_ground()`.
- Um polígono escuro atrás das faces esconde a emenda entre elas.
- O Wand grava a animação com `image.sequence`, `delay`, `dispose = "background"` e `loop = 0`.
  Só foi testado no ImageMagick 6.9; falta conferir no 7 e no executável.

### Limites conhecidos

- **O estojo do perfil não aparece.** `template.png` é uma imagem de um ângulo só e não pode ser
  girada; a caixa vira um bloco liso, com luz e brilho simulados.
- **É pesado para lote:** cerca de 15 s por jogo com 4 threads, sem otimização. Mil jogos dariam
  perto de 4 horas e 1 GB.

### Decisões em aberto

1. Balanço, giro ou os dois? O giro depende de imagens de contracapa.
2. O bloco liso serve, ou é preciso simular o plástico do estojo?

---

## Outras ideias, sem protótipo

| Ideia | Ganho | Esforço |
|---|---|---|
| Aparar bordas (`--trim`) | Remove margens de capas escaneadas | Baixo |
| Nomes completos no título da lombada | `kof98.png` vira "The King of Fighters 98", lendo `gamelist.xml` ou um DAT do MAME | Médio |
| Lombada com a cor dominante da capa | Alternativa ao fundo borrado | Baixo |
| Vários tamanhos por render | Miniatura e imagem grande de uma vez | Baixo |
| AVIF e perfis de cor (ICC) | Arquivos menores e cores certas em capas CMYK | Médio |
