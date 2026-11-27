# app/fhir/mappers.py
def to_patient(resource_state) -> dict:
    return {
      "resourceType": "Patient",
      "identifier": [
         {"system": "http://gov.br/cpf", "value": resource_state.get("cpf")},
         {"system": "http://gov.br/cns", "value": resource_state.get("cns")},
       ],
      "name": [{"use":"official","text":resource_state.get("nome")}],
      "gender": resource_state.get("genero"),   # 'male'|'female'|'other'|'unknown'
      "birthDate": resource_state.get("nascimento")
    }

def to_questionnaire_response(state) -> dict:
    items = []
    # exemplo: tabagismo, álcool, exposição solar, sintomas...
    if "tabagismo" in state:
        items.append({"linkId":"tabagismo","answer":[{"valueBoolean":bool(state["tabagismo"])}]})
    return {"resourceType":"QuestionnaireResponse","status":"completed","item":items}
