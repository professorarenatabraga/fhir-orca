"""Diagnóstico pós-hoc do experimento final.

Somente leitura sobre os dados congelados do experimento final
(experiment/executor/evidence/final_run/ e experiment/analysis/FINAL_RESULTS.json).
Nenhum resultado confirmatório é recalculado ou alterado: este script apenas
tabula informações já registradas durante a execução (portão x avaliador
externo, causa dos HTTP 400, composição das 116 observações, custo da
validação, dados da Figura 3).

Uso (a partir da raiz do repositório):
    python3 experiment/post_hoc/diagnostico_pos_hoc.py
Saídas em experiment/post_hoc/: diagnostico_pos_hoc.json e figura3_dados.csv
"""
import collections
import csv
import json
import os
import re
import statistics as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RUN = os.path.join(ROOT, "experiment/executor/evidence/final_run")
FINAL = os.path.join(ROOT, "experiment/analysis/FINAL_RESULTS.json")
E2 = os.path.join(ROOT, "experiment/e2_adaptability/E2_RESULTS.json")
OUT = os.path.dirname(os.path.abspath(__file__))

FHIR_DATE = re.compile(r"^[0-9]{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12][0-9]|3[01]))?)?$")


def load_ledger():
    """Último registro (já com avaliação externa) de cada unidade de execução."""
    last = {}
    with open(os.path.join(RUN, "checkpoint.jsonl")) as fh:
        for line in fh:
            d = json.loads(line)
            if not d.get("external_evaluation_pending"):
                last[d["unit_key"]] = d
    return last


def outcomes(d):
    if d["side"] == "A":
        yield "A", d
    else:
        yield from d["outcomes"].items()


def bad_dates(x):
    out = []
    if isinstance(x, dict):
        for k, v in x.items():
            if k in ("birthDate", "valueDate") and isinstance(v, str) and not FHIR_DATE.match(v):
                out.append((k, v))
            else:
                out += bad_dates(v)
    elif isinstance(x, list):
        for v in x:
            out += bad_dates(v)
    return out


def quart(a):
    q = st.quantiles(a, n=4)
    return {"n": len(a), "mediana": st.median(a), "q1": q[0], "q3": q[2]}


def main():
    ledger = load_ledger()
    res = {"n_unidades": len(ledger)}

    # 1. Portão x avaliador externo, por provedor e condição (nível de execução)
    cross = collections.Counter()
    exec_fail = collections.Counter()
    for d in ledger.values():
        for cond, x in outcomes(d):
            key = f"{d['provider']}|{cond}"
            if x.get("execution_failed"):
                exec_fail[key + "|" + (x.get("execution_failure_reason") or "")[:8]] += 1
                continue
            conf = bool(x.get("externally_structurally_accepted")) and bool(x.get("externally_terminology_accepted"))
            cross[f"{key}|{'entregue' if x['delivered'] else 'bloqueado'}|{'conforme' if conf else 'nao_conforme'}"] += 1
            if not conf:
                tipo = ("estrutural" if not x.get("externally_structurally_accepted") else "") + \
                       ("+terminologica" if not x.get("externally_terminology_accepted") else "")
                cross[f"{key}|nao_conforme_tipo|{tipo.strip('+')}"] += 1
    res["portao_x_avaliador_execucoes"] = dict(sorted(cross.items()))
    res["falhas_de_execucao_llm"] = dict(exec_fail)

    # 2. Distribuição por caso (5 repetições) das entregas de C com Gemini
    per_case = collections.defaultdict(list)
    per_q = collections.Counter()
    gate_reasons = collections.Counter()
    fmt = collections.Counter()
    for d in ledger.values():
        if d["side"] != "BC":
            continue
        c = d["outcomes"]["C"]
        if c.get("execution_failed"):
            continue
        p = d["provider"]
        per_case[(p, d["case_id"])].append(c["delivered"])
        per_q[f"{p}|{d['questionnaire']}|{'entregue' if c['delivered'] else 'bloqueado'}"] += 1
        for r in c.get("gate_reject_reasons") or []:
            gate_reasons[re.sub(r"\(.*", "", str(r)).strip()] += 1
        bundle = json.load(open(os.path.join(RUN, p, f"{d['case_id']}__rep{d['repetition']}", "C_bundle.json")))
        bd = bad_dates(bundle)
        fmt[f"{p}|{'entregue' if c['delivered'] else 'bloqueado'}|{'data_fora_do_formato_FHIR' if bd else 'datas_ok'}"] += 1
    dist = collections.Counter()
    for (p, _), v in per_case.items():
        dist[f"{p}|{sum(v)}_de_{len(v)}_entregues"] += 1
    res["C_entregas_por_caso"] = dict(sorted(dist.items()))
    res["C_por_questionnaire"] = dict(sorted(per_q.items()))
    res["C_motivos_registrados_pelo_portao"] = dict(gate_reasons)
    res["C_formato_de_data_x_decisao"] = dict(sorted(fmt.items()))

    # 3. Corpo das respostas HTTP 400 gravado no log da execução
    log = open(os.path.join(RUN, "run_log.txt")).read()
    diag = re.findall(r'retornou HTTP 400.*?"diagnostics"\s*:\s*"(HAPI-\d+:[^"]*?Error was: HAPI-\d+: \[element=\\"(\w+)\\"\])', log, re.S)
    res["http400_no_log"] = {
        "total": log.count("retornou HTTP 400"),
        "por_elemento": dict(collections.Counter(e for _, e in diag)),
        "mensagem_tipo": "HAPI-0450: Failed to parse request body as JSON resource. Error was: HAPI-1821: "
                         "[element=...] Invalid attribute value \"DD/MM/AAAA\": Invalid date/time format",
    }

    # 4. Custo da validação (duração registrada por estágio) e duração de A
    dur = collections.defaultdict(list)
    for d in ledger.values():
        for cond, x in outcomes(d):
            if cond in ("A", "C") and not x.get("execution_failed"):
                dur[f"{d['provider']}|{cond}"].append(x["duration_seconds"])
    res["duracao_segundos"] = {k: quart(v) for k, v in sorted(dur.items())}

    # 5. Números do modelo/bootstrap já congelados, para as tabelas
    fr = json.load(open(FINAL))
    cf, sf = fr["confirmatory_family"], fr["secondary_family"]

    def pick(block):
        m = block["primary_mixed_model"]
        w = block["secondary_wilcoxon"]
        return {
            "coef_logit": m["architecture_coef"], "ic95_logit": m["architecture_ci95"],
            "p_unicaudal": m["p_one_sided"], "p_interacao": m["llm_interaction_p"],
            "n_grupos": m["n_cases"], "n_obs": m["n_obs"],
            "dif_absoluta_agregada": w["pooled"]["mean_diff"], "ic95_bootstrap_agregado": w["pooled"]["diff_ci95"],
            "por_provedor": {p: {"media_x": v["mean_x"], "media_y": v["mean_y"], "dif": v["mean_diff"], "ic95": v["diff_ci95"]}
                             for p, v in w["by_provider"].items()},
        }

    res["tabela2"] = {"H1": pick(cf["H1"]), "H2_C_vs_A": pick(cf["H2"]["C_vs_A"]), "H2_C_vs_B": pick(cf["H2"]["C_vs_B"]),
                      "holm": {"H1": cf["H1"]["holm_adjusted_p"], "H2": cf["H2"].get("holm_adjusted_p")}}
    res["tabela4"] = {h: {c: pick(sf[h][c]) for c in ("C_vs_A", "C_vs_B")} for h in ("H3", "H4")}

    # 6. E2: linhas alteradas por condição
    e2 = json.load(open(E2))["scenarios"]
    res["e2_linhas"] = {s: {c: {"arquivos": v[c]["files_changed"], "mais": v[c]["loc_added"], "menos": v[c]["loc_removed"],
                                "artefato": os.path.basename(v[c]["artifacts_affected"][0].split(" ")[0])}
                            for c in "ABC"} for s, v in e2.items()}

    # 7. Dados da Figura 3 (UPR por condição e provedor, nível de caso)
    rows = []
    desc = fr["descriptive"]["by_provider_condition"]
    upr = {("openai", "A"): cf["H2"]["C_vs_A"]["secondary_wilcoxon"]["by_provider"]["openai"]["mean_y"],
           ("gemini", "A"): cf["H2"]["C_vs_A"]["secondary_wilcoxon"]["by_provider"]["gemini"]["mean_y"],
           ("openai", "B"): cf["H2"]["C_vs_B"]["secondary_wilcoxon"]["by_provider"]["openai"]["mean_y"],
           ("gemini", "B"): cf["H2"]["C_vs_B"]["secondary_wilcoxon"]["by_provider"]["gemini"]["mean_y"],
           ("openai", "C"): cf["H2"]["C_vs_A"]["secondary_wilcoxon"]["by_provider"]["openai"]["mean_x"],
           ("gemini", "C"): cf["H2"]["C_vs_A"]["secondary_wilcoxon"]["by_provider"]["gemini"]["mean_x"]}
    names = {"openai": "OpenAI (gpt-4o-mini)", "gemini": "Gemini (gemini-3.6-flash)"}
    for cond in "ABC":
        for p in ("openai", "gemini"):
            rows.append([cond, names[p], f"{upr[(p, cond)]:.3f}".replace(".", ","),
                         f"{desc[p][cond]['persistence_coverage']:.3f}".replace(".", ","),
                         desc[p][cond]["n_cases"]])
    with open(os.path.join(OUT, "figura3_dados.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["Condicao", "Provedor", "Taxa_de_Persistencia_Insegura", "Cobertura_de_Persistencia", "n_casos"])
        w.writerows(rows)
    res["figura3"] = rows

    with open(os.path.join(OUT, "diagnostico_pos_hoc.json"), "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1)
    print(json.dumps({k: res[k] for k in ("portao_x_avaliador_execucoes", "C_entregas_por_caso", "C_formato_de_data_x_decisao",
                                          "http400_no_log", "falhas_de_execucao_llm")}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
