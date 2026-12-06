#!/usr/bin/env python3
"""¿De quién es cada idea? Para cada idea del alambique busca su pasaje en el libro y un LLM local dice a quién la
atribuye el texto: a otra persona (la cita, la enseñó, la practica), al propio autor, o a nadie (saber común).

    python3 alambique/atribuir.py [--prueba N] [--hilos 3] [--modelo …] [--db ruta/rag.sqlite]

La base del buscador (rag.sqlite) se abre SOLO en lectura. Los resultados van a trabajo/atribuciones.sqlite
(tabla atrib). Se puede cortar y relanzar: lo hecho no se repite.

El pasaje sale de la cita literal que guardó el alambique (si la cita se encuentra en el libro) o, si no, del trozo
del libro que mejor casa con la idea (BM25). Se añade el final del trozo anterior, porque la atribución («como decía
Graham…») suele ir justo antes.
"""
import argparse, concurrent.futures as cf, csv, json, os, re, sqlite3, time, unicodedata, urllib.request
from pathlib import Path

H = Path(__file__).resolve().parent.parent
OMLX = os.environ.get("OMLX_URL", "http://127.0.0.1:8000")
LLM = "gemma_4_26_A4B_it_heretic_4bit"
OUT = H / "trabajo" / "atribuciones.sqlite"
TRATA = {271: "Warren Buffett", 275: "Warren Buffett", 281: "Warren Buffett", 287: "Warren Buffett",
         293: "Warren Buffett", 284: "Geraldine Weiss", 289: "Charlie Munger"}

PIDE = """Libro: «{titulo}»{autor}{trata}.{nota}

Pasaje del libro:
\"\"\"
{pasaje}
\"\"\"

Idea que un modelo sacó de este pasaje: «{idea}»

¿De quién es esta idea según el pasaje?
- Si el pasaje la pone en boca de otra persona, la cita, dice que la enseñó o la inventó, o describe que esa persona
  la practica o la aplica → el nombre completo de esa persona (p. ej. "Warren Buffett", "Benjamin Graham").
- Si la defiende el propio autor del libro sin atribuirla a nadie → "AUTOR".
- Si es saber común, un dato o no se puede saber por el pasaje → "NADIE".
No adivines por lo que sepas de fuera: solo lo que dice el pasaje.
Responde SOLO con JSON: {{"persona": "...", "como": "cita" | "practica" | "propia" | "comun"}}"""


def norm(s):
    s = unicodedata.normalize("NFKC", s or "").lower()
    s = re.sub(r"[«»\"“”‘’'´`*_#>\-–—…\.­]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def pasajes(c):
    """item del alambique → (pasaje, de_dónde). Una sola pasada por libro."""
    out = {}
    libros = [f for (f,) in c.execute("SELECT DISTINCT file_id FROM mapa_items")]
    for f in libros:
        chunks = list(c.execute("SELECT id, text FROM items WHERE file_id=? ORDER BY id", (f,)))
        ids = [i for i, _ in chunks]
        normed = [norm(t) for _, t in chunks]
        pos = {i: k for k, i in enumerate(ids)}
        def ventana(k, frac=None):
            t = chunks[k][1]
            if len(t) > 3000 and frac is not None:
                m = int(frac * len(t)); t = t[max(0, m - 1500): m + 1500]
            prev = chunks[k - 1][1][-500:] if k else ""
            return (("…" + prev + "\n") if prev else "") + t[:3200]
        for iid, texto, cita in c.execute("SELECT id, texto, cita FROM mapa_items WHERE tipo='idea' AND file_id=?", (f,)):
            hecho = False
            if cita:
                q = norm(cita)[:45]
                for k, t in enumerate(normed):
                    j = t.find(q) if len(q) >= 15 else -1
                    if j >= 0:
                        out[iid] = (ventana(k, j / max(1, len(t))), "cita"); hecho = True; break
            if not hecho:
                pal = sorted({w for w in re.findall(r"\w{6,}", texto + " " + (cita or ""))}, key=len, reverse=True)[:8]
                if pal:
                    q = " OR ".join(f'"{w}"' for w in pal)
                    r = c.execute(f"""SELECT item_id FROM texts WHERE texts MATCH ? AND item_id IN ({",".join(map(str, ids))})
                                     ORDER BY bm25(texts) LIMIT 1""", (q,)).fetchone()
                    if r:
                        out[iid] = (ventana(pos[int(r[0])]), "bm25")
    return out


def pedir(key, modelo, prompt):
    esq = {"type": "object", "properties": {"persona": {"type": "string"},
           "como": {"type": "string", "enum": ["cita", "practica", "propia", "comun"]}}, "required": ["persona", "como"]}
    body = {"model": modelo, "temperature": 0, "max_tokens": 200, "messages": [{"role": "user", "content": prompt}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "a", "schema": esq}},
            "chat_template_kwargs": {"enable_thinking": False}}
    req = urllib.request.Request(OMLX + "/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    for intento in range(3):
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                txt = json.load(r)["choices"][0]["message"]["content"]
            return json.loads(re.search(r"\{.*\}", txt, re.S).group(0))
        except Exception as e:
            err = e; time.sleep(3)
    raise err


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(H.parent / "RAG_test" / "datos" / "rag.sqlite"))
    ap.add_argument("--modelo", default=LLM)
    ap.add_argument("--hilos", type=int, default=3)
    ap.add_argument("--prueba", type=int, default=0, help="solo N ideas al azar (no se guardan)")
    a = ap.parse_args()
    c = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    meta = {int(r["id"]): r for r in csv.DictReader(open(H / "libros_meta.csv"))}
    OUT.parent.mkdir(exist_ok=True)
    o = sqlite3.connect(OUT)
    o.execute("""CREATE TABLE IF NOT EXISTS atrib(item_id INTEGER PRIMARY KEY, file_id INTEGER, persona TEXT, como TEXT,
                 origen TEXT, modelo TEXT)""")
    hechos = {i for (i,) in o.execute("SELECT item_id FROM atrib")}
    t0 = time.time(); P = pasajes(c)
    print(f"pasajes: {len(P)} ({sum(1 for _, d in P.values() if d == 'cita')} por cita, "
          f"{sum(1 for _, d in P.values() if d == 'bm25')} por BM25) en {time.time() - t0:.0f} s", flush=True)
    q = "SELECT id, file_id, texto FROM mapa_items WHERE tipo='idea' " + ("ORDER BY random() LIMIT ?" if a.prueba else "ORDER BY id")
    filas = [r for r in c.execute(q, (a.prueba,) if a.prueba else ()) if r[0] in P and (a.prueba or r[0] not in hechos)]
    print(f"{len(filas)} ideas por atribuir", flush=True)
    key = (Path.home() / ".omlx_key").read_text().strip()

    def uno(r):
        iid, f, texto = r
        m = meta[f]
        prompt = PIDE.format(titulo=m["titulo_corto"], autor=f", de {m['autor']}" if m["autor"] else "",
                             trata=f" (libro sobre {TRATA[f]})" if f in TRATA else "",
                             nota=f"\nNota: {m['nota']}." if m["nota"] else "", pasaje=P[iid][0], idea=texto)
        return r, pedir(key, a.modelo, prompt)

    with cf.ThreadPoolExecutor(a.hilos) as ex:
        for n, fut in enumerate(cf.as_completed([ex.submit(uno, r) for r in filas]), 1):
            try:
                (iid, f, texto), res = fut.result()
            except Exception as e:
                print(f"ERROR {e}", flush=True); continue
            per = (res.get("persona") or "NADIE").strip()
            if a.prueba:
                print(f"\n[{meta[f]['titulo_corto'][:30]} · {P[iid][1]}] {texto[:110]}\n   → {per} ({res.get('como')})", flush=True)
            else:
                o.execute("INSERT OR REPLACE INTO atrib VALUES(?,?,?,?,?,?)", (iid, f, per, res.get("como"), P[iid][1], a.modelo))
                o.commit()
                if n % 25 == 0:
                    print(f"{n}/{len(filas)} · {(time.time() - t0) / 60:.1f} min · {per}", flush=True)
    if not a.prueba:
        print("hecho:", o.execute("SELECT persona, COUNT(*) FROM atrib GROUP BY persona ORDER BY 2 DESC LIMIT 25").fetchall())


if __name__ == "__main__":
    main()
