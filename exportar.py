#!/usr/bin/env python3
"""Genera los datos públicos del mapa (carpeta data/) a partir de la base local del alambique.

    python3 exportar.py [ruta/a/rag.sqlite] [ruta/a/mapa_grafo.json]

Por defecto lee ../RAG_test/datos/rag.sqlite y ../RAG_test/datos/mapa_grafo.json, SOLO en lectura.
Los libros no salen de tu ordenador: aquí solo llegan las ideas resumidas por el modelo (sin citas largas
literales), quién nombra a quién y cuántas ideas comparten los libros.

Se pueden corregir a mano, sin volver a pasar el modelo:
- personas.csv      relaciones entre personas (maestro de, socio de, influyó en…)
- temas_fusion.csv  temas que el modelo dejó partidos y son el mismo
"""
import collections, csv, json, re, sqlite3, sys, time
from pathlib import Path

H = Path(__file__).parent
SRC = H.parent / "RAG_test" / "datos"
DB = Path(sys.argv[1]) if len(sys.argv) > 1 else SRC / "rag.sqlite"
GRAFO = Path(sys.argv[2]) if len(sys.argv) > 2 else SRC / "mapa_grafo.json"
OUT = H / "data"

# Título corto para el mapa (id del libro en la base → título)
CORTO = {270: "Acciones ordinarias y beneficios extraordinarios", 271: "Buffettología",
         272: "El inversor inteligente", 273: "El pequeño libro de la valoración de empresas",
         274: "El pequeño libro que aún vence al mercado", 275: "Gems from Warren Buffett",
         276: "Guía para invertir a largo plazo", 277: "Invirtiendo a largo plazo",
         278: "La mejor inversión", 279: "La tesis de los dividendos crecientes",
         280: "Las cinco reglas para invertir en acciones con éxito",
         281: "Lecciones de las cartas de Warren Buffett", 282: "Lo más importante para invertir con sentido común",
         283: "Los cuatro pilares de la inversión", 284: "Los dividendos aún no mienten",
         285: "Margen de seguridad", 286: "Poor Charlie's Almanack", 287: "Warren Buffett y la interpretación de estados financieros",
         289: "Charlie Munger: The Art of Stock Picking", 290: "Fundamentos de valoración de empresas",
         292: "La ecuación del éxito", 293: "Warren Buffett: estrategias del inversor que convirtió 100 dólares en 14 millones"}
SOBRE_BUFFETT = {271, 275, 281, 287, 293}  # cuentan como UNA fuente al decir «lo dicen N libros»
DIVERS = re.compile(r"diversific|concentra", re.I)
TEMA_MIN = 6  # un tema entra en el grafo si sale en 6+ libros


def limpiar(t):
    """Quita las citas literales largas (≥ 60 caracteres) y las marcas de comprobación del alambique."""
    if not t:
        return t
    t = re.sub(r"\s*[:—–-]?\s*«[^»]{60,}»\s*(✓|⚠[^.;]*)?", "", t)
    t = re.sub(r"\s*(✓|⚠ cita no encontrada)", "", t)
    t = re.sub(r"\s+", " ", t).strip(" :—–-")
    return t + ("" if t.endswith((".", "?", "!", "»", ")")) else "")


def main():
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    base = json.loads(GRAFO.read_text())
    fusion = {(r["tipo"], r["nombre_original"]): r["juntar_en"] for r in csv.DictReader(open(H / "temas_fusion.csv"))}
    libro_largo = {int(n["id"][2:]): n for n in base["nodes"] if n["tipo"] == "libro"}
    nombre_a_id = {n["nombre"]: f for f, n in libro_largo.items()}  # nombre del alambique → id
    corto = lambda f: CORTO.get(f, libro_largo[f]["titulo"])

    # ---------- ideas y fórmulas: grupo del alambique → clave (nombre, con las fusiones aplicadas)
    nombres = {(t, g): n for t, g, n in c.execute("SELECT tipo, grupo, nombre FROM mapa_grupos")}
    items = list(c.execute("SELECT tipo, file_id, grupo, texto, capitulo FROM mapa_items"))
    def clave(t, g):
        n = nombres.get((t, g))
        return (t, fusion.get((t, n), n)) if n else (t, f"#{g}")
    G = collections.defaultdict(lambda: collections.defaultdict(list))  # clave → libro → frases
    for t, f, g, txt, cap in items:
        G[clave(t, g)][f].append(limpiar(txt))

    def fuentes(libros):
        return len([f for f in libros if f not in SOBRE_BUFFETT]) + (1 if set(libros) & SOBRE_BUFFETT else 0)

    for tipo, fichero in (("idea", "ideas.json"), ("formula", "formulas.json")):
        lista = [{"nombre": k[1], "libros_n": len(v), "fuentes": fuentes(v),
                  "libros": {corto(f): fr for f, fr in sorted(v.items(), key=lambda x: corto(x[0]))}}
                 for k, v in G.items() if k[0] == tipo and len(v) >= 2]
        lista.sort(key=lambda x: (-x["libros_n"], -sum(map(len, x["libros"].values())), x["nombre"]))
        (OUT / fichero).write_text(json.dumps(lista, ensure_ascii=False, indent=0))

    # ---------- libros
    ideas = {k: v for k, v in G.items() if k[0] == "idea"}
    sets = collections.defaultdict(set)
    for k, v in ideas.items():
        for f in v:
            sets[f].add(k)
    libros = sorted(libro_largo)
    pares = {}
    for i, a in enumerate(libros):
        for b in libros[i + 1:]:
            n = len(sets[a] & sets[b])
            if n:
                pares[a, b] = pares[b, a] = n
    nodes, edges = [], []
    for f in libros:
        L = libro_largo[f]
        solo = [k for k in sets[f] if len(ideas[k]) == 1]
        parecidos = sorted(((b, n, round(100 * n / len(sets[f]))) for (a, b), n in pares.items() if a == f),
                           key=lambda x: -x[1])[:8]
        nodes.append({"id": f"b:{f}", "tipo": "libro", "nombre": corto(f), "titulo": L["titulo"], "autor": L.get("autor"),
                      "masa": len(sets[f]), "distintas": len(sets[f]), "solo": len(solo),
                      "repetidas_pct": round(100 * (1 - len(solo) / max(1, len(sets[f])))),
                      "unicas": sorted(ideas[k][f][0] for k in solo),
                      "parecidos": [[f"b:{b}", n, p] for b, n, p in parecidos],
                      "postura": L.get("postura", {}), "sobre_buffett": f in SOBRE_BUFFETT})
    # aristas libro–libro: Jaccard, para que los libros grandes no atraigan a todos
    jac = {(a, b): n / len(sets[a] | sets[b]) for (a, b), n in pares.items() if a < b}
    jac2 = {**jac, **{(b, a): j for (a, b), j in jac.items()}}
    mj = max(jac.values())
    # cada libro se une solo a sus 3 más parecidos (si no, los 22 quedan unidos con todos y sale una maraña)
    top = {f: {b for _, b in sorted(((j, b) for (a, b), j in ((k, v) for k, v in jac2.items()) if a == f), reverse=True)[:3]}
           for f in libros}
    for (a, b), j in jac.items():
        if b in top[a] or a in top[b]:
            edges.append({"a": f"b:{a}", "b": f"b:{b}", "w": round(j / mj, 3), "k": "comparten", "n": pares[a, b],
                          "jaccard": round(j, 3)})
    # temas
    for k, v in ideas.items():
        if len(v) >= TEMA_MIN and not DIVERS.search(k[1]):
            tid = "t:" + re.sub(r"\W+", "-", k[1].lower()).strip("-")
            nodes.append({"id": tid, "tipo": "tema", "nombre": k[1], "masa": len(v), "fuentes": fuentes(v),
                          "frases": [[corto(f), t] for f in sorted(v, key=corto) for t in v[f]]})
            edges += [{"a": f"b:{f}", "b": tid, "w": 0.25, "k": "tema"} for f in v]

    # ---------- personas, polos y aristas que vienen del grafo del alambique
    autores = collections.defaultdict(set); sobre = collections.defaultdict(set)
    for e in base["edges"]:
        if e["k"] == "escribió": autores[e["b"]].add(e["a"])
        if e["k"] == "trata de": sobre[e["b"]].add(e["a"])
    for n in base["nodes"]:
        if n["tipo"] == "persona":
            propios = autores[n["id"]] | sobre[n["id"]]
            lib = [[corto(nombre_a_id[l]), k] for l, k in n["libros"]]
            ajenos = [x for x in n["libros"] if f"b:{nombre_a_id[x[0]]}" not in propios]
            nodes.append({"id": n["id"], "tipo": "persona", "nombre": n["nombre"], "menciones": n["masa"],
                          "masa": len(ajenos), "libros_n": len(n["libros"]), "libros_ajenos": len(ajenos),
                          "menciones_ajenas": sum(k for _, k in ajenos), "libros": lib,
                          "escribio": [corto(nombre_a_id[l]) for l in n["escribio"]],
                          "trata": [corto(nombre_a_id[l]) for l in n["trata"]]})
        elif n["tipo"] == "polo":
            nodes.append({**n, "frases": [[corto(nombre_a_id[l]), limpiar(t)] for l, t in n["frases"]]})
    edges += [e for e in base["edges"] if e["k"] not in ("comparten", "tema")]

    # ---------- relaciones entre personas (CSV editable a mano)
    ids = {n["id"] for n in nodes}
    for r in csv.DictReader(open(H / "personas.csv")):
        for p in (r["origen"], r["destino"]):
            if "p:" + p not in ids:
                nodes.append({"id": "p:" + p, "tipo": "persona", "nombre": p, "menciones": 0, "masa": 0, "libros_n": 0,
                              "libros_ajenos": 0, "menciones_ajenas": 0, "libros": [], "escribio": [], "trata": []})
                ids.add("p:" + p)
        edges.append({"a": "p:" + r["origen"], "b": "p:" + r["destino"], "w": 0.8, "k": "influencia",
                      "rel": r["relacion"], "fuente": r["fuente"], "nota": r["nota"]})

    con_rel = {e["a"] for e in edges if e["k"] == "influencia"} | {e["b"] for e in edges if e["k"] == "influencia"}
    solo_autor = {n["id"] for n in nodes if n["tipo"] == "persona" and n["libros_ajenos"] == 0 and n["id"] not in con_rel}
    nodes = [n for n in nodes if n["id"] not in solo_autor]
    edges = [e for e in edges if e["a"] not in solo_autor and e["b"] not in solo_autor]
    usados = {e["a"] for e in edges} | {e["b"] for e in edges}
    nodes = [n for n in nodes if n["id"] in usados]
    resumen = {"libros": len(libros), "ideas": sum(1 for t, *_ in items if t == "idea"),
               "formulas": sum(1 for t, *_ in items if t == "formula"),
               "ideas_distintas": len(ideas), "ideas_repetidas": sum(1 for v in ideas.values() if len(v) >= 2)}
    (OUT / "grafo.json").write_text(json.dumps({"nodes": nodes, "edges": edges, "resumen": resumen,
                                                "fecha": base.get("fecha") or time.strftime("%d/%m/%Y")},
                                               ensure_ascii=False))
    # CSV para quien quiera los números sin la web
    with open(OUT / "libros.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["libro", "autor", "ideas_distintas", "solo_en_este", "repetidas_pct"])
        for n in sorted((n for n in nodes if n["tipo"] == "libro"), key=lambda n: -n["repetidas_pct"]):
            w.writerow([n["nombre"], n["autor"] or "", n["distintas"], n["solo"], n["repetidas_pct"]])
    with open(OUT / "parecidos.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["libro_a", "libro_b", "ideas_en_comun", "pct_de_a_en_b", "pct_de_b_en_a", "jaccard"])
        for (a, b), j in sorted(jac.items(), key=lambda x: -x[1]):
            n = pares[a, b]
            w.writerow([corto(a), corto(b), n, round(100 * n / len(sets[a])), round(100 * n / len(sets[b])), round(j, 3)])
    with open(OUT / "personas.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["persona", "libros_que_la_nombran", "sin_contar_libros_suyos_o_sobre_ella",
                                        "menciones", "menciones_en_esos_libros"])
        for n in sorted((n for n in nodes if n["tipo"] == "persona"), key=lambda n: (-n["libros_ajenos"], -n["menciones"])):
            w.writerow([n["nombre"], n["libros_n"], n["libros_ajenos"], n["menciones"], n["menciones_ajenas"]])
    print(f"data/: {collections.Counter(n['tipo'] for n in nodes)} · {collections.Counter(e['k'] for e in edges)} · {resumen}")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    main()
