# -*- coding: utf-8 -*-
"""verificar.py: checks the finalcapital public shadow runs. Python 3, standard library only, no network.
(Comments in Spanish; messages in English.)

  python3 -I verificar.py --publico DIR                    # level 1: anyone. Recomputes every daily hash from the published body,
                                                           #          checks the chain, the day-0 announcement and the witnesses (X, .ots)
  python3 -I verificar.py --publico DIR --revelado DIR --config F [--nucleo DIR]       # level 2: auditor (revealed day packages)
  python3 -I verificar.py ... --originales ROOT            # level 3: original logs only grew since sealing

Level 1 needs, in DIR: cadena_huellas.csv, diario_publico.csv, cuerpos/<day>.json, anuncio_dia0.json, testigos.csv and
huellas/<day>.txt.ots. testigos.csv (fecha,fuente,huella) holds each hash AS IT APPEARED in X and in the .ots file: build it yourself from
the X posts. Every day needs an X witness and a .ots file; a missing or different witness is a failure (use --sin-testigos only for drills).
Check the .ots files themselves with the OpenTimestamps client: `ots verify huellas/<day>.txt.ots`.
Exit 0 if everything checks out; 1 otherwise.
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import sys

sys.dont_write_bytecode = True
AQUI = os.path.dirname(os.path.abspath(__file__))
GENESIS = "0" * 64
CAMPOS_PUB = ("fecha", "sombra", "indice", "pct_dia", "pct_acum", "indice_prudente", "pct_dia_prudente", "pct_acum_prudente", "avisos")
HOJAS_RECALCULO = ("premiums", "forced_selling", "weekend", "estado")     # más forced_selling_venue si el día la tiene


def canon(o):
    # idéntica a nucleo.canon (lo comprueba la prueba)
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def sha(b):
    return hashlib.sha256(b).hexdigest()


class Informe:
    def __init__(self):
        self.fallos, self.oks, self.avisos = [], 0, []

    def ok(self, cond, texto):
        if cond:
            self.oks += 1
        else:
            self.fallos.append(texto)
        return cond

    def aviso(self, texto):
        self.avisos.append(texto)


def _csv(ruta):
    if not os.path.isfile(ruta):
        return []
    with open(ruta, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def verificar_publico(pub, inf, sin_testigos=False):
    cadena = _csv(os.path.join(pub, "cadena_huellas.csv"))
    diario = _csv(os.path.join(pub, "diario_publico.csv"))
    inf.ok(bool(cadena), "cadena_huellas.csv missing or empty")
    falta = inf.aviso if sin_testigos else (lambda t: inf.ok(False, t))
    # anuncio del día 0: fija la configuración y el código de toda la cadena (O2, O10)
    an, sha_an = None, None
    ra = os.path.join(pub, "anuncio_dia0.json")
    if os.path.isfile(ra):
        b = open(ra, "rb").read()
        an, sha_an = json.loads(b.decode("utf-8")), sha(b)
    else:
        falta("anuncio_dia0.json missing: nothing fixes the rule and the code before day 0")
    testigos = {}
    for r in _csv(os.path.join(pub, "testigos.csv")):
        testigos.setdefault((r["fecha"], r["fuente"]), set()).add(r["huella"].strip().lower())
    if an is not None:
        propio = sha(open(os.path.abspath(__file__), "rb").read())
        print("verificar.py sha256 %s" % propio)
        inf.ok(propio == an.get("verificar_sha256"), "this verificar.py is not the one in the day-0 announcement (%s)" % propio[:16])
        for fuente in ("x", "ots"):
            t = testigos.get(("anuncio", fuente))
            if not t:
                falta("no %s witness for the day-0 announcement" % fuente)
            else:
                inf.ok(t == {sha_an}, "the day-0 announcement does not match its %s witness" % fuente)
    por_fecha, cuerpos = {}, {}
    prev, fecha_prev = GENESIS, None
    for r in cadena:
        f = r["fecha"]
        inf.ok(r["huella_prev"] == prev, "%s: previous hash is not the previous day's" % f)
        if fecha_prev:
            sig = (dt.date.fromisoformat(fecha_prev) + dt.timedelta(days=1)).isoformat()
            inf.ok(f == sig, "%s: gap or repeat in the chain (expected %s)" % (f, sig))
        elif an is not None:
            inf.ok(f == an.get("inicio"), "%s: the chain does not start on the announced day %s" % (f, an.get("inicio")))
        # O1: el cuerpo publicado da la huella
        rc = os.path.join(pub, "cuerpos", f + ".json")
        if not os.path.isfile(rc):
            inf.ok(False, "%s: published body cuerpos/%s.json missing" % (f, f))
        else:
            cu = json.loads(open(rc, "rb").read().decode("utf-8"))
            cuerpos[f] = cu
            inf.ok(sha(canon(cu)) == r["huella"], "%s: the published body does not give the published hash" % f)
            inf.ok(cu.get("fecha") == f and cu.get("prev") == r["huella_prev"], "%s: body date or previous hash differ from the chain" % f)
            inf.ok(cu.get("config_sha256") == r["config_sha256"] and cu.get("codigo_sha256") == r["codigo_sha256"],
                   "%s: config/code hash in the chain differ from the body" % f)
            if an is not None:
                inf.ok(cu.get("config_sha256") == an.get("config_sha256"), "%s: rule (config) differs from the day-0 announcement" % f)
                inf.ok(cu.get("codigo_sha256") == an.get("codigo_sha256"), "%s: code differs from the day-0 announcement" % f)
            if fecha_prev in cuerpos:
                for m, v in (cu.get("reglas") or {}).items():
                    if (cuerpos[fecha_prev].get("reglas") or {}).get(m) != v:
                        inf.aviso("%s: %s rule hash changed" % (f, m))
                        avs = " ".join(x["avisos"] for x in cu.get("publico", []))
                        inf.ok("%s rule changed" % m in avs, "%s: %s rule changed without a public notice" % (f, m))
        # testigos externos del día (O1)
        tx = testigos.get((f, "x"))
        if not tx:
            falta("%s: no X witness" % f)
        else:
            inf.ok(tx == {r["huella"]}, "%s: X witness differs from the chain" % f)
        if not os.path.isfile(os.path.join(pub, "huellas", f + ".txt.ots")):
            falta("%s: no OpenTimestamps proof huellas/%s.txt.ots" % (f, f))
        t = os.path.join(pub, "huellas", f + ".txt")
        if os.path.isfile(t):
            inf.ok(r["huella"] in open(t, encoding="utf-8").read(), "%s: huellas/%s.txt does not carry the chain hash" % (f, f))
        to = testigos.get((f, "ots"))
        if to:
            inf.ok(to == {r["huella"]}, "%s: .ots witness differs from the chain" % f)
        por_fecha[f] = r
        prev, fecha_prev = r["huella"], f
    # cola truncada: un testigo de un día que la cadena ya no tiene
    ult = cadena[-1]["fecha"] if cadena else ""
    for (f, fuente) in testigos:
        if f != "anuncio" and f > ult:
            inf.ok(False, "%s: there is a %s witness after the last day of the chain (%s): chain truncated" % (f, fuente, ult or "none"))
    # cifras: el diario es exactamente lo que encierra cada cuerpo, y los % cuadran con el índice
    ultimo = {}
    for r in diario:
        c = por_fecha.get(r["fecha"])
        inf.ok(c is not None and c["huella"] == r["huella_dia"] and c["huella_prev"] == r["huella_prev"],
               "%s %s: daily row does not match the chain" % (r["fecha"], r["sombra"]))
        cu = cuerpos.get(r["fecha"])
        if cu is not None:
            inf.ok({k: r[k] for k in CAMPOS_PUB} in cu.get("publico", []), "%s %s: published figures are not the hashed ones" % (r["fecha"], r["sombra"]))
        for suf in ("", "_prudente"):
            v = float(r["indice" + suf])
            a = ultimo.get((r["sombra"], suf), 100.0)
            tol = 0.006 + 100 * 0.0005 / max(min(a, v), 1e-9) * 2
            inf.ok(abs(float(r["pct_dia" + suf]) - 100 * (v / a - 1)) <= tol, "%s %s: pct_dia%s does not match the index" % (r["fecha"], r["sombra"], suf))
            inf.ok(abs(float(r["pct_acum" + suf]) - (v - 100)) <= tol, "%s %s: pct_acum%s does not match the index" % (r["fecha"], r["sombra"], suf))
            ultimo[(r["sombra"], suf)] = v
        inf.ok(float(r["indice_prudente"]) <= float(r["indice"]) + 1e-9 or "prudent above central" in r["avisos"],
               "%s %s: prudent above central without notice" % (r["fecha"], r["sombra"]))
    # lo que se lee en X y en la web tiene que ser lo que encierra el cuerpo
    web = {}
    rw = os.path.join(pub, "web_sombra.json")
    if os.path.isfile(rw):
        for nombre, filas in json.load(open(rw, encoding="utf-8")).get("sombras", {}).items():
            for x in filas:
                web[(x.get("fecha"), nombre)] = x
    for f, cu in cuerpos.items():
        rx = os.path.join(pub, "x", f + ".txt")
        if os.path.isfile(rx):
            tx = open(rx, encoding="utf-8").read()
            inf.ok("sha256 %s" % por_fecha[f]["huella"] in tx, "%s: x/%s.txt does not carry the day hash" % (f, f))
            for p_ in cu.get("publico", []):
                linea = next((l for l in tx.splitlines() if l.startswith(p_["sombra"] + " ")), "")
                bien = linea == "%s %s (%s%%; prudent %s%%)" % (p_["sombra"], p_["indice"], p_["pct_acum"], p_["pct_acum_prudente"])
                inf.ok(bien, "%s: x/%s.txt figures for %s are not the hashed ones" % (f, f, p_["sombra"]))
        for p_ in cu.get("publico", []):
            w = web.get((f, p_["sombra"]))
            if w is not None:
                inf.ok(all(w.get(k) == p_[k] for k in w if k in p_) and w.get("huella_dia") == por_fecha[f]["huella"],
                       "%s: web_sombra.json figures for %s are not the hashed ones" % (f, p_["sombra"]))
    for f, cu in cuerpos.items():
        n = sum(1 for r in diario if r["fecha"] == f)
        inf.ok(n == len(cu.get("publico", [])) and n > 0, "%s: %d rows in the daily file, body has %d" % (f, n, len(cu.get("publico", []))))
    return por_fecha, cuerpos


def _ficheros_hoja(d):
    out = {}
    for raiz, _, fs in os.walk(d):
        for f in fs:
            r = os.path.join(raiz, f)
            with open(r, "rb") as g:
                out[os.path.relpath(r, d).replace(os.sep, "/")] = g.read()
    return out


def verificar_revelado(rev, por_fecha, cuerpos, cfg, cfg_sha, raiz_orig, N, inf, permitir_otro_codigo=False):
    fechas = sorted(x for x in os.listdir(rev) if os.path.isfile(os.path.join(rev, x, "manifiesto.json")))
    inf.ok(bool(fechas), "no revealed packages in %s" % rev)
    fin_previo = {}
    for fecha in fechas:
        d = os.path.join(rev, fecha)
        man = json.load(open(os.path.join(d, "manifiesto.json"), encoding="utf-8"))
        sales = json.load(open(os.path.join(d, "sales.json"), encoding="utf-8"))
        datos = {}
        for hoja, sal in sales.items():
            fic = _ficheros_hoja(os.path.join(d, "hojas", hoja))
            datos[hoja] = fic
            shas = {rel: sha(b) for rel, b in fic.items()}
            inf.ok(shas == man["ficheros"].get(hoja), "%s: files of leaf %s are not the sealed ones" % (fecha, hoja))
            inf.ok(N.huella_hoja(hoja, sal, shas) == man["hojas"].get(hoja), "%s: leaf hash %s does not match" % (fecha, hoja))
        cuerpo = {k: man[k] for k in ("v", "fecha", "tipo", "prev", "config_sha256", "codigo_sha256", "publico", "hojas", "reglas")}
        h = sha(canon(cuerpo))
        inf.ok(h == man["huella"], "%s: the day hash does not come out of the manifest" % fecha)
        inf.ok(por_fecha.get(fecha, {}).get("huella") == h, "%s: recomputed hash is not the published one" % fecha)
        inf.ok(cuerpos.get(fecha) == cuerpo, "%s: the revealed body is not the published one" % fecha)
        if man.get("codigo", {}).get("nucleo.py") != sha(open(N.__file__, "rb").read()):
            (inf.aviso if permitir_otro_codigo else (lambda t: inf.ok(False, t)))(
                "%s: sealed with another nucleo.py; the local one is not the sealed one (R3)" % fecha)
        if cfg is not None:
            inf.ok(cfg_sha == man["config_sha256"], "%s: the given config is not the sealed one" % fecha)
        necesarias = list(HOJAS_RECALCULO) + [h for h in man["hojas"] if h == "forced_selling_venue"]
        if cfg is not None and all(x in sales for x in necesarias):
            est = json.loads(datos["estado"]["estado_inicio.json"].decode("utf-8"))
            paquete = {"%s/%s" % (hoja, rel): b for hoja, fic in datos.items() for rel, b in fic.items()}
            patas = N.leer_patas(paquete, cfg)
            est2, filas, _ = N.calcular_dia(est, fecha, patas, cfg, man["reglas"])
            extra = []
            if "calculo" in datos:
                c = json.loads(datos["calculo"]["calculo.json"].decode("utf-8"))
                extra = c.get("avisos_extra", [])
                inf.ok(canon(c["estado_fin"]) == canon(est2), "%s: recomputed end state is not the sealed one" % fecha)
                fin_previo[fecha] = c["estado_fin"]
            for fila in filas:
                fila["avisos"] = "; ".join([x for x in [fila["avisos"]] + list(extra) if x])
            pub = N.filas_publicas(cfg, filas, float(cfg["K"]))
            if "calculo" in datos:
                inf.ok(pub == man["publico"], "%s: recomputed figures are not the published ones" % fecha)
            else:
                quita = lambda fs: [{k: v for k, v in f.items() if k != "avisos"} for f in fs]  # noqa: E731
                inf.ok(quita(pub) == quita(man["publico"]), "%s: recomputed figures are not the published ones" % fecha)
            ayer = (dt.date.fromisoformat(fecha) - dt.timedelta(days=1)).isoformat()
            if ayer in fin_previo:
                inf.ok(canon(fin_previo[ayer]) == canon(est), "%s: start state is not the previous day's end state" % fecha)
        elif cfg is not None:
            inf.aviso("%s: no recomputation (needs leaves %s)" % (fecha, ", ".join(necesarias)))
        if raiz_orig and cfg is not None:
            bases = N.bases_hojas(cfg)
            for hoja, org in man.get("origen", {}).items():
                if not org or hoja not in bases:
                    continue
                for rel, o in org.items():
                    r = os.path.join(raiz_orig, bases[hoja], rel)
                    if not os.path.isfile(r):
                        inf.aviso("%s: original %s/%s not found" % (fecha, hoja, rel))
                        continue
                    with open(r, "rb") as g:
                        b = g.read(o["bytes"])
                    inf.ok(len(b) == o["bytes"] and sha(b) == o["sha256"], "%s: original %s/%s changed inside since sealing" % (fecha, hoja, rel))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--publico", required=True)
    ap.add_argument("--sin-testigos", action="store_true", help="drills only: missing witnesses/announcement become warnings")
    ap.add_argument("--revelado", default=None)
    ap.add_argument("--config", default=None)
    ap.add_argument("--nucleo", default=AQUI, help="folder with the auditor's nucleo.py (level 2)")
    ap.add_argument("--originales", default=None)
    ap.add_argument("--permitir-otro-codigo", action="store_true")
    a = ap.parse_args(argv)
    inf = Informe()
    por_fecha, cuerpos = verificar_publico(a.publico, inf, a.sin_testigos)
    if a.revelado:
        import importlib.util  # solo nivel 2: el auditor recibe nucleo.py con su acuerdo
        spec = importlib.util.spec_from_file_location("nucleo_auditor", os.path.join(os.path.abspath(a.nucleo), "nucleo.py"))
        N = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(N)
        cfg = cfg_sha = None
        if a.config:
            b = open(a.config, "rb").read()
            cfg, cfg_sha = json.loads(b.decode("utf-8")), sha(b)
        verificar_revelado(a.revelado, por_fecha, cuerpos, cfg, cfg_sha, a.originales, N, inf, a.permitir_otro_codigo)
    for x in inf.avisos:
        print("warning: " + x)
    for x in inf.fallos:
        print("FAIL: " + x)
    print("%d checks ok, %d failed, %d days in the chain" % (inf.oks, len(inf.fallos), len(por_fecha)))
    return 0 if not inf.fallos else 1


if __name__ == "__main__":
    sys.exit(main())
