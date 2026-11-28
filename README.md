# fhir-chat-orca

**fhir-chat-orca** é um projeto para orquestrar um fluxo de coleta de informações clínicas utilizando LLMs, FastAPI, LangChain e FHIR.

O objetivo é desenvolver um chatbot inteligente para o rastreamento de risco para câncer de boca, capaz de conduzir uma entrevista, coletar dados de forma estruturada e, ao final, gerar e persistir recursos clínicos no padrão FHIR em um servidor HAPI FHIR.

## Conceito Central

A principal característica deste projeto é sua **orquestração dinâmica**. Diferente de chatbots com fluxos fixos, o **fhir-chat-orca** é guiado por "roteiros" definidos em artefatos **FHIR Questionnaire**.

Um `Questionnaire` é carregado no sistema e define:

  - As perguntas a serem feitas durante a entrevista.
  - A ordem e a lógica de cada pergunta.
  - O formato esperado das respostas.

Isso permite que o fluxo de rastreamento seja modificado e expandido sem a necessidade de alterar o código-fonte dos agentes, tornando a solução flexível e escalável.

## Arquitetura

### Principais Tecnologias

  - **FastAPI**: API principal de orquestração e integração.
  - **LangChain & OpenAI**: Agentes de orquestração e interpretação de respostas com LLMs.
  - **MongoDB**: Persistência do estado da conversa e dos artefatos FHIR.
  - **HAPI FHIR Server**: Armazenamento e validação dos recursos clínicos FHIR finais.
  - **Streamlit**: Interface de desenvolvimento para testes e gerenciamento.
  - **Docker Compose**: Orquestração dos serviços em ambiente local.

### Diagrama de Serviços

O `docker-compose` orquestra os seguintes serviços que se comunicam entre si:

```
[ Usuário ] <--> [ Streamlit UI (app/ui) ] <--> [ FastAPI API (app/src) ]
                                                     |
                 +-----------------------------------+------------------------------------+
                 |                                   |                                    |
     [ OpenAI API (externo) ]         [ MongoDB (infra) ]                   [ HAPI FHIR Server (infra) ]
     (via Interaction Agent)          (Para sessões e artefatos)            (Para recursos clínicos)

```

## Estrutura do Projeto

```
fhir-chat-orca/
  app/
    src/
      agents/          # Lógica dos agentes de Interação e Orquestração
      core/            # Módulos centrais (ex: conexão com MongoDB)
      models/          # Modelos de dados Pydantic (Artefatos, Sessão)
      routes/          # Definição dos endpoints da API (FastAPI)
      services/        # Lógica de negócio (ConversationService, PlanService, etc.)
    ui/                # Aplicação Streamlit de desenvolvimento
    Dockerfile         # Build da API
    ui.Dockerfile      # Build da UI
    requirements.txt   # Dependências Python
  infra/
    docker-compose.yml # Orquestração de containers
    .env.example       # Modelo de variáveis de ambiente
    Makefile           # Atalhos de inicialização (up, down, logs)
  README.md
```

## Começando (Getting Started)

Siga os passos abaixo para configurar e executar o projeto em seu ambiente local.

### 1\. Pré-requisitos

  - Docker e Docker Compose instalados.
  - Git para clonar o repositório.
  - `make` (opcional, mas recomendado para usar os atalhos).

### 2\. Configuração

Primeiro, clone o repositório para sua máquina local:

```bash
git clone <URL_DO_SEU_REPOSITORIO>
cd fhir-chat-orca
```

Em seguida, crie o arquivo de variáveis de ambiente a partir do modelo. Este arquivo é crucial e contém todas as senhas e chaves de API.

```bash
cp infra/.env.example infra/.env
```

**Abra o arquivo `infra/.env` e edite as variáveis necessárias.** As mais importantes para o funcionamento inicial são:

  - `OPENAI_API_KEY`: Sua chave secreta da API da OpenAI.
  - `AUTHENTICATION_API_KEY`: Uma chave de sua escolha para proteger a Evolution API.
  - `POSTGRES_DB_PASS`: Senha para o usuário principal do banco de dados do HAPI.
  - `EV_POSTGRES_PASS`: Senha para o usuário do banco de dados da Evolution API.

### 3\. Executando a Aplicação

Com o arquivo `.env` configurado, você pode usar o `Makefile` para gerenciar os serviços de forma simplificada a partir da raiz do projeto.

```bash
# Sobe todos os serviços e recria as imagens da API/UI
make -C infra up

# Acompanha os logs de todos os containers em tempo real
make -C infra logs

# Derruba todos os serviços
make -C infra down
```

**Alternativa (sem `make`):**
Se preferir ou não tiver `make` instalado, você pode usar o comando `docker-compose` completo a partir da raiz do projeto:

```bash
# O 'sudo' pode ser necessário dependendo da sua configuração do Docker
sudo docker-compose -f infra/docker-compose.yml --env-file infra/.env up --build
```

Após a inicialização, os serviços estarão disponíveis nos seguintes endereços (conforme definido no seu `.env`):

  - **API (FastAPI)**: [http://localhost:8000/docs](https://www.google.com/search?q=http://localhost:8000/docs)
  - **UI de Desenvolvimento (Streamlit)**: [http://localhost:8501](https://www.google.com/search?q=http://localhost:8501)
  - **Servidor FHIR (HAPI FHIR)**: [http://localhost:9080](https://www.google.com/search?q=http://localhost:9080)
  - **Evolution API (WhatsApp)**: [http://localhost:8080](https://www.google.com/search?q=http://localhost:8080)

## Como Usar e Testar o Fluxo

1.  **Configuração**: Acesse a UI de Desenvolvimento (`http://localhost:8501`). Na página **"Gerenciador de Artefatos FHIR"**, faça o upload de um `Questionnaire` em formato JSON. Defina uma URL canônica para ele (ex: `http://meusistema.com/fhir/Questionnaire/rastreio-cb`).

2.  **Início da Sessão**: Vá para a página **"Simulador de Chat"**. Insira a URL canônica do `Questionnaire` que você enviou e clique em **"Iniciar Nova Sessão"**. O `PlanService` irá carregar seu artefato e gerar o plano de entrevista.

3.  **Interação**: O chatbot fará a primeira pergunta. Interaja com ele. A cada mensagem:

      - O **Agente de Interação** (LLM) interpreta sua resposta e extrai os dados.
      - O **Agente de Orquestração** consulta o estado da sessão no MongoDB e determina qual a próxima pergunta.
      - O estado da conversa é salvo no **MongoDB**.

4.  **Visualização**: Você pode ir à página **"Visualizador de Sessões"** para inspecionar o estado atual da sua conversa, incluindo os dados já coletados (`filled`) e o histórico.

5.  **Finalização**: No simulador, clique em **"Finalizar e Enviar para FHIR"**.

      - O `FHIRMapperService` converte os dados coletados em um recurso FHIR (`Patient`, `QuestionnaireResponse`, etc.).
      - O recurso final é enviado para validação e armazenamento no servidor **HAPI FHIR**.

## Testes

Para rodar os testes unitários e de integração (ainda a serem implementados):

```bash
# Entre no container da API
docker exec -it cb-api bash

# Dentro do container, execute o pytest
pytest
```

## Próximos Passos

  - Implementar prompts definitivos dos agentes para maior robustez.
  - Adicionar validação de recursos FHIR contra perfis antes do envio.
  - Configurar observabilidade com Prometheus e Grafana.
  - Incluir autenticação para proteger os endpoints da API.
  - Criar pipeline de CI/CD para build e testes automáticos.

## Licença

- Código: [MIT](LICENSE)
- Dados e documentação: [CC BY 4.0](LICENSE-DATA)

## Como citar

Os metadados de citação estão em [`CITATION.cff`](CITATION.cff).
