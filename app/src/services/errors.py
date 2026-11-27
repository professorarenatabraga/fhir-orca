# app/src/services/errors.py
from typing import Any, Dict, List, Optional


class SessionNotFoundError(Exception):
    pass


class ValidationRejectedError(ValueError):
    """
    Levantado quando evaluate_validation_policy e/ou evaluate_terminology_policy
    (Fases 2.2/2.3) rejeitam a submissão. Continua sendo um ValueError (rotas
    que só sabem tratar ValueError genérico ainda funcionam, viram 400), mas
    carrega os artefatos já computados — QuestionnaireResponse, trace, o
    veredito por recurso e por código terminológico — porque eles são
    cientificamente relevantes mesmo quando a persistência é abortada. Sem
    isso, um erro de validação descartaria justamente os dados que explicam
    por que a rejeição aconteceu.
    """

    def __init__(
        self,
        reasons: List[str],
        mode: str,
        questionnaire_response: Dict[str, Any],
        trace: List[Dict[str, Any]],
        validation: List[Dict[str, Any]],
        terminology_validation: Optional[List[Dict[str, Any]]] = None,
    ):
        self.reasons = reasons
        self.mode = mode
        self.questionnaire_response = questionnaire_response
        self.trace = trace
        self.validation = validation
        self.terminology_validation = terminology_validation or []
        super().__init__(f"Validação de instância FHIR falhou (modo={mode}): {'; '.join(reasons)}")

    def to_dict(self) -> Dict[str, Any]:
        # 'message' (não 'detail') deliberadamente: isto vira o valor de
        # HTTPException(detail=...) na rota, então um campo interno chamado
        # 'detail' duplicaria/aninharia com a própria chave 'detail' que o
        # FastAPI já usa no corpo da resposta ({"detail": {...}}).
        return {
            "message": str(self),
            "validation_mode": self.mode,
            "reasons": self.reasons,
            "questionnaire_response": self.questionnaire_response,
            "trace": self.trace,
            "validation": self.validation,
            "terminology_validation": self.terminology_validation,
        }
