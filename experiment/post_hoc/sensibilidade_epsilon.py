"""Análise de sensibilidade (suplementar, pós-hoc) à correção de continuidade
aplicada a proporções iguais a 0 ou 1 antes da transformação logit.

Roda a MESMA análise congelada (experiment.analysis.run_analysis.analyze), sem
alterar o código congelado: apenas substitui, em memória, a constante _EPS de
experiment/analysis/mixed_model.py (valor pré-especificado: 1e-4). O valor
0,1 corresponde a 1/(2n) com n = 5 repetições por caso.

Uso (Docker isolado, a partir da raiz do repositório):
    docker run --rm -v "$PWD":/repo -w /repo --entrypoint python3 \
        fhir-chat-orca-analysis:v1 -m experiment.post_hoc.sensibilidade_epsilon
Saída: experiment/post_hoc/sensibilidade_epsilon.json
"""
import json
from pathlib import Path

from experiment.analysis import mixed_model
from experiment.analysis.loader import load_case_rows
from experiment.analysis.run_analysis import analyze

CHECKPOINT = Path("experiment/executor/evidence/final_run/checkpoint.jsonl")
OUT = Path("experiment/post_hoc/sensibilidade_epsilon.json")
EPSILONS = [1e-4, 1e-3, 1e-2, 1e-1]


def summarize(block):
    m = block["primary_mixed_model"]
    return {"coef_logit": m.get("architecture_coef"), "ic95": m.get("architecture_ci95"),
            "p_unicaudal": m.get("p_one_sided"), "p_interacao": m.get("llm_interaction_p"),
            "convergiu": m.get("converged")}


def main():
    rows = load_case_rows(CHECKPOINT)
    out = {}
    for eps in EPSILONS:
        mixed_model._EPS = eps
        r = analyze(rows)
        cf, sf = r["confirmatory_family"], r["secondary_family"]
        out[str(eps)] = {
            "H1_B_vs_A": summarize(cf["H1"]), "H1_holm": cf["H1"]["holm_adjusted_p"],
            "H2_C_vs_A": summarize(cf["H2"]["C_vs_A"]), "H2_C_vs_B": summarize(cf["H2"]["C_vs_B"]),
            "H2_holm": cf["H2"].get("holm_adjusted_p"),
            "H3_C_vs_A": summarize(sf["H3"]["C_vs_A"]), "H3_C_vs_B": summarize(sf["H3"]["C_vs_B"]),
            "H3_holm": sf["H3"].get("holm_adjusted_p"),
            "H4_C_vs_A": summarize(sf["H4"]["C_vs_A"]), "H4_holm": sf["H4"].get("holm_adjusted_p"),
        }
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    for eps, v in out.items():
        print(f"eps={eps}: H1 coef={v['H1_B_vs_A']['coef_logit']:.3f} p_holm={v['H1_holm']:.3g} | "
              f"H2 C-A coef={v['H2_C_vs_A']['coef_logit']:.3f} C-B coef={v['H2_C_vs_B']['coef_logit']:.3f} "
              f"p_holm={v['H2_holm']:.3g} | H3 p_holm={v['H3_holm']:.3g} | H4 C-A coef={v['H4_C_vs_A']['coef_logit']:.3f} "
              f"p_holm={v['H4_holm']:.3g}")


if __name__ == "__main__":
    main()
