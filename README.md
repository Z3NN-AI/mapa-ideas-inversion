# Mapa de ideas de 22 libros de inversión

**«Creo que este libro ya me lo he leído… y no».** Quien lee muchos libros de inversión acaba teniendo esa sensación,
porque todos repiten las mismas ideas. Este proyecto lo mide. Un modelo de IA local leyó 22 libros clásicos capítulo a
capítulo y sacó sus ideas clave. Después se juntaron las que dicen lo mismo y se montó un grafo de **libros, personas e
ideas**.

**[Abrir el mapa interactivo →](https://z3nn-ai.github.io/mapa-ideas-inversion/)**

![Mapa: Buffett y Graham en el centro, los libros alrededor y las influencias entre personas](img/mapa.png)

Los libros no están en este repositorio. Solo están las ideas resumidas por el modelo y los recuentos.

## Lo que sale

**Graham, más que Buffett.** Lo lógico sería que Benjamin Graham fuera el más nombrado, porque es el maestro de Buffett.
Y así es si se cuenta **en cuántos libros aparece** cada uno:

| Persona | Libros que la nombran | Sin contar los suyos o los que tratan de ella | Menciones |
|---|---|---|---|
| Benjamin Graham | 21 de 22 | 20 | 1.035 |
| Warren Buffett | 20 de 22 | 15 | 1.677 |
| Peter Lynch | 13 | 13 | 108 |
| Charlie Munger | 13 | 11 | 201 |
| Philip Fisher | 11 | 10 | 212 |
| John Bogle | 8 | 8 | 62 |

Buffett gana en menciones, pero 1.261 de sus 1.677 menciones vienen de un solo libro que trata de él (Hagstrom). Hay
cinco libros sobre Buffett. Por eso el mapa da a cada persona el tamaño de la segunda columna. Además, al decir «esta
idea sale en N libros», esos cinco cuentan como **una sola fuente**.

**Las ideas más repetidas:**

| Idea | Libros | Fuentes |
|---|---|---|
| Diferencia entre precio y valor | 17 | 15 |
| La diversificación (a favor *y* en contra) | 14 | 13 |
| La influencia de las emociones en el mercado | 13 | 12 |
| La ventaja competitiva | 12 | 10 |
| La importancia de la disciplina | 12 | 12 |

**¿Ya me lo he leído?** Esto es la parte de las ideas de cada libro que también aparece en algún otro libro de los 22:

- **Los que más repiten:** *Gems from Warren Buffett* (59 %), *Warren Buffett: estrategias…* de Hagstrom (59 %),
  *Lo más importante para invertir con sentido común* de Marks (55 %).
- **Los que más aportan de lo suyo:** *Fundamentos de valoración de empresas* (26 % repetido), *El pequeño libro que
  aún vence al mercado* de Greenblatt (27 %), *La ecuación del éxito* de Mauboussin (34 %).
- Los pares más parecidos son *Buffettología* con el Hagstrom, y los libros de dividendos entre sí (*La mejor inversión*,
  *Los dividendos aún no mienten*, *La tesis de los dividendos crecientes*).

**¿De quién son las ideas de Buffett?** Para cada idea, el modelo leyó su pasaje en el libro y dijo a quién se la
atribuye el texto. A Buffett le atribuyen 302 ideas en 13 libros. De las 101 que salen en varios libros, otros libros
atribuyen también a **Graham el 40 %**, a **Fisher el 22 %** y a **Munger el 20 %**. En total, el **61 %** se atribuye
también a alguno de ellos, y el 39 % solo a Buffett. Con datos sale lo que ya se sabía: Buffett es sobre todo Graham,
con Fisher y Munger encima.

![¿De quién son? Buffett frente a Graham, Fisher y Munger](img/de_quien_son.png)

**Casi todo ya estaba en Graham.** Si se ordena cada libro por el año de su primera edición, **139 de las 302 ideas
repetidas (46 %) aparecen por primera vez en *El inversor inteligente***. Lo mismo pasa con 26 de los 35 grandes temas
(los que salen en 6 o más libros). Fisher (1958) estrena 29; ningún otro libro pasa de 17.

![Línea del tiempo: una fila por tema; casi todas empiezan en Graham, 1949](img/linea_tiempo.png)

**Diversificar o concentrar.** No es un solo tema sino dos posturas opuestas. Por eso el mapa las pone como dos polos que
se repelen, y cada libro tira hacia lo que defiende. Graham pide diversificar (25 frases contra 5). Munger, Fisher y
Hagstrom piden concentrar (0-5, 1-6, 0-5). En total salen 71 frases a favor de diversificar y 42 a favor de concentrar.

## Qué hay en el mapa

- **Nodos:** libros (azul), personas (naranja), temas que salen en 6 o más libros (verde) y los dos polos (rosa).
- **Gravedad:** cada libro se acerca a las personas que nombra, a los 3 libros con los que más ideas comparte y a los
  temas que trata. Graham y Buffett quedan en el centro porque casi todos los libros tiran de ellos.
- **Flechas rojas:** relaciones entre personas: Graham es maestro de Buffett, Fisher influyó en Buffett, Munger es su
  socio, Weiss creó el método de Kelley Wright… Las líneas discontinuas son propuestas que todavía están **a revisar**.
- **Ficha de cada libro:** cuántas ideas distintas tiene, cuántas solo están en él, «si ya has leído X, ya conoces el
  N % de este», qué ideas estrena (las que salen ahí por primera vez y luego repiten otros), a quién atribuye sus
  ideas, y la lista de lo que solo dice ese libro.
- **Ficha de cada persona:** las ideas que le atribuyen los libros y, si es un referente (alguien a quien 3 o más libros
  atribuyen ideas), cuántas comparte con los demás referentes.
- **Tres vistas** (botones de arriba):
  - **Red:** el grafo de libros, personas y temas.
  - **De quién son:** solo personas. El tamaño es el número de ideas que los libros les atribuyen y que salen en varios
    libros. El grosor de la línea entre dos personas es el número de ideas que los libros atribuyen a las dos.
  - **Línea del tiempo:** una fila por tema. Arriba están los libros por año de primera edición. El punto grande marca
    dónde aparece el tema por primera vez y los pequeños, los libros que lo repiten.
- **Enlaces directos:** `#p:Warren Buffett` abre una ficha, `?vista=personas` o `?vista=tiempo` abre una vista y
  `?tab=libros` abre una pestaña.

![Ficha de un libro](img/ficha_libro.png)

## Cómo se hizo (todo local, en un Mac mini M4)

1. **Alambique** ([`alambique/destilar.py`](alambique/destilar.py)). Un LLM local lee cada capítulo y saca las ideas
   clave con una cita literal corta, y también las reglas, criterios y fórmulas. Python **comprueba cada cita contra el
   texto del libro**: se encontraron literalmente el 91 %. Modelo: Gemma 4 26B A4B (4 bits) por oMLX.
2. **Vectores** ([`alambique/mapa_ideas.py`](alambique/mapa_ideas.py)): las 3.031 ideas y las 1.486 reglas se pasan por
   EmbeddingGemma 2. Como todas las frases son de finanzas y en español, se parecen todas (coseno ≈ 0,88). Por eso
   **se resta la media antes de comparar**; sin ese paso sale un único grupo.
3. **Agrupar** por parecido (clustering aglomerativo, coseno). Es solo matemática.
4. **Revisar:** el LLM mira cada grupo con 2 o más libros, separa lo que no dice lo mismo y pone nombre a la idea común.
   Una segunda pasada junta los grupos que habían quedado partidos.
5. **Grafo** ([`alambique/mapa_grafo.py`](alambique/mapa_grafo.py)): menciones de personas por libro, ideas compartidas
   y postura de cada frase sobre la diversificación. Esta última se clasifica con el modelo *pensando*, porque sin
   pensar se guiaba por la palabra «concentración» y acertaba al revés.
6. **De quién es cada idea** ([`alambique/atribuir.py`](alambique/atribuir.py)). Cada idea se busca en su libro: si
   la cita literal aparece, se usa ese pasaje (2.317 casos); si no, el trozo que mejor casa (BM25, 709 casos). Se
   añade el final del trozo anterior, porque el «como decía Graham…» suele ir justo antes. Con eso, el modelo responde a
   quién atribuye el texto la idea: a otra persona, al propio autor o a nadie. Fueron 3.026 llamadas, unas 2,5 horas en
   el Mac mini. Así aparecen personas que el detector de nombres no conocía, como Jason Zweig, John Burr Williams o
   Kahneman.
7. **Exportar** ([`exportar.py`](exportar.py)): de la base local se genera `data/`. En ese paso se quitan las citas
   literales largas y se aplican las correcciones a mano.

Los scripts de `alambique/` forman parte de un buscador RAG local
([buscador-rag-local](https://github.com/Z3NN-AI/buscador-rag-local)) y esperan su base `datos/rag.sqlite` con los
libros ya indexados. Están aquí para que se vea el método. El mapa no los necesita.

## Corregir el mapa a mano

Estos CSV se pueden editar sin volver a pasar el modelo. Después se ejecuta `python3 exportar.py`:

- [`libros_meta.csv`](libros_meta.csv): título corto, autor, año de la primera edición y de la edición leída, y una
  nota. Los años salen del copyright de cada libro.
- [`alias_personas.csv`](alias_personas.csv): respuestas del modelo que hay que traducir a una persona. Por ejemplo,
  «el padre de Kenneth L. Fisher» es Philip Fisher. Si la segunda columna está vacía, la respuesta se descarta.
- [`personas.csv`](personas.csv): relaciones entre personas (`origen,destino,relacion,fuente,nota`). La columna
  `fuente` vale `usuario` (línea continua) o `propuesta` (discontinua, «a revisar»).
- [`temas_fusion.csv`](temas_fusion.csv): temas que el modelo dejó partidos y son el mismo (por ejemplo, «Diferencia
  entre precio y valor» y «Distinción entre precio de mercado y valor intrínseco»).

## Datos

| Archivo | Qué es |
|---|---|
| `data/grafo.json` | Nodos y aristas del mapa |
| `data/ideas.json` | Las 302 ideas que salen en 2 o más libros: lo que dice cada libro, cronología y a quién se atribuyen |
| `data/formulas.json` | Lo mismo para reglas, criterios y fórmulas |
| `data/libros.csv` | Por libro: ideas distintas, cuántas solo están en él y el % repetido |
| `data/parecidos.csv` | Todos los pares de libros: ideas en común, % de cada uno en el otro y Jaccard |
| `data/personas.csv` | Por persona: libros que la nombran (con y sin los suyos) y menciones |

Para verlo en local: `python3 -m http.server` y abrir `http://localhost:8000`.

## Límites

- Las frases son **resúmenes de un modelo**, no citas: pueden simplificar o equivocarse.
- Tras la segunda pasada, algunos grupos son ya **temas** más que ideas idénticas. Por ejemplo, «La diversificación»
  junta «diversifica» y «no diversifiques de más». No se hicieron más pasadas para no mezclar ideas opuestas. Aun así
  quedan algunos duplicados.
- Las menciones de personas salen de un detector de entidades: puede saltarse alguna o contar alguna de más.
- **Atribución:** el modelo solo juzga por el pasaje. Cuando un libro sobre Buffett explica su método sin nombrarlo
  en ese trozo, la idea queda como del autor (Mary Buffett, Hagstrom…). Por eso a Buffett le atribuyen menos ideas de
  las que seguramente son suyas.
- **«Primera vez»** quiere decir entre estos 22 libros. El más antiguo (Graham, 1949) estrena por fuerza todo lo que
  dice, y no están *Security Analysis* (1934) ni las cartas de Buffett. Además, la edición leída de Graham es la de
  1973 con comentarios de Jason Zweig (2003); lo que el modelo atribuye a Zweig cuenta como 2003.
- Son 22 libros concretos, la mayoría ediciones en español. Con otra biblioteca el mapa cambia.

## Licencia

Código bajo licencia MIT. Las ideas resumidas y los recuentos se publican como análisis. Los derechos de los libros son
de sus autores y editoriales; aquí no se incluye su texto.
