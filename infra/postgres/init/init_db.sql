\set ON_ERROR_STOP on

-- 1) Cria usuários (falha se já existirem — mas tudo bem no 1º boot)
CREATE ROLE hapi_user LOGIN PASSWORD 'hapi_pass_segura';
CREATE ROLE evolution_user LOGIN PASSWORD 'evolution_pass_segura';

-- 2) Cria bancos (um por app) com owner correto
CREATE DATABASE hapi_db OWNER hapi_user TEMPLATE template0 ENCODING 'UTF8';
CREATE DATABASE evolution_db OWNER evolution_user TEMPLATE template0 ENCODING 'UTF8';

-- 3) No banco do HAPI: cria schema e dá permissões
\connect hapi_db
CREATE SCHEMA hapi AUTHORIZATION hapi_user;
ALTER ROLE hapi_user IN DATABASE hapi_db SET search_path = hapi,public;

GRANT USAGE, CREATE ON SCHEMA hapi TO hapi_user;
GRANT ALL ON ALL TABLES    IN SCHEMA hapi TO hapi_user;
GRANT ALL ON ALL SEQUENCES IN SCHEMA hapi TO hapi_user;

ALTER DEFAULT PRIVILEGES IN SCHEMA hapi GRANT ALL ON TABLES    TO hapi_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA hapi GRANT ALL ON SEQUENCES TO hapi_user;

-- 4) No banco do Evolution: cria schema e dá permissões
\connect evolution_db
CREATE SCHEMA evolution AUTHORIZATION evolution_user;
ALTER ROLE evolution_user IN DATABASE evolution_db SET search_path = evolution,public;

GRANT USAGE, CREATE ON SCHEMA evolution TO evolution_user;
GRANT ALL ON ALL TABLES    IN SCHEMA evolution TO evolution_user;
GRANT ALL ON ALL SEQUENCES IN SCHEMA evolution TO evolution_user;

ALTER DEFAULT PRIVILEGES IN SCHEMA evolution GRANT ALL ON TABLES    TO evolution_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA evolution GRANT ALL ON SEQUENCES TO evolution_user;
