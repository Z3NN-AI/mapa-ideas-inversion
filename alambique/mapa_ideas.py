#!/usr/bin/env python3
"""Mapa de ideas de los libros de inversión (plan: docs/PLAN_MAPA_IDEAS.md). Dos mapas: «idea» y «formula»
(reglas, criterios y fórmulas). Todo local: EmbeddingGemma 2 y un LLM servidos por oMLX.

  python3 mapa_ideas.py extraer          # ideas y reglas de la tabla destilado → tabla mapa_items (sin modelo)
  python3 mapa_ideas.py vectores         # EmbeddingGemma 2 (oMLX) → mapa_items.vec
  python3 mapa_ideas.py agrupar [--umbral X] [--prueba 1]  # grupos por parecido (coseno, media, vectores centrados)
  python3 mapa_ideas.py revisar [--modelo …] [--prueba N]     # LLM local: ¿dicen lo mismo? nombre de la idea
  python3 mapa_ideas.py fusionar [--prueba N]                 # 2.ª pasada: junta grupos que son la misma idea
  python3 mapa_ideas.py informe          # Markdown en $DESTILADO_DIR/mapa/
"""
import argparse, collections, json, os, re, sqlite3, sys, time, urllib.request
from pathlib import Path
import numpy as np

H = Path(__file__).parent
DB = H / "datos" / "rag.sqlite"
OMLX = "http://127.0.0.1:8000"
EMB = "embeddinggemma-2-bf16"
LLM = "gemma_4_26_A4B_it_heretic_4bit"
OUT = Path(os.environ.get("DESTILADO_DIR", Path.home() / "finanzas_destilado")) / "mapa"
TIPOS = {"idea": "Ideas clave", "formula": "Reglas, criterios o fórmulas"}
SOBRE_BUFFETT = re.compile(r"Buffettolog|Warren Buffet_ Estrategias|Gems from Warren Buffett|Lecciones aprendidas de las cartas"
                           r"|Warren Buffett y la interpretaci", re.I)
CITA = re.compile(r"\s+[—–-]\s+«(.+)»\s*(✓|⚠.*)?\s*$")


def con():
    c = sqlite3.connect(DB)
    c.execute("""CREATE TABLE IF NOT EXISTS mapa_items(id INTEGER PRIMARY KEY, tipo TEXT, file_id INTEGER, libro TEXT,
                 capitulo TEXT, texto TEXT, cita TEXT, cita_ok INTEGER, vec BLOB, grupo INTEGER)""")
    c.execute("""CREATE TABLE IF NOT EXISTS mapa_grupos(tipo TEXT, grupo INTEGER, nombre TEXT, revision TEXT, modelo TEXT,
                 PRIMARY KEY(tipo, grupo))""")
    return c


def libro_corto(nombre):
    n = re.sub(r"\.(pdf|epub|md)$", "", nombre.split(" -- ")[0]).replace("_", " ")
    n = re.sub(r"\s+(z library|1lib|z-library).*$", "", n, flags=re.I)
    return re.sub(r"\s+", " ", n).strip(" ,.")


def extraer(c):
    nombres = dict(c.execute("SELECT id, name FROM files"))
    filas = []
    for fid, cap, txt in c.execute("SELECT file_id, capitulo, texto FROM destilado WHERE nivel='cap' ORDER BY file_id, orden"):
        for sec in re.split(r"^### ", txt, flags=re.M):
            tipo = next((k for k, v in TIPOS.items() if sec.startswith(v)), None)
            if not tipo:
                continue
            for l in sec.splitlines()[1:]:
                if not l.startswith("- ") or "(ninguna)" in l:
                    continue
                l = l[2:].strip()
                m = CITA.search(l)
                texto, cita, ok = (l[:m.start()], m.group(1), 1 if m.group(2) == "✓" else 0) if m else (l, None, None)
                if tipo == "formula":  # en reglas la cita suele ir pegada con «:»: se deja el texto entero
                    texto = re.sub(r"\s*(✓|⚠ cita no encontrada)\s*\.?\s*$", "", l)
                if len(texto) > 8:
                    filas.append((tipo, fid, libro_corto(nombres.get(fid, "?")), cap, texto.strip(), cita, ok))
    c.execute("DELETE FROM mapa_items"); c.execute("DELETE FROM mapa_grupos")
    c.executemany("INSERT INTO mapa_items(tipo,file_id,libro,capitulo,texto,cita,cita_ok) VALUES(?,?,?,?,?,?,?)", filas)
    c.commit()
    for t, n, nl in c.execute("SELECT tipo, count(*), count(DISTINCT file_id) FROM mapa_items GROUP BY tipo"):
        print(f"{t}: {n} en {nl} libros")


def embed(textos):
    key = (Path.home() / ".omlx_key").read_text().strip()
    out = []
    for k in range(0, len(textos), 32):
        req = urllib.request.Request(OMLX + "/v1/embeddings", json.dumps({"model": EMB, "input": textos[k:k + 32]}).encode(),
                                     {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
        with urllib.request.urlopen(req, timeout=600) as r:
            out += [d["embedding"] for d in json.load(r)["data"]]
        print(f"\r{len(out)}/{len(textos)}", end="", flush=True)
    print()
    v = np.array(out, dtype=np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def vectores(c):
    filas = c.execute("SELECT id, texto FROM mapa_items WHERE vec IS NULL").fetchall()
    if not filas:
        return print("todos tienen vector")
    V = embed([f"task: clustering | query: {t}" for _, t in filas])
    c.executemany("UPDATE mapa_items SET vec=? WHERE id=?", [(v.tobytes(), i) for v, (i, _) in zip(V, filas)])
    c.commit()
    print(f"{len(filas)} vectores ({V.shape[1]} dimensiones)")


UMBRAL = {"idea": 0.5, "formula": 0.45}  # distancia coseno tras centrar (6/12: 0,45-0,5 da grupos coherentes; 0,55 ya mezcla)


def cargar(c, tipo):
    """Vectores CENTRADOS: todas las frases son de finanzas en español y sin centrar se parecen ~0,88 entre sí."""
    filas = c.execute("SELECT id, file_id, libro, texto FROM mapa_items WHERE tipo=? ORDER BY id", (tipo,)).fetchall()
    V = np.stack([np.frombuffer(b, dtype=np.float32) for (b,) in
                  c.execute("SELECT vec FROM mapa_items WHERE tipo=? ORDER BY id", (tipo,))])
    V = V - V.mean(0)
    return filas, V / np.linalg.norm(V, axis=1, keepdims=True)


def agrupar(c, umbral, prueba):
    from sklearn.cluster import AgglomerativeClustering
    for tipo in TIPOS:
        filas, V = cargar(c, tipo)
        for u in ([0.35, 0.45, 0.5, 0.55, 0.65] if prueba else [umbral or UMBRAL[tipo]]):
            et = AgglomerativeClustering(n_clusters=None, metric="cosine", linkage="average", distance_threshold=u).fit_predict(V)
            libros = collections.defaultdict(set)
            for (i, fid, *_), g in zip(filas, et):
                libros[g].add(fid)
            n = collections.Counter(len(s) for s in libros.values())
            print(f"{tipo} umbral {u}: {len(libros)} grupos, {sum(v for k, v in n.items() if k >= 2)} en 2+ libros, "
                  f"{sum(v for k, v in n.items() if k >= 5)} en 5+, mayor: {max(len(s) for s in libros.values())} libros")
        if not prueba:
            c.executemany("UPDATE mapa_items SET grupo=? WHERE id=?", [(int(g), f[0]) for f, g in zip(filas, et)])
    if not prueba:
        c.execute("DELETE FROM mapa_grupos"); c.commit()


PIDE = """Estas frases salen de distintos libros de inversión; un programa las ha juntado porque se parecen.
Decide cuáles expresan {que}, aunque lo digan con otras palabras.

{frases}

Responde SOLO con JSON:
- "nombre": {nombre}, en español, en una frase corta y neutra (sin citar a ningún autor ni libro).
- "fuera": los números de las frases que NO expresan eso (lista vacía si todas lo expresan).
Si no hay ninguna idea común, pon en "nombre" la de la mayoría y en "fuera" las demás."""
QUE = {"idea": ("LA MISMA IDEA de fondo", "la idea común"),
       "formula": ("LA MISMA regla, criterio o fórmula", "la regla, criterio o fórmula común (con la fórmula si la hay)")}
ESQ = {"type": "object", "properties": {"nombre": {"type": "string"}, "fuera": {"type": "array", "items": {"type": "integer"}}},
       "required": ["nombre", "fuera"]}


def pedir(modelo, tipo, frases):
    key = (Path.home() / ".omlx_key").read_text().strip()
    txt = "\n".join(f"{k}. [{lib[:40]}] {f}" for k, (lib, f) in enumerate(frases, 1))
    body = {"model": modelo, "temperature": 0, "max_tokens": 1500, "tool_choice": "none", "tools": [],
            "messages": [{"role": "user", "content": PIDE.format(que=QUE[tipo][0], nombre=QUE[tipo][1], frases=txt)}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "grupo", "schema": ESQ}},
            "chat_template_kwargs": {"enable_thinking": False}}
    req = urllib.request.Request(OMLX + "/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=900) as r:
        s = json.load(r)["choices"][0]["message"]["content"] or ""
    m = re.search(r"\{.*\}", s, re.S)
    return json.loads(m.group(0))


def revisar(c, modelo, hilos, prueba):
    """Solo grupos con 2+ libros; los de un libro no se revisan (no cuentan como repetidos). Reanudable."""
    from concurrent.futures import ThreadPoolExecutor
    hechos = {(t, g) for t, g in c.execute("SELECT tipo, grupo FROM mapa_grupos")}
    tareas = []
    for tipo in TIPOS:
        miembros = collections.defaultdict(list)
        for i, g, lib, fid, tx in c.execute("SELECT id, grupo, libro, file_id, texto FROM mapa_items WHERE tipo=? ORDER BY id", (tipo,)):
            miembros[g].append((i, lib, fid, tx))
        for g, ms in sorted(miembros.items(), key=lambda x: -len({m[2] for m in x[1]})):
            if len({m[2] for m in ms}) >= 2 and (tipo, g) not in hechos:
                tareas.append((tipo, g, ms))
    if prueba:
        tareas = tareas[:prueba]
    print(f"{len(tareas)} grupos por revisar con {modelo}, {hilos} a la vez", flush=True)
    t0 = time.time()

    def uno(t):
        tipo, g, ms = t
        try:
            return t, pedir(modelo, tipo, [(m[1], m[3]) for m in ms])
        except Exception as e:
            return t, {"error": str(e)[:200]}
    with ThreadPoolExecutor(hilos) as ex:
        for n, ((tipo, g, ms), r) in enumerate(ex.map(uno, tareas), 1):
            if "error" in r:
                print(f"  ERROR {tipo} {g}: {r['error']}", flush=True); continue
            fuera = {k for k in r.get("fuera", []) if 1 <= k <= len(ms)}
            if len(fuera) >= len(ms) - 1:  # nada en común: cada frase queda sola
                fuera = set(range(1, len(ms) + 1))
            nuevo = c.execute("SELECT coalesce(max(grupo), 0) FROM mapa_items WHERE tipo=?", (tipo,)).fetchone()[0]
            for k in sorted(fuera):
                nuevo += 1
                c.execute("UPDATE mapa_items SET grupo=? WHERE id=?", (nuevo, ms[k - 1][0]))
            c.execute("INSERT OR REPLACE INTO mapa_grupos VALUES(?,?,?,?,?)",
                      (tipo, g, r["nombre"], json.dumps({"fuera": sorted(fuera), "n": len(ms)}), modelo))
            c.commit()
            seg = time.time() - t0
            print(f"{n}/{len(tareas)} {tipo} {len(ms) - len(fuera)}/{len(ms)} · {r['nombre'][:80]} · "
                  f"quedan ≈ {seg / n * (len(tareas) - n) / 60:.0f} min", flush=True)


PIDE_FUSION = """Estas son ideas sacadas de libros de inversión, cada una con un número. Un programa las ha juntado porque se parecen.
¿Cuáles expresan {que} (aunque con otras palabras o con más o menos detalle)?

{frases}

Responde SOLO con JSON:
- "nombre": {nombre}, en español, en una frase corta y neutra.
- "fuera": los números de las que NO expresan eso (lista vacía si todas lo expresan)."""


def fusionar(c, modelo, hilos, umbral, prueba):
    """2.ª pasada (6/12): la misma idea quedaba partida en varios grupos (diversificación ×3, disciplina ×2…). Se junta cada
    grupo (por su nombre si lo revisó el LLM; por su primera frase si es de un solo libro), se agrupan los representantes
    con un umbral y el LLM confirma qué grupos son la misma idea. Los confirmados pasan al primer grupo."""
    from sklearn.cluster import AgglomerativeClustering
    from concurrent.futures import ThreadPoolExecutor
    tareas = []
    for tipo in TIPOS:
        nombres = dict(c.execute("SELECT grupo, nombre FROM mapa_grupos WHERE tipo=?", (tipo,)))
        G = collections.defaultdict(list)
        for g, fid, tx in c.execute("SELECT grupo, file_id, texto FROM mapa_items WHERE tipo=? ORDER BY id", (tipo,)):
            G[g].append((fid, tx))
        gs = sorted(G)
        rep = [nombres.get(g) or G[g][0][1] for g in gs]
        V = embed([f"task: clustering | query: {r}" for r in rep])
        V = V - V.mean(0); V /= np.linalg.norm(V, axis=1, keepdims=True)
        u = umbral or {"idea": 0.45, "formula": 0.4}[tipo]
        et = AgglomerativeClustering(n_clusters=None, metric="cosine", linkage="average", distance_threshold=u).fit_predict(V)
        S = collections.defaultdict(list)
        for g, r, e in zip(gs, rep, et):
            S[e].append((g, r))
        n = 0
        for e, ms in S.items():
            libs = {f for g, _ in ms for f, _ in G[g]}
            if len(ms) >= 2 and len(libs) >= 2:
                ms.sort(key=lambda x: (-len({f for f, _ in G[x[0]]}), x[0]))  # primero el grupo con más libros
                tareas.append((tipo, ms, {g: G[g][0][0] for g, _ in ms})); n += 1
        print(f"{tipo} umbral {u}: {len(gs)} grupos → {n} conjuntos para confirmar", flush=True)
    if prueba:
        tareas = tareas[:prueba]
    t0 = time.time()

    def uno(t):
        tipo, ms, _ = t
        txt = "\n".join(f"{k}. {r}" for k, (_, r) in enumerate(ms, 1))
        key = (Path.home() / ".omlx_key").read_text().strip()
        body = {"model": modelo, "temperature": 0, "max_tokens": 1500, "tool_choice": "none", "tools": [],
                "messages": [{"role": "user", "content": PIDE_FUSION.format(que=QUE[tipo][0], nombre=QUE[tipo][1], frases=txt)}],
                "response_format": {"type": "json_schema", "json_schema": {"name": "fusion", "schema": ESQ}},
                "chat_template_kwargs": {"enable_thinking": False}}
        try:
            req = urllib.request.Request(OMLX + "/v1/chat/completions", json.dumps(body).encode(),
                                         {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
            with urllib.request.urlopen(req, timeout=900) as r:
                s = json.load(r)["choices"][0]["message"]["content"] or ""
            return t, json.loads(re.search(r"\{.*\}", s, re.S).group(0))
        except Exception as e:
            return t, {"error": str(e)[:200]}
    juntados = 0
    with ThreadPoolExecutor(hilos) as ex:
        for k, ((tipo, ms, _), r) in enumerate(ex.map(uno, tareas), 1):
            if "error" in r:
                print(f"  ERROR: {r['error']}", flush=True); continue
            fuera = {x for x in r.get("fuera", []) if 1 <= x <= len(ms)}
            dentro = [ms[x - 1][0] for x in range(1, len(ms) + 1) if x not in fuera]
            if len(dentro) >= 2:
                base = dentro[0]
                for g in dentro[1:]:
                    c.execute("UPDATE mapa_items SET grupo=? WHERE tipo=? AND grupo=?", (base, tipo, g))
                    c.execute("DELETE FROM mapa_grupos WHERE tipo=? AND grupo=?", (tipo, g))
                c.execute("INSERT OR REPLACE INTO mapa_grupos VALUES(?,?,?,?,?)",
                          (tipo, base, r["nombre"], json.dumps({"fusion": dentro}), modelo))
                c.commit(); juntados += len(dentro) - 1
            print(f"{k}/{len(tareas)} {tipo} {len(dentro)}/{len(ms)} · {r['nombre'][:80]} · "
                  f"quedan ≈ {(time.time() - t0) / k * (len(tareas) - k) / 60:.0f} min", flush=True)
    print(f"FIN fusión: {juntados} grupos absorbidos")


def informe(c):
    OUT.mkdir(parents=True, exist_ok=True)
    buff = {fid for fid, nm in c.execute("SELECT id, name FROM files") if SOBRE_BUFFETT.search(nm)}
    libros = dict(c.execute("SELECT DISTINCT file_id, libro FROM mapa_items"))
    for tipo, titulo in (("idea", "Ideas"), ("formula", "Reglas, criterios y fórmulas")):
        nombres = dict(c.execute("SELECT grupo, nombre FROM mapa_grupos WHERE tipo=?", (tipo,)))
        G = collections.defaultdict(list)
        for g, fid, tx, cita, cap in c.execute("SELECT grupo, file_id, texto, cita, capitulo FROM mapa_items WHERE tipo=? ORDER BY id", (tipo,)):
            G[g].append((fid, tx, cita, cap))
        porlib = lambda ms: {m[0] for m in ms}
        fuentes = lambda s: len(s - buff) + (1 if s & buff else 0)
        rep = {g: ms for g, ms in G.items() if len(porlib(ms)) >= 2 and g in nombres}
        total = sum(len(ms) for ms in G.values())
        en_rep = sum(len(ms) for ms in rep.values())
        L = [f"# Mapa: {titulo.lower()} de {len(libros)} libros de inversión", "",
             f"Generado {time.strftime('%d/%m/%Y')} por `RAG_test/mapa_ideas.py` (local: EmbeddingGemma 2 + {LLM}). "
             "Las frases son del alambique (un modelo las resume); la cita entre «» es literal del libro.", "",
             f"- **{total}** {titulo.lower()} sacadas de los libros; **{len(G)}** distintas tras juntar las que dicen lo mismo.",
             f"- **{len(rep)}** aparecen en 2 o más libros; reúnen **{en_rep}** frases ({100 * en_rep / total:.0f} %).",
             "- «Fuentes» cuenta los libros sobre Buffett (" + ", ".join(sorted(libros[f][:30] for f in buff if f in libros)) +
             ") como UNA sola fuente, para que Buffett citado cinco veces no parezca cinco autores.", "",
             "## Las más repetidas", ""]
        for k, (g, ms) in enumerate(sorted(rep.items(), key=lambda x: (-fuentes(porlib(x[1])), -len(porlib(x[1])))), 1):
            s = porlib(ms)
            L.append(f"### {k}. {nombres[g]}")
            L.append(f"*{len(s)} libros · {fuentes(s)} fuentes*")
            vistos = set()
            for fid, tx, cita, cap in ms:
                if fid in vistos:
                    continue
                vistos.add(fid)
                L.append(f"- **{libros[fid]}**: {tx}" + (f" — «{cita}»" if cita else ""))
            L.append("")
        # qué aporta cada libro y a qué se parece
        sets = {f: {g for g, ms in G.items() if f in porlib(ms)} for f in libros}
        L += ["## Qué aporta cada libro", "",
              "| Libro | Frases | Distintas | Solo en este libro | Libro que más se le parece (sus ideas que también están allí) |",
              "|---|---|---|---|---|"]
        for f in sorted(libros, key=lambda f: libros[f]):
            solo = [g for g in sets[f] if len(porlib(G[g])) == 1]
            otros = [(len(sets[f] & sets[o]) / max(1, len(sets[f])), o) for o in libros if o != f]
            p, o = max(otros)
            L.append(f"| {libros[f]}{' (Buffett)' if f in buff else ''} | {sum(1 for g in sets[f] for m in G[g] if m[0] == f)} | "
                     f"{len(sets[f])} | {len(solo)} ({100 * len(solo) / max(1, len(sets[f])):.0f} %) | {libros[o]} ({100 * p:.0f} %) |")
        L += ["", "## Pares de libros que más se parecen", "", "| Libro A | Libro B | Ideas en común | Jaccard |", "|---|---|---|---|"]
        pares = []
        fs = sorted(libros)
        for a_ in range(len(fs)):
            for b_ in range(a_ + 1, len(fs)):
                A, B = sets[fs[a_]], sets[fs[b_]]
                pares.append((len(A & B) / max(1, len(A | B)), len(A & B), fs[a_], fs[b_]))
        for j, n, x, y in sorted(pares, reverse=True)[:20]:
            L.append(f"| {libros[x]} | {libros[y]} | {n} | {j:.3f} |")
        L += ["", "## Lo que solo dice cada libro", ""]
        for f in sorted(libros, key=lambda f: libros[f]):
            solo = [G[g] for g in sets[f] if len(porlib(G[g])) == 1]
            L.append(f"### {libros[f]} ({len(solo)})")
            L += [f"- {ms[0][1]}" for ms in solo]
            L.append("")
        p = OUT / f"mapa_{tipo}s.md"
        p.write_text("\n".join(L), encoding="utf-8")
        print(f"{p}: {len(G)} distintas, {len(rep)} en 2+ libros ({100 * en_rep / total:.0f} % de las frases)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("paso", choices=["extraer", "vectores", "agrupar", "revisar", "fusionar", "informe"])
    ap.add_argument("--umbral", type=float, default=0)
    ap.add_argument("--prueba", type=int, default=0, help="agrupar: probar umbrales (cualquier número); revisar: solo N grupos")
    ap.add_argument("--modelo", default=LLM)
    ap.add_argument("--hilos", type=int, default=3)
    a = ap.parse_args()
    c = con()
    {"extraer": lambda: extraer(c), "vectores": lambda: vectores(c), "agrupar": lambda: agrupar(c, a.umbral, a.prueba),
     "revisar": lambda: revisar(c, a.modelo, a.hilos, a.prueba), "informe": lambda: informe(c),
     "fusionar": lambda: fusionar(c, a.modelo, a.hilos, a.umbral, a.prueba)}[a.paso]()
