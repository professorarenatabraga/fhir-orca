# src/services/artifacts_service.py
import os
import json
import hashlib
import logging
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple
import httpx

from src.core.mongo import get_db
from src.models.artifacts import ArtifactIn, ArtifactOut
from src.services.structure_definition_resolver import index_snapshot_elements

logger = logging.getLogger(__name__)

_FHIR_R4_CORE_DIR = Path(__file__).parent / "fhir_r4_core"
_FHIR_R4_CORE_VERSION = "4.0.1"
_FHIR_R4_CORE_SOURCE_LABEL = f"hl7.fhir.r4.core@{_FHIR_R4_CORE_VERSION}"


def _load_vendored_structure_definitions() -> Dict[str, dict]:
    """Carrega uma vez (import-time) todos os StructureDefinition-*.json de
    fhir_r4_core/, indexados por url canônica. 100% local — sem rede."""
    out: Dict[str, dict] = {}
    if not _FHIR_R4_CORE_DIR.is_dir():
        return out
    for path in sorted(_FHIR_R4_CORE_DIR.glob("*.json")):
        try:
            content = json.loads(path.read_text())
        except (json.JSONDecodeError, OSError) as e:
            logger.warning("Falha ao carregar StructureDefinition vendorizado '%s': %s", path, e)
            continue
        url = content.get("url")
        if content.get("resourceType") == "StructureDefinition" and url:
            out[url] = content
    return out


_VENDORED_STRUCTURE_DEFINITIONS = _load_vendored_structure_definitions()


def flatten_valueset_concepts(valueset_json: dict) -> List[Dict[str, Optional[str]]]:
    """
    Função pura: achata ValueSet.compose.include[].concept[] em uma lista de
    {"system","code","display"}. Entradas que usam 'filter' (regra dependente
    de terminology server $expand) ou um 'system' sem 'concept[]' enumerado
    (importação de CodeSystem inteiro) são puladas com um log de warning —
    resolvê-las exigiria um $expand real contra um terminology server, fora do
    escopo desta iteração. compose.include[].valueSet (importar outro ValueSet
    por referência) também é pulado pelo mesmo motivo (resolução recursiva).
    """
    out: List[Dict[str, Optional[str]]] = []
    compose = (valueset_json or {}).get("compose") or {}
    vs_url = valueset_json.get("url") if isinstance(valueset_json, dict) else None
    for include in compose.get("include", []) or []:
        system = include.get("system")
        concepts = include.get("concept")
        if include.get("filter"):
            logger.warning(
                "ValueSet '%s': compose.include com 'filter' não é resolvido nesta versão "
                "(precisaria de $expand contra terminology server) — pulando.", vs_url
            )
            continue
        if include.get("valueSet"):
            logger.warning(
                "ValueSet '%s': compose.include referenciando outro ValueSet por 'valueSet' "
                "não é resolvido recursivamente nesta versão — pulando.", vs_url
            )
            continue
        if not concepts:
            if system:
                logger.warning(
                    "ValueSet '%s': compose.include para system '%s' sem 'concept[]' "
                    "enumerado não é resolvido nesta versão — pulando.", vs_url, system
                )
            continue
        for c in concepts:
            out.append({
                "system": system,
                "code": c.get("code"),
                "display": c.get("display"),
            })
    return out


class ArtifactService:
    """Regras de negócio e integração (Mongo/HAPI) para artefatos FHIR."""

    SUPPORTED_TYPES = {"Questionnaire", "ValueSet", "StructureDefinition", "CodeSystem"}


    # -------- utilidades internas --------
    @staticmethod
    def _artifact_id(url: str, version: Optional[str]) -> str:
        # id canônico simples: "<url>|<version>" (ou só url)
        return f"{url}|{version}" if version else url

    @staticmethod
    def _hash_content(d: dict) -> str:
        m = hashlib.sha256(json.dumps(d, sort_keys=True).encode("utf-8"))
        return f"sha256:{m.hexdigest()}"

    @staticmethod
    def _split_url_version(url: str, version: Optional[str]) -> Tuple[str, Optional[str]]:
        """
        Aceita url no formato '.../Resource/id|1.0.0'.
        Se version vier None e url contiver '|', separa automaticamente.
        """
        if version is None and isinstance(url, str) and "|" in url:
            base, ver = url.split("|", 1)
            return base, ver
        return url, version

    def _infer_and_validate(
        self,
        declared_type: Optional[str],
        declared_url: Optional[str],
        declared_version: Optional[str],
        content: dict,
    ) -> Tuple[str, str, Optional[str]]:
        """
        Valida e normaliza (type, url, version) a partir do JSON + parâmetros.
        Regras:
        - resourceType no JSON define o tipo real (precisa ser suportado).
        - Se 'type' foi informado no request, deve bater com resourceType do JSON.
        - url/version: se existirem no JSON, são preferidas; se não, usa-se as declaradas.
        - Se houver conflito entre declaradas e as do JSON, gera erro.
        """
        # Converte enum -> string se necessário
        if hasattr(declared_type, "value"):
            declared_type = declared_type.value  # ArtifactType Enum -> str

        rt = content.get("resourceType")
        if rt not in self.SUPPORTED_TYPES:
            raise ValueError(
                f"resourceType '{rt}' não suportado. Suportados: {sorted(self.SUPPORTED_TYPES)}"
            )

        if declared_type and declared_type != rt:
            raise ValueError(f"Tipo informado '{declared_type}' diverge do resourceType '{rt}' do JSON.")

        json_url = content.get("url")
        json_version = content.get("version")

        # fonte da verdade: JSON quando presente
        url = json_url or declared_url
        version = json_version if (json_version not in (None, "")) else (declared_version or None)

        if not url:
            raise ValueError("Campo 'url' é obrigatório (no JSON ou no parâmetro).")

        # coerência se ambos vieram
        if declared_url and json_url and declared_url != json_url:
            raise ValueError(f"URL informada '{declared_url}' diverge da URL do JSON '{json_url}'.")
        if declared_version and json_version and declared_version != json_version:
            raise ValueError(
                f"Versão informada '{declared_version}' diverge da versão do JSON '{json_version}'."
            )

        return rt, url, version

    # -------- operações CRUD --------
    async def upsert_artifact(self, artifact: ArtifactIn) -> ArtifactOut:
        """
        - Valida consistência entre 'type/url/version' do request e do JSON.
        - Normaliza 'type/url/version' tomando o JSON como fonte de verdade quando existir.
        - Gera o _id canônico com ou sem versão.
        """
        db = get_db()

        rt, url, version = self._infer_and_validate(
            declared_type=artifact.type,
            declared_url=artifact.url,
            declared_version=artifact.version,
            content=artifact.content,
        )

        _id = self._artifact_id(url, version)
        h = self._hash_content(artifact.content)
        doc = {
            "_id": _id,
            "type": rt,
            "url": url,
            "version": version,
            "content": artifact.content,
            "hash": h,
        }
        await db.artifacts.update_one({"_id": _id}, {"$set": doc}, upsert=True)
        return ArtifactOut(id=_id, hash=h, type=rt, url=url, version=version, content=artifact.content)

    async def list_artifacts(
        self,
        type: Optional[str] = None,
        url: Optional[str] = None,
        version: Optional[str] = None,
        limit: int = 50,
    ) -> List[ArtifactOut]:
        db = get_db()
        q: Dict[str, Any] = {}
        if type:
            q["type"] = type
        if url:
            q["url"] = url
        if version:
            q["version"] = version

        cursor = db.artifacts.find(q).limit(limit)
        out: List[ArtifactOut] = []
        async for doc in cursor:
            out.append(
                ArtifactOut(
                    id=doc["_id"],
                    type=doc["type"],
                    url=doc["url"],
                    version=doc.get("version"),
                    content=doc["content"],
                    hash=doc.get("hash", ""),
                )
            )
        return out

    async def get_artifact(self, url: str, version: Optional[str]) -> ArtifactOut:
        db = get_db()

        # aceita 'url|versão'
        url, version = self._split_url_version(url, version)

        _id = self._artifact_id(url, version)
        doc = await db.artifacts.find_one({"_id": _id})
        if not doc:
            raise KeyError("Artefato não encontrado.")
        return ArtifactOut(
            id=doc["_id"],
            type=doc["type"],
            url=doc["url"],
            version=doc.get("version"),
            content=doc["content"],
            hash=doc.get("hash", ""),
        )

    async def delete_artifact(self, url: str, version: Optional[str]) -> str:
        db = get_db()

        # aceita 'url|versão'
        url, version = self._split_url_version(url, version)

        _id = self._artifact_id(url, version)
        res = await db.artifacts.delete_one({"_id": _id})
        if res.deleted_count == 0:
            raise KeyError("Artefato não encontrado.")
        return _id

    # -------- terminologia --------
    async def resolve_valueset_codes(
        self, url: str, version: Optional[str] = None
    ) -> List[Dict[str, Optional[str]]]:
        """
        Busca o artefato ValueSet pela URL canônica (aceita 'url|versão') e
        retorna seus códigos achatados via flatten_valueset_concepts. Retorna
        [] (+ log de warning) se o artefato não existir — não lança, para não
        derrubar a montagem do InterviewPlan por causa de um ValueSet ausente.
        """
        url, version = self._split_url_version(url, version)
        try:
            artifact = await self.get_artifact(url, version)
        except KeyError:
            logger.warning(
                "ValueSet '%s' (versão=%s) não encontrado ao resolver answerValueSet.",
                url, version,
            )
            return []
        return flatten_valueset_concepts(artifact.content)

    async def get_structure_definition_snapshot(
        self, url: str, version: Optional[str] = None
    ) -> Optional[Tuple[Dict[str, Dict[str, Any]], str]]:
        """
        Resolve um StructureDefinition pela URL canônica (aceita 'url|versão'),
        indexado por element.id. Ordem: 1) ArtifactStore (Mongo, perfis
        customizados/institucionais); 2) pacote FHIR R4 core vendorizado
        localmente (fhir_r4_core/, sem rede). Retorna (elements_by_id,
        source_label) ou None se não encontrado em lugar nenhum — o chamador
        decide como degradar (não lança).
        """
        url, version = self._split_url_version(url, version)

        try:
            artifact = await self.get_artifact(url, version)
            if artifact.content.get("resourceType") == "StructureDefinition":
                source = f"artifact-store:{url}" + (f"|{version}" if version else "")
                return index_snapshot_elements(artifact.content), source
        except KeyError:
            pass

        if version and version != _FHIR_R4_CORE_VERSION:
            return None
        vendored = _VENDORED_STRUCTURE_DEFINITIONS.get(url)
        if vendored is not None:
            return index_snapshot_elements(vendored), _FHIR_R4_CORE_SOURCE_LABEL

        return None

    # -------- integração HAPI --------
    async def register_in_hapi(self, url: str, version: Optional[str]) -> Tuple[bool, str, str]:
        """POST do artefato salvo para o endpoint correspondente do HAPI."""
        # aceita 'url|versão'
        url, version = self._split_url_version(url, version)

        artifact = await self.get_artifact(url, version)
        resource_type = artifact.content.get("resourceType")
        if resource_type not in self.SUPPORTED_TYPES:
            raise ValueError(f"resourceType '{resource_type}' não suportado para registro no HAPI.")

        hapi_base = os.getenv("HAPI_BASE", "http://fhir:8080/fhir").rstrip("/")
        endpoint = f"{hapi_base}/{resource_type}"

        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(endpoint, json=artifact.content)
            if resp.status_code not in (200, 201):
                # repassar o erro do HAPI
                raise RuntimeError(f"HAPI {resp.status_code}: {resp.text}")

        return True, resource_type, endpoint
