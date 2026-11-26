-- Run once:  psql -U postgres -f backend/setup_db.sql
-- Own role and database for RESPONDA v2 (the first prototype's "relief" DB is untouched).
CREATE ROLE responda LOGIN PASSWORD 'responda';
CREATE DATABASE responda2 OWNER responda;
