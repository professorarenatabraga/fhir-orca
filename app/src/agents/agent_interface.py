# app/src/agents/agent_interface.py
from abc import ABC, abstractmethod
from typing import Any

class AgentInterface(ABC):
    """
    Define a estrutura base (contrato) para todos os agentes.
    Qualquer classe que herdar de AgentInterface DEVE implementar
    um método assíncrono chamado 'execute'.
    """

    @abstractmethod
    async def execute(self, *args: Any, **kwargs: Any) -> dict:
        """
        O método principal que executa a lógica do agente.
        """
        pass