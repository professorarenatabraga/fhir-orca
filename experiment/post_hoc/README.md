# Análises pós-hoc

Análises complementares feitas depois do congelamento do protocolo, sobre os
dados já registrados do experimento final. Não alteram nenhum resultado
confirmatório e estão identificadas como pós-hoc no artigo (Seção 2.6).

| Script | Análise | Saídas |
|---|---|---|
| `diagnostico_pos_hoc.py` | Diagnóstico dos bloqueios do portão (causa das respostas HTTP 400 do `$validate`), portão x avaliador externo, composição das observações, custo da validação e dados da Figura 3 | `diagnostico_pos_hoc.json`, `figura3_dados.csv` |
| `sensibilidade_epsilon.py` | Sensibilidade à correção de continuidade aplicada a proporções 0 ou 1 antes da transformação logit (ε = 1e-4, 1e-3, 1e-2, 1e-1) | `sensibilidade_epsilon.json` |

## Como executar

A partir da raiz do repositório:

```bash
python3 experiment/post_hoc/diagnostico_pos_hoc.py
```

A análise de sensibilidade usa a mesma imagem Docker da análise congelada
(ver `experiment/analysis/README.md`):

```bash
docker run --rm -v "$PWD":/repo -w /repo --entrypoint python3 \
    fhir-chat-orca-analysis:v1 -m experiment.post_hoc.sensibilidade_epsilon
```
