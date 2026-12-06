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
import collections, csv, json, re, sqlite3, sys, time, unicodedata
from pathlib import Path

H = Path(__file__).parent
SRC = H.parent / "RAG_test" / "datos"
DB = Path(sys.argv[1]) if len(sys.argv) > 1 else SRC / "rag.sqlite"
GRAFO = Path(sys.argv[2]) if len(sys.argv) > 2 else SRC / "mapa_grafo.json"
OUT = H / "data"

META = {int(r["id"]): r for r in csv.DictReader(open(H / "libros_meta.csv"))}  # título corto, autor, años
ATR = H / "trabajo" / "atribuciones.sqlite"  # de alambique/atribuir.py (opcional)
ALIAS_NOMBRE = {"ben": "benjamin", "phil": "philip", "charles": "charlie", "jack": "john"}
COMENTARIO = {272: ("Jason Zweig", 2003)}  # edición comentada: lo que se atribuye al comentarista va con su año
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


def sin_acentos(s):
    return "".join(ch for ch in unicodedata.normalize("NFD", s) if unicodedata.category(ch) != "Mn").lower()


def personas_de(raw, autor, conocidas):
    """Respuesta del modelo («AUTOR», «NADIE», «Ben Graham», «Warren Buffett y Charlie Munger»…) → nombres canónicos."""
    out = []
    for r in re.split(r"\s+y\s+|\s*[&,;]\s*", (raw or "").strip()):
        r = r.strip(" .\"'")
        u = r.upper()
        if u in ("AUTOR", "EL AUTOR"):
            if autor:
                out.append(autor)
            continue
        if not r or u in ("NADIE", "NINGUNO", "NINGUNA", "N/A", "DESCONOCIDO") or u.startswith("AUTOR"):
            continue
        r = re.sub(r"^(sr|sra|señor|señora|mr|mrs|dr|profesor)\.?\s+", "", r, flags=re.I)
        if re.match(r"^(el|la|los|las|un|una|su|sus|otros|otras|varios|algunos|inversores|expertos)\b", r, re.I):
            continue  # «el padre del autor», «otros expertos»: descripción, no nombre
        if r.isupper():
            r = r.title()
        r = re.sub(r"\b[A-Z]\.\s*", "", r)  # iniciales: «Philip A. Fisher»
        r = re.sub(r"\bBuffet\b", "Buffett", r)
        r = re.sub(r"\s+", " ", r).strip()
        if not r:
            continue
        toks = [sin_acentos(t) for t in r.split()]
        hit = None
        for k in conocidas:  # ordenadas por importancia: «Buffett» a secas es Warren, no Mary
            kt = [sin_acentos(t) for t in k.split()]
            if kt[-1] == toks[-1] and (len(toks) == 1 or toks[0] in kt or ALIAS_NOMBRE.get(toks[0]) in kt):
                hit = k; break
        if not hit and toks[0] == "ken":
            r = "Kenneth " + " ".join(r.split()[1:])
        out.append(hit or r)
    return out


def main():
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    base = json.loads(GRAFO.read_text())
    fusion = {(r["tipo"], r["nombre_original"]): r["juntar_en"] for r in csv.DictReader(open(H / "temas_fusion.csv"))}
    libro_largo = {int(n["id"][2:]): n for n in base["nodes"] if n["tipo"] == "libro"}
    nombre_a_id = {n["nombre"]: f for f, n in libro_largo.items()}  # nombre del alambique → id
    corto = lambda f: META[f]["titulo_corto"] if f in META else libro_largo[f]["titulo"]
    autor = lambda f: (META[f]["autor"] if f in META else libro_largo[f].get("autor")) or None
    anio = lambda f: int(META[f]["primera_edicion"]) if f in META and META[f]["primera_edicion"] else None

    # ---------- ideas y fórmulas: grupo del alambique → clave (nombre, con las fusiones aplicadas)
    nombres = {(t, g): n for t, g, n in c.execute("SELECT tipo, grupo, nombre FROM mapa_grupos")}
    items = list(c.execute("SELECT id, tipo, file_id, grupo, texto, capitulo FROM mapa_items"))
    def clave(t, g):
        n = nombres.get((t, g))
        return (t, fusion.get((t, n), n)) if n else (t, f"#{g}")
    G = collections.defaultdict(lambda: collections.defaultdict(list))  # clave → libro → frases
    for i, t, f, g, txt, cap in items:
        G[clave(t, g)][f].append(limpiar(txt))

    # ---------- atribuciones: ¿a quién atribuye cada libro cada idea?
    conocidas = [n["nombre"] for n in sorted((n for n in base["nodes"] if n["tipo"] == "persona"), key=lambda n: -n["masa"])]
    conocidas += [m["autor"] for m in META.values() if m["autor"] and m["autor"] not in conocidas] + ["Jason Zweig"]
    AT = {}  # item → [personas]
    if ATR.exists():
        a = sqlite3.connect(f"file:{ATR}?mode=ro", uri=True)
        alias = {r["respuesta_del_modelo"].strip().lower(): r["persona"].strip() for r in csv.DictReader(open(H / "alias_personas.csv"))}
        for i, f, raw in a.execute("SELECT item_id, file_id, persona FROM atrib"):
            k = (raw or "").strip().lower()
            AT[i] = ([alias[k]] if alias[k] else []) if k in alias else personas_de(raw, autor(f), conocidas)
        # «Keynes» a secas → «John Maynard Keynes» si es el único con ese apellido
        largos = collections.defaultdict(set)
        for ps in AT.values():
            for p in ps:
                if " " in p: largos[sin_acentos(p.split()[-1])].add(p)
        for i, ps in AT.items():
            AT[i] = list(dict.fromkeys(next(iter(largos[sin_acentos(p)])) if " " not in p and len(largos[sin_acentos(p)]) == 1 else p
                                       for p in ps))
    AG = collections.defaultdict(lambda: collections.defaultdict(set))  # clave de idea → persona → libros que se la atribuyen
    APL = collections.defaultdict(collections.Counter)                   # persona → libro → nº de ideas
    for i, t, f, g, txt, cap in items:
        for p in AT.get(i, []):
            if t == "idea":
                AG[clave(t, g)][p].add(f)
            APL[p][f] += 1
    atribuida = lambda k: sorted(([p, len(fs)] for p, fs in AG[k].items()), key=lambda x: (-x[1], x[0]))
    # año de cada (idea, libro): el del libro, salvo que en ese libro solo se la atribuyan al comentarista (Zweig, 2003)
    YK = {}
    for i, t, f, g, txt, cap in items:
        y = anio(f)
        if f in COMENTARIO and AT.get(i) == [COMENTARIO[f][0]]:
            y = COMENTARIO[f][1]
        k = (clave(t, g), f)
        YK[k] = min(YK.get(k, 9999), y or 9999)
    crono = lambda v, k=None: sorted([YK.get((k, f), anio(f)), corto(f)] for f in v if anio(f))

    def fuentes(libros):
        return len([f for f in libros if f not in SOBRE_BUFFETT]) + (1 if set(libros) & SOBRE_BUFFETT else 0)

    for tipo, fichero in (("idea", "ideas.json"), ("formula", "formulas.json")):
        lista = [{"nombre": k[1], "libros_n": len(v), "fuentes": fuentes(v), "crono": crono(v, k), "atribuida": atribuida(k),
                  "libros": {corto(f): fr for f, fr in sorted(v.items(), key=lambda x: anio(x[0]) or 9999)}}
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
        compartidas = [k for k in sets[f] if len(ideas[k]) >= 2]
        y = lambda k, o: YK.get((k, o), 9999)
        antes = [k for k in sets[f] if any(y(k, o) < y(k, f) for o in ideas[k] if o != f)]
        estrena = [k for k in compartidas if all(y(k, f) <= y(k, o) for o in ideas[k])]
        nodes.append({"id": f"b:{f}", "tipo": "libro", "nombre": corto(f), "titulo": L["titulo"], "autor": autor(f),
                      "anio": anio(f), "edicion": int(META[f]["edicion_leida"]) if f in META and META[f]["edicion_leida"] else None,
                      "nota": META.get(f, {}).get("nota") or None,
                      "compartidas": len(compartidas), "ya_antes": len(antes), "estrena": len(estrena),
                      "ya_antes_pct": round(100 * len(antes) / max(1, len(sets[f]))),
                      "estrena_top": sorted(([k[1], len(ideas[k])] for k in estrena if not k[1].startswith("#")), key=lambda x: -x[1])[:12],
                      "atribuye": [[p, n] for p, n in sorted(((p, APL[p][f]) for p in APL if APL[p][f]), key=lambda x: -x[1])[:10]],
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
                          "crono": crono(v, k), "atribuida": atribuida(k),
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

    # ---------- personas que salen de las atribuciones (Zweig, Keynes…: el detector de entidades solo conoce 12 nombres)
    ids = {n["id"] for n in nodes}
    for p, cnt in APL.items():
        if "p:" + p not in ids and len(cnt) >= 2 and sum(cnt.values()) >= 4:
            nodes.append({"id": "p:" + p, "tipo": "persona", "nombre": p, "menciones": 0, "masa": len(cnt), "libros_n": len(cnt),
                          "libros_ajenos": len([f for f in cnt if autor(f) != p]), "menciones_ajenas": 0, "libros": [],
                          "escribio": [], "trata": [], "nueva": True})
            ids.add("p:" + p)
            edges += [{"a": f"b:{f}", "b": "p:" + p, "w": 0.35, "k": "nombra", "n": n} for f, n in cnt.items() if f in libro_largo]
    PI = collections.defaultdict(set)  # persona → ideas (claves) que le atribuyen
    for k, d in AG.items():
        for p in d:
            PI[p].add(k)
    for n in nodes:
        if n["tipo"] == "persona":
            p = n["nombre"]
            n["atrib_ideas"] = sum(APL[p].values())
            n["atrib_libros"] = sorted(([corto(f), k] for f, k in APL[p].items()), key=lambda x: -x[1])
            n["atrib_top"] = sorted(([k[1], len(AG[k][p])] for k in PI[p] if not k[1].startswith("#") and len(ideas[k]) >= 2),
                                    key=lambda x: (-x[1], x[0]))[:20]
            rep = {k for k in PI[p] if len(ideas[k]) >= 2}  # solo ideas que salen en 2+ libros
            n["comparte"] = sorted(([q, len(rep & PI[q])] for q in PI if q != p and len(rep & PI[q]) >= 2),
                                   key=lambda x: -x[1])[:15]
            n["rep_n"] = len([k for k in PI[p] if len(ideas[k]) >= 2])  # sus ideas que salen en 2+ libros
            n["referente"] = len(APL[p]) >= 3  # 3+ libros le atribuyen ideas: Graham, Buffett, Fisher, Munger…
    refs = {p for p in APL if len(APL[p]) >= 3}
    for n in nodes:  # cuántas de sus ideas repetidas se atribuyen también a algún otro referente (sin contar dos veces)
        if n["tipo"] == "persona":
            p = n["nombre"]
            n["rep_ref"] = len([k for k in PI[p] if len(ideas[k]) >= 2 and any(k in PI[q] for q in refs if q != p)])
    pers = [n["nombre"] for n in nodes if n["tipo"] == "persona"]
    R2 = {p: {k for k in PI[p] if len(ideas[k]) >= 2} for p in PI}
    misma = [(len(R2.get(a, set()) & R2.get(b, set())), a, b) for i, a in enumerate(pers) for b in pers[i + 1:]
             if len(R2.get(a, set()) & R2.get(b, set())) >= 3]
    mm = max([m[0] for m in misma] or [1])
    edges += [{"a": "p:" + a, "b": "p:" + b, "w": round(0.2 + 0.6 * n / mm, 3), "k": "misma idea", "n": n} for n, a, b in misma]

    # ---------- relaciones entre personas (CSV editable a mano)
    for r in csv.DictReader(open(H / "personas.csv")):
        for p in (r["origen"], r["destino"]):
            if "p:" + p not in ids:
                nodes.append({"id": "p:" + p, "tipo": "persona", "nombre": p, "menciones": 0, "masa": 0, "libros_n": 0,
                              "libros_ajenos": 0, "menciones_ajenas": 0, "libros": [], "escribio": [], "trata": []})
                ids.add("p:" + p)
        edges.append({"a": "p:" + r["origen"], "b": "p:" + r["destino"], "w": 0.8, "k": "influencia",
                      "rel": r["relacion"], "fuente": r["fuente"], "nota": r["nota"]})

    con_rel = {e["a"] for e in edges if e["k"] == "influencia"} | {e["b"] for e in edges if e["k"] == "influencia"}
    solo_autor = {n["id"] for n in nodes if n["tipo"] == "persona" and n["libros_ajenos"] == 0 and n["id"] not in con_rel
                  and not any(autor(f) != n["nombre"] and k >= 2 for f, k in APL[n["nombre"]].items())}
    nodes = [n for n in nodes if n["id"] not in solo_autor]
    edges = [e for e in edges if e["a"] not in solo_autor and e["b"] not in solo_autor]
    usados = {e["a"] for e in edges} | {e["b"] for e in edges}
    nodes = [n for n in nodes if n["id"] in usados]
    resumen = {"libros": len(libros), "ideas": sum(1 for _, t, *_ in items if t == "idea"),
               "formulas": sum(1 for _, t, *_ in items if t == "formula"), "atribuidas": sum(1 for v in AT.values() if v),
               "con_atribucion": len(AT),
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
