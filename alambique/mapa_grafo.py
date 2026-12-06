#!/usr/bin/env python3
"""Grafo con gravedad del mapa de ideas (idea del usuario, 6/12/2026). Página /mapa del buscador.

  python3 mapa_grafo.py posturas      # LLM local: cada frase sobre diversificar/concentrar → postura (tabla mapa_posturas)
  python3 mapa_grafo.py grafo         # → datos/mapa_grafo.json (lo sirve server.py en /api/mapa)

Gravedad (todo sale de los datos, nada a mano salvo quién escribió cada libro, que es de los metadatos del archivo):
- persona: masa = veces que la nombran los 22 libros (tabla de entidades `ent`/`ent_men` del buscador);
- libro → persona: tira según cuántas veces la nombra; y fuerte si la escribió o el libro trata de ella;
- libro ↔ libro: según cuántas ideas comparten (mapa_items.grupo);
- libro → tema: los temas que salen en 6+ libros;
- POLOS: la diversificación no es un tema sino dos polos, «Diversificar» y «Concentrar», que se repelen; cada libro tira
  hacia el polo de lo que dice (posturas por frase, con el LLM).
"""
import collections, json, math, re, sqlite3, sys, time, urllib.request
from pathlib import Path
import mapa_ideas as M

H = Path(__file__).parent
OUT = H / "datos" / "mapa_grafo.json"
# Autor de cada libro (metadatos del archivo) y de quién trata, si no es del autor. Nombres como en la tabla de entidades.
AUTOR = {270: "Philip Fisher", 271: "Mary Buffett", 272: "Benjamin Graham", 273: "Aswath Damodaran", 274: "Joel Greenblatt",
         275: "Mark Gavagan", 276: "Jeremy Siegel", 277: "Francisco García Paramés", 278: "Lowell Miller", 279: "David Bahnsen",
         280: "Pat Dorsey", 281: "Kigozi Andrew", 282: "Howard Marks", 283: "William Bernstein", 284: "Kelley Wright",
         285: "Seth Klarman", 286: "Charlie Munger", 287: "Mary Buffett", 289: None, 290: None, 292: "Michael Mauboussin",
         293: "Robert Hagstrom"}
TRATA = {271: "Warren Buffett", 275: "Warren Buffett", 281: "Warren Buffett", 287: "Warren Buffett", 293: "Warren Buffett",
         284: "Geraldine Weiss", 289: "Charlie Munger"}
DIVERS = re.compile(r"diversific|concentra", re.I)
PIDE = """Frase sacada de un libro de inversión:
«{f}»

¿Qué defiende sobre CUÁNTOS valores tener en la cartera? Fíjate en lo que recomienda, no en las palabras que usa.
- "diversificar": repartir es lo prudente; avisa de los peligros de concentrar; recomienda muchos valores, fondos índice,
  repartir por países o activos; atribuye los grandes resultados (o las grandes pérdidas) a no diversificar.
- "concentrar": pocos valores que conoces bien; avisa de que diversificar de más es malo, diluye o es para quien no sabe.
- "ninguna": no habla del número de valores («concentrarse en» un tipo de empresa es elegir, no concentrar la cartera),
  o solo describe sin recomendar.
Piensa primero qué recomienda la frase. Responde SOLO con JSON: {{"postura": "diversificar" | "concentrar" | "ninguna"}}"""


def posturas(c, modelo=M.LLM):
    c.execute("CREATE TABLE IF NOT EXISTS mapa_posturas(item_id INTEGER PRIMARY KEY, postura TEXT, modelo TEXT)")
    hechos = {i for (i,) in c.execute("SELECT item_id FROM mapa_posturas")}
    filas = [(i, t) for i, t in c.execute("SELECT id, texto FROM mapa_items") if DIVERS.search(t) and i not in hechos]
    print(f"{len(filas)} frases por clasificar", flush=True)
    key = (Path.home() / ".omlx_key").read_text().strip()
    esq = {"type": "object", "properties": {"postura": {"type": "string", "enum": ["diversificar", "concentrar", "ninguna"]}},
           "required": ["postura"]}
    for n, (i, t) in enumerate(filas, 1):
        body = {"model": modelo, "temperature": 0, "max_tokens": 3000, "tool_choice": "none", "tools": [],
                "messages": [{"role": "user", "content": PIDE.format(f=t)}],
                "response_format": {"type": "json_schema", "json_schema": {"name": "p", "schema": esq}},
                "chat_template_kwargs": {"enable_thinking": True}}
        req = urllib.request.Request(M.OMLX + "/v1/chat/completions", json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
        with urllib.request.urlopen(req, timeout=300) as r:
            p = json.loads(re.search(r"\{.*\}", json.load(r)["choices"][0]["message"]["content"], re.S).group(0))["postura"]
        c.execute("INSERT OR REPLACE INTO mapa_posturas VALUES(?,?,?)", (i, p, modelo)); c.commit()
        print(f"{n}/{len(filas)} {p:13} {t[:100]}", flush=True)
    print(collections.Counter(p for (p,) in c.execute("SELECT postura FROM mapa_posturas")))


def grafo(c):
    libros = dict(c.execute("SELECT DISTINCT file_id, libro FROM mapa_items"))
    titulos = {f: (json.loads(m or "{}").get("titulo") or libros[f]) for f, m in c.execute("SELECT id, meta FROM files") if f in libros}
    nodes, edges = [], []
    # --- personas: menciones en los 22 libros
    men = collections.defaultdict(lambda: collections.Counter())
    for nom, fid, n in c.execute("""SELECT e.nombre, i.file_id, SUM(m.n) FROM ent e JOIN ent_men m ON m.ent_id=e.id
                                    JOIN items i ON i.id=m.item_id WHERE e.coll='Finanzas' AND e.tipo='persona'
                                    GROUP BY e.id, i.file_id"""):
        if fid in libros:
            men[nom][fid] += n
    personas = set(men) | {a for a in AUTOR.values() if a} | set(TRATA.values())
    for p in sorted(personas):
        tot = sum(men[p].values())
        nodes.append({"id": "p:" + p, "tipo": "persona", "nombre": p, "masa": tot,
                      "libros": sorted(([libros[f], n] for f, n in men[p].items()), key=lambda x: -x[1]),
                      "escribio": [libros[f] for f, a in AUTOR.items() if a == p and f in libros],
                      "trata": [libros[f] for f, a in TRATA.items() if a == p and f in libros]})
    mx = max(max(v.values()) for v in men.values() if v)
    for p in list(men):
        for f, n in men[p].items():
            if n >= 3:
                edges.append({"a": f"b:{f}", "b": "p:" + p, "w": round(math.log1p(n) / math.log1p(mx), 3), "k": "nombra", "n": n})
    for f, a in AUTOR.items():
        if a and f in libros:
            edges.append({"a": f"b:{f}", "b": "p:" + a, "w": 1, "k": "escribió"})
    for f, a in TRATA.items():
        if f in libros:
            edges.append({"a": f"b:{f}", "b": "p:" + a, "w": 0.9, "k": "trata de"})
    # --- libros e ideas compartidas
    G = collections.defaultdict(set)
    nombres = dict(c.execute("SELECT grupo, nombre FROM mapa_grupos WHERE tipo='idea'"))
    for g, fid in c.execute("SELECT grupo, file_id FROM mapa_items WHERE tipo='idea'"):
        G[g].add(fid)
    sets = {f: {g for g, s in G.items() if f in s} for f in libros}
    for f in libros:
        solo = [g for g in sets[f] if len(G[g]) == 1]
        unicas = [t for g, t in c.execute("SELECT grupo, texto FROM mapa_items WHERE tipo='idea' AND file_id=?", (f,))
                  if len(G[g]) == 1]
        nodes.append({"id": f"b:{f}", "tipo": "libro", "nombre": libros[f], "titulo": titulos[f], "autor": AUTOR.get(f),
                      "masa": len(sets[f]), "distintas": len(sets[f]), "solo": len(solo), "unicas": unicas[:400]})
    pares = []
    fs = sorted(libros)
    for i in range(len(fs)):
        for j in range(i + 1, len(fs)):
            n = len(sets[fs[i]] & sets[fs[j]])
            if n:
                pares.append((n, fs[i], fs[j]))
    mx = max(p[0] for p in pares)
    for n, a, b in pares:
        if n >= 4:
            edges.append({"a": f"b:{a}", "b": f"b:{b}", "w": round(n / mx, 3), "k": "comparten", "n": n})
    # --- temas (6+ libros), sin la diversificación, que va en polos
    for g, s in G.items():
        if len(s) >= 6 and g in nombres and not DIVERS.search(nombres[g]):
            frases = [[libros[f], t, ci] for f, t, ci in c.execute(
                "SELECT file_id, texto, cita FROM mapa_items WHERE tipo='idea' AND grupo=? ORDER BY file_id", (g,))]
            nodes.append({"id": f"t:{g}", "tipo": "tema", "nombre": nombres[g], "masa": len(s), "frases": frases})
            for f in s:
                edges.append({"a": f"b:{f}", "b": f"t:{g}", "w": 0.25, "k": "tema"})
    # --- polos
    pos = collections.defaultdict(collections.Counter)
    frases_polo = collections.defaultdict(list)
    for fid, t, p in c.execute("SELECT i.file_id, i.texto, p.postura FROM mapa_posturas p JOIN mapa_items i ON i.id=p.item_id"):
        if p != "ninguna":
            pos[fid][p] += 1
            frases_polo[p].append([libros[fid], t])
    for p, nom in (("diversificar", "Diversificar"), ("concentrar", "Concentrar")):
        nodes.append({"id": "q:" + p, "tipo": "polo", "nombre": nom, "masa": sum(pos[f][p] for f in pos), "frases": frases_polo[p]})
    edges.append({"a": "q:diversificar", "b": "q:concentrar", "w": -1, "k": "se repelen"})
    for f, cnt in pos.items():
        for p, n in cnt.items():
            edges.append({"a": f"b:{f}", "b": "q:" + p, "w": round(min(1, 0.35 + 0.2 * n), 3), "k": "postura", "n": n})
        if cnt["diversificar"] and cnt["concentrar"]:
            pass  # el libro tira de los dos polos: queda en medio, que es lo que dice
    for n in nodes:
        if n["tipo"] == "libro":
            f = int(n["id"][2:])
            n["postura"] = dict(pos.get(f, {}))
    usados = {e["a"] for e in edges} | {e["b"] for e in edges}
    nodes = [n for n in nodes if n["id"] in usados]
    OUT.write_text(json.dumps({"nodes": nodes, "edges": edges, "fecha": time.strftime("%d/%m/%Y")}, ensure_ascii=False))
    print(f"{OUT}: {collections.Counter(n['tipo'] for n in nodes)}, {collections.Counter(e['k'] for e in edges)}")


if __name__ == "__main__":
    c = M.con()
    {"posturas": lambda: posturas(c), "grafo": lambda: grafo(c)}[sys.argv[1]]()
