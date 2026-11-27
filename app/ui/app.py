# app/ui/app.py
import os
import streamlit as st
import requests
import json
import pandas as pd

# -----------------------------
# Config da página e da API
# -----------------------------
st.set_page_config(layout="wide", page_title="Console de Desenvolvimento - Chatbot FHIR")

API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000")  # dentro do compose, use http://api:8000

# -----------------------------
# Helpers
# -----------------------------
def _safe_get(dct, *keys, default=None):
    """Tenta devolver o primeiro campo existente em dct, na ordem das keys"""
    for k in keys:
        # permite navegar por caminho "a.b.c" se necessário
        if "." in k:
            cur = dct
            ok = True
            for part in k.split("."):
                if isinstance(cur, dict) and part in cur:
                    cur = cur[part]
                else:
                    ok = False
                    break
            if ok:
                return cur
        else:
            if isinstance(dct, dict) and k in dct:
                return dct[k]
    return default

def _show_api_error(resp: requests.Response, prefix: str = "Erro"):
    try:
        payload = resp.json()
    except Exception:
        payload = resp.text
    st.error(f"{prefix} (HTTP {resp.status_code})")
    st.code(payload)

def fetch_artifacts(artifact_type: str | None = None, force: bool = False) -> list[dict]:
    """
    Busca artefatos da API e guarda em st.session_state.artifacts (cache).
    - Se force=False, usa o cache quando existir.
    - Se artifact_type vier, filtra na API; se já tiver cache e force=False, filtra localmente.
    """
    # tenta usar cache
    if not force and 'artifacts' in st.session_state:
        arts = st.session_state.artifacts
        return [a for a in arts if a.get('type') == artifact_type] if artifact_type else arts

    # busca da API
    try:
        params = {'type': artifact_type} if artifact_type else None
        resp = requests.get(f"{API_BASE_URL}/artifacts/list", params=params)
        if resp.ok:
            arts = resp.json()
            # dedup por id
            seen, deduped = set(), []
            for a in arts:
                aid = a.get('id')
                if aid in seen:
                    continue
                seen.add(aid)
                deduped.append(a)
            st.session_state.artifacts = deduped
            return deduped
        else:
            _show_api_error(resp, "Erro ao buscar artefatos")
            return []
    except requests.exceptions.ConnectionError as e:
        st.error(f"Não foi possível conectar à API em {API_BASE_URL}.")
        st.code(str(e))
        return []

# -----------------------------
# Página: Artefatos FHIR
# -----------------------------
def page_artifacts():
    import hashlib

    st.header("Gerenciador de Artefatos FHIR")
    st.caption(f"API_BASE_URL: {API_BASE_URL}")
    st.write("Faça o upload e gerencie os 'roteiros' (Questionnaires, ValueSets, etc.) do seu chatbot.")

    TYPE_OPTIONS = ["Questionnaire", "ValueSet", "StructureDefinition", "CodeSystem"]

    # ------------------ estado ------------------
    if "art_auto" not in st.session_state:
        st.session_state.art_auto = {"type": "", "url": "", "version": ""}
    if "art_last_hash" not in st.session_state:
        st.session_state.art_last_hash = None
    if "art_pending_bytes" not in st.session_state:
        st.session_state.art_pending_bytes = None
    if "art_pending_name" not in st.session_state:
        st.session_state.art_pending_name = None

    # opções de UX
    colA, colB = st.columns([1, 1])
    with colA:
        lock_fields = st.toggle("Travar campos com valores do JSON", value=True, help="Se ligado, os campos ficam somente leitura.")
    with colB:
        auto_upload = st.toggle("Upload automático ao selecionar arquivo", value=False, help="Envia para a API assim que escolher o arquivo.")

    # ------------------ uploader ------------------
    uploaded_file = st.file_uploader("Selecione o arquivo .json do artefato FHIR", type="json", key="artifact_uploader")

    def _sha256(b: bytes) -> str:
        return hashlib.sha256(b).hexdigest()

    def _detect_from_file(file) -> tuple[dict, str]:
        raw = file.getvalue()
        meta = json.loads(raw.decode("utf-8"))
        return meta, _sha256(raw)

    # ao selecionar arquivo, extrai resourceType/url/version
    if uploaded_file is not None:
        try:
            meta, file_hash = _detect_from_file(uploaded_file)
            if file_hash != st.session_state.art_last_hash:
                st.session_state.art_last_hash = file_hash
                st.session_state.art_pending_bytes = uploaded_file.getvalue()
                st.session_state.art_pending_name = uploaded_file.name

                st.session_state.art_auto = {
                    "type": meta.get("resourceType", "") or "",
                    "url": meta.get("url", "") or "",
                    "version": meta.get("version", "") or ""
                }

                st.success("Campos preenchidos automaticamente a partir do arquivo.")
                with st.expander("Metadados detectados do arquivo", expanded=False):
                    st.json({
                        "resourceType": st.session_state.art_auto["type"],
                        "url": st.session_state.art_auto["url"],
                        "version": st.session_state.art_auto["version"]
                    })

                # upload automático opcional
                if auto_upload:
                    _type = st.session_state.art_auto["type"] or None
                    _url = st.session_state.art_auto["url"] or None
                    _ver = st.session_state.art_auto["version"] or None

                    if not _type or not _url:
                        st.warning("O JSON não tem 'resourceType' e/ou 'url'. Ajuste manualmente abaixo e envie.")
                    else:
                        try:
                            files = {'file': (st.session_state.art_pending_name, st.session_state.art_pending_bytes, 'application/json')}
                            params = {'type': _type, 'url': _url, 'version': _ver}
                            resp = requests.post(f"{API_BASE_URL}/artifacts/upload-file", params=params, files=files)
                            if resp.ok:
                                st.success("Artefato enviado com sucesso (upload automático)!")
                                st.json(resp.json())
                            else:
                                try:
                                    payload = resp.json()
                                except Exception:
                                    payload = resp.text
                                st.error(f"Erro no upload automático (HTTP {resp.status_code})")
                                st.code(payload)
                        except requests.exceptions.ConnectionError as e:
                            st.error(f"Não foi possível conectar à API em {API_BASE_URL}.")
                            st.code(str(e))

        except json.JSONDecodeError as e:
            st.error(f"JSON inválido: {e}")
        except Exception as e:
            st.error(f"Erro ao processar o arquivo: {e}")

    # ------------------ formulário manual (com auto-preenchimento) ------------------
    with st.form("upload_form", clear_on_submit=False):
        st.subheader("Fazer Upload de Novo Artefato")

        detected_type = st.session_state.art_auto.get("type", "")
        detected_url = st.session_state.art_auto.get("url", "")
        detected_version = st.session_state.art_auto.get("version", "")

        default_index = TYPE_OPTIONS.index(detected_type) if detected_type in TYPE_OPTIONS else 0

        artifact_type = st.selectbox(
            "Tipo do Artefato",
            TYPE_OPTIONS,
            index=default_index,
            key="artifact_type_form",
            disabled=lock_fields and bool(detected_type)
        )
        artifact_url = st.text_input(
            "URL Canônica do Artefato (ID único)",
            value=detected_url,
            placeholder="http://meusistema.com/fhir/Questionnaire/rastreio-cb",
            key="artifact_url_form",
            disabled=lock_fields and bool(detected_url)
        )
        artifact_version = st.text_input(
            "Versão (opcional)",
            value=detected_version,
            key="artifact_version_form",
            disabled=lock_fields and (detected_version is not None)
        )

        # alerta de divergência entre o selecionado e o que veio do arquivo
        if uploaded_file is not None and detected_type and artifact_type != detected_type:
            st.warning(
                f"O arquivo indica resourceType='{detected_type}', mas você selecionou '{artifact_type}'. "
                f"Alinhe os valores para evitar inconsistências."
            )

        submitted = st.form_submit_button(
            "Fazer Upload",
            key="btn_submit_upload_artifact"
        )
        if submitted:
            if uploaded_file is None or st.session_state.art_pending_bytes is None:
                st.warning("Selecione um arquivo .json antes de enviar.")
            elif not (artifact_url or "").strip():
                st.warning("Informe a URL canônica do artefato (ou deixe o JSON fornecer).")
            else:
                try:
                    files = {'file': (st.session_state.art_pending_name, st.session_state.art_pending_bytes, 'application/json')}
                    params = {
                        'type': artifact_type or None,
                        'url': artifact_url or None,
                        'version': artifact_version or None
                    }
                    resp = requests.post(f"{API_BASE_URL}/artifacts/upload-file", params=params, files=files)
                    if resp.ok:
                        st.success("Artefato enviado com sucesso!")
                        st.json(resp.json())
                    else:
                        try:
                            payload = resp.json()
                        except Exception:
                            payload = resp.text
                        st.error(f"Erro no upload (HTTP {resp.status_code})")
                        st.code(payload)
                except requests.exceptions.ConnectionError as e:
                    st.error(f"Não foi possível conectar à API em {API_BASE_URL}.")
                    st.code(str(e))

    # ------------------ listagem ------------------
    st.markdown("---")
    st.subheader("Artefatos Registrados")

    reload_clicked = st.button(
        "Recarregar Lista de Artefatos",
        key="btn_reload_artifacts",
        use_container_width=True
    )

    if reload_clicked or ('artifacts' not in st.session_state):
        try:
            resp = requests.get(f"{API_BASE_URL}/artifacts/list")
            if resp.ok:
                arts = resp.json()

                # (opcional) dedup por id para garantir
                seen = set()
                deduped = []
                for a in arts:
                    aid = a.get('id')
                    if aid in seen:
                        continue
                    seen.add(aid)
                    deduped.append(a)

                st.session_state.artifacts = deduped
                if not deduped:
                    st.info("Nenhum artefato encontrado.")
            else:
                _show_api_error(resp, "Erro ao buscar artefatos")
        except requests.exceptions.ConnectionError as e:
            st.error(f"Não foi possível conectar à API em {API_BASE_URL}.")
            st.code(str(e))

    if st.session_state.get('artifacts'):
        for i, artifact in enumerate(st.session_state.artifacts):
            with st.expander(f"**ID:** `{artifact.get('id')}` – **Tipo:** `{artifact.get('type')}`"):
                st.json(artifact.get('content', {}))

                # key única com índice + id
                if st.button("Deletar", key=f"btn_del_{i}_{artifact.get('id')}"):
                    params = {'url': artifact.get('url'), 'version': artifact.get('version')}
                    del_resp = requests.delete(f"{API_BASE_URL}/artifacts/delete", params=params)
                    if del_resp.ok:
                        st.success(f"Artefato {artifact.get('id')} deletado. Recarregue a lista.")
                        st.session_state.pop('artifacts', None)
                        st.rerun()
                    else:
                        _show_api_error(del_resp, "Erro ao deletar artefato")

# -----------------------------
# Página: Sessões salvas
# -----------------------------
def page_sessions():
    st.header("Visualizador de Sessões de Conversa")
    st.caption(f"API_BASE_URL: {API_BASE_URL}")
    st.write("Inspecione o estado das conversas salvas no MongoDB.")

    if st.button("Recarregar Sessões"):
        try:
            resp = requests.get(f"{API_BASE_URL}/conversation/sessions/list")
            if resp.ok:
                st.session_state.sessions = resp.json()
                if not st.session_state.sessions:
                    st.info("Nenhuma sessão encontrada.")
            else:
                _show_api_error(resp, "Erro ao buscar sessões")
        except requests.exceptions.ConnectionError as e:
            st.error(f"Não foi possível conectar à API em {API_BASE_URL}.")
            st.code(str(e))
        except Exception as e:
            st.warning(
                "Funcionalidade possivelmente não implementada no backend? Endpoint `GET /conversation/sessions/list` "
                "pode estar ausente."
            )
            st.code(str(e))

    if st.session_state.get('sessions'):
        for session in st.session_state.sessions:
            session_id = _safe_get(session, "session_id", "id", default="(sem id)")
            with st.expander(f"**Session ID:** `{session_id}`"):
                col1, col2 = st.columns(2)
                with col1:
                    st.subheader("Dados Coletados (`filled`)")
                    st.json(session.get('filled', {}))
                with col2:
                    st.subheader("Slots Pendentes (`pending`)")
                    st.write(session.get('pending', []))

                st.subheader("Histórico da Conversa")
                history = session.get('history', [])
                for msg in history:
                    role = "user" if msg.get("from") == "user" else "assistant"
                    with st.chat_message(role):
                        st.markdown(msg.get("text"))

# -----------------------------
# Página: Simulador de Chat
# -----------------------------
def page_chat_simulator():
    st.header("Simulador de Chat Interativo")
    st.sidebar.subheader("Controle da Simulação")
    st.sidebar.caption(f"API_BASE_URL: {API_BASE_URL}")

    # --- estado da UI ---
    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "session_id" not in st.session_state:
        st.session_state.session_id = None

    st.sidebar.caption(f"SESSION_ID: {st.session_state.get('session_id')}")

    # --- Questionnaires para o dropdown (com cache e reload) ---
    q_list = fetch_artifacts("Questionnaire")  # usa cache
    if st.sidebar.button("Recarregar Questionnaires", key="sb_reload_qs"):
        q_list = fetch_artifacts("Questionnaire", force=True)  # força refresh

    # monta opções únicas no formato url|versão (quando houver)
    q_options = sorted({
        f"{a.get('url')}{'|' + a.get('version') if a.get('version') else ''}"
        for a in q_list if a.get("url")
    })

    if q_options:
        questionnaire_url = st.sidebar.selectbox(
            "Questionnaires disponíveis",
            options=q_options,
            key="sb_q_select"
        )
    else:
        # fallback quando não há NENHUM Questionnaire salvo
        questionnaire_url = st.sidebar.text_input(
            "URL do Questionnaire para Iniciar",
            value="https://fhir.fabrica.inf.ufg.br/ig/Questionnaire/paciente-cb",
            key="sb_q_url_fallback"
        )
        st.sidebar.info("Nenhum Questionnaire encontrado. Suba um em 'Gerenciador de Artefatos FHIR'.")

    # guard-rail: evita iniciar com ValueSet por engano
    if "/ValueSet/" in questionnaire_url:
        st.sidebar.error("A URL informada é de um ValueSet. Selecione/Informe um Questionnaire.")

    # --- iniciar sessão ---
    if st.sidebar.button("Iniciar Nova Sessão", key="sb_btn_start_session"):
        st.session_state.messages = []
        payload = {"profile_url": questionnaire_url}
        try:
            resp = requests.post(f"{API_BASE_URL}/conversation/sessions", json=payload)
            if resp.status_code == 201:
                data = resp.json()
                sid = _safe_get(data, "session_id", "id", "session.id")
                first_msg = _safe_get(data, "response", "next_question", "message", "first_question")
                if sid:
                    st.session_state.session_id = sid
                    if first_msg:
                        st.session_state.messages.append({"role": "assistant", "content": first_msg})
                    st.success(f"Nova sessão iniciada: {st.session_state.session_id}")
                else:
                    st.error("Resposta inesperada da API ao criar sessão (faltou session_id/id).")
                    st.json(data)
            else:
                _show_api_error(resp, "Erro ao iniciar sessão")
        except requests.exceptions.ConnectionError as e:
            st.error(f"Não foi possível conectar à API em {API_BASE_URL}.")
            st.code(str(e))

    # --- sem sessão → input desabilitado ---
    if not st.session_state.session_id:
        st.info("Clique em 'Iniciar Nova Sessão' na barra lateral para começar a conversar.")
        st.chat_input("Sua resposta", disabled=True)
        return

    st.write(f"Conversando na Sessão: `{st.session_state.session_id}`")

    # --- histórico ---
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    # --- enviar mensagem ---
    prompt = st.chat_input("Sua resposta")
    if prompt:
        st.write(f"(debug) Enviando para sessão: {st.session_state.session_id}")
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            message_placeholder = st.empty()
            message_placeholder.markdown("Pensando...")

            payload = {"text": prompt}
            try:
                check = requests.get(f"{API_BASE_URL}/conversation/sessions/{st.session_state.session_id}")
                if not check.ok:
                    st.warning(
                        f"(debug) Backend não localizou a sessão {st.session_state.session_id} (HTTP {check.status_code}). "
                        f"Tentando novamente em seguida.")
                resp = requests.post(
                    f"{API_BASE_URL}/conversation/sessions/{st.session_state.session_id}/message",
                    json=payload
                )
                if resp.ok:
                    data = resp.json()
                    assistant_response = _safe_get(data, "response", "next_question", "message")
                    if not assistant_response:
                        assistant_response = f"(Resposta inesperada da API)\n\n```json\n{json.dumps(data, indent=2, ensure_ascii=False)}\n```"
                    message_placeholder.markdown(assistant_response)
                    st.session_state.messages.append({"role": "assistant", "content": assistant_response})
                else:
                    try:
                        err_payload = resp.json()
                    except Exception:
                        err_payload = resp.text
                    error_msg = f"Erro na API (HTTP {resp.status_code}):\n```json\n{json.dumps(err_payload, indent=2, ensure_ascii=False) if isinstance(err_payload, dict) else err_payload}\n```"
                    message_placeholder.markdown(error_msg)
                    st.session_state.messages.append({"role": "assistant", "content": error_msg})
            except requests.exceptions.ConnectionError as e:
                err = f"Não foi possível conectar à API em {API_BASE_URL}.\n```\n{e}\n```"
                message_placeholder.markdown(err)
                st.session_state.messages.append({"role": "assistant", "content": err})

    # --- finalizar ---
    if st.sidebar.button("Finalizar e Enviar para FHIR", key="sb_btn_finalize_session"):
        if st.session_state.session_id:
            try:
                resp = requests.post(
                    f"{API_BASE_URL}/conversation/sessions/{st.session_state.session_id}/finalize"
                )
                if resp.ok:
                    st.sidebar.success("Sessão finalizada e enviada para o servidor FHIR!")
                    st.sidebar.json(resp.json())
                else:
                    _show_api_error(resp, "Erro ao finalizar sessão")
            except requests.exceptions.ConnectionError as e:
                st.sidebar.error(f"Não foi possível conectar à API em {API_BASE_URL}.")
                st.sidebar.code(str(e))
        else:
            st.sidebar.warning("Nenhuma sessão ativa para finalizar.")

# -----------------------------
# Navegação
# -----------------------------
st.sidebar.title("Navegação")
page = st.sidebar.radio(
    "Selecione uma página",
    ["Gerenciador de Artefatos FHIR", "Visualizador de Sessões", "Simulador de Chat"]
)

if page == "Gerenciador de Artefatos FHIR":
    page_artifacts()
elif page == "Visualizador de Sessões":
    page_sessions()
elif page == "Simulador de Chat":
    page_chat_simulator()
